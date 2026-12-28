"""Check paper coverage and feed combined results into existing analyses."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys

from common.paths import ROOT
from common.route import STATION_PLACEMENT
from define_experiments import build_jobs
from experiments.schema import functional_mode
from experiments.results import clean, normalize_result, read_records, write_json
from main_parameter_settings import BASE_SCENARIO
from validate_results import key


def as_analysis_record(row, index):
    """Adapt a combined run record to the analysis archive interface."""
    method = row["method"]
    heuristic = method.startswith("heuristic")
    policy = method.removeprefix("heuristic_") if heuristic else None
    algorithm = "driver_heuristic" if heuristic else ("full_from_partial_labeling" if method == "full" else "partial_labeling")
    if not heuristic and row.get("labeling_algorithm", "legacy") == "functional":
        mode = row.get("charging_fallback", "stop")
        algorithm = "functional_labeling" if mode == "stop" else f"functional_labeling_{mode}"
        if row.get("solver_used") == "exact":
            algorithm = "polyhedral_exact_labeling"
    elif not heuristic and row.get("labeling_algorithm") == "exact":
        algorithm = "polyhedral_exact_labeling"
    base = all(row[k] == BASE_SCENARIO[k] for k in ("battery_kwh", "charging_power_kw", "station_spacing_km", "consumption_kwh_per_km"))
    label = "diesel_lb" if method == "diesel" else method
    if not row["rest_charge_sync"]:
        label, cohort = "partial_rest_sync_off", "base_partial_rest_sync_off"
    elif heuristic and row["t_sync_hours"] != BASE_SCENARIO["t_sync_hours"]:
        label = method + f"_tsync_{round(row['t_sync_hours'] * 60)}min"
        cohort = "heuristic_overlap_tsync_sweep"
    else:
        cohort = "base_case" if base or method == "diesel" else "sensitivity_ofat_partial"
    config = dict(instance_id=row["instance_id"], job_instance_name=row["instance_id"],
        job_algorithm=algorithm, job_policy=policy, job_tag="diesel_lb" if method == "diesel" else "",
        job_experiment=cohort, job_battery_cap=row["battery_kwh"], job_charging_power=row["charging_power_kw"],
        job_station_placement=row.get("station_placement") or "historical_per_leg",
        job_distance_per_cs=row["station_spacing_km"], job_consumption=row["consumption_kwh_per_km"],
        job_rest_charge_sync=row["rest_charge_sync"], job_cs_service_time_h=0.0,
        job_t_sync_hours=row["t_sync_hours"], job_safety_buffer_frac=None)
    result = normalize_result(row)
    result.update(config, job_job_id=index + 1, job_status=row["status"], synchronization_enabled=True)
    # The analysis validates aliases when present; keep absent solver-specific
    # fields explicitly null, rather than inventing an observation.
    for name in ("battery_capacity", "charging_power", "distance_per_cs", "consumption_rate",
                 "cs_service_time_h", "total_time", "total_route_time_min_hours", "t_sync_hours"):
        result.setdefault(name, None)
    names = ("total_route_time_hours", "feasible", "timed_out", "schedule_valid", "computation_time_seconds",
             "number_of_labels_generated", "number_of_labels_dominated", "number_of_breaks", "number_of_rests",
             "number_of_cs_stops", "number_of_synchronized_events", "total_idle_charging_time_minutes",
             "percentage_of_charging_events_synchronized")
    return clean(dict(paper_cohort=cohort, policy_label=label, source_run=row["batch_id"], source_file="results.json",
        summary_row_index=index, configuration=config, metrics={k: result.get(k) for k in names},
        activity_timeline=result["activity_timeline"], decision_log=result.get("decision_log", []), result=result))


def prepare(source):
    source = Path(source).resolve()
    folder = source if source.is_dir() else source.parent
    rows = read_records(source)
    placements = sorted({r.get("station_placement") or "historical_per_leg" for r in rows})
    algorithms = sorted({r.get("labeling_algorithm", "legacy") for r in rows if not r["method"].startswith("heuristic")})
    functional = [r for r in rows if r.get("labeling_algorithm") == "functional" and r["method"] != "diesel"]
    fallbacks = sorted({r.get("charging_fallback", "stop") for r in functional})
    expected = {key(j["configuration"]) for j in build_jobs()}
    observed = Counter(key(row) for row in rows)
    good = {key(r) for r in rows if r["status"] == "ok" and r["feasible"] is True and r["schedule_valid"] is True}
    coverage = dict(expected_runs=len(expected), observed_runs=len(rows),
                    station_placements=placements, labeling_algorithms=algorithms,
                    charging_fallbacks=fallbacks,
                    missing_configurations=[list(k) for k in sorted(expected - good, key=str)],
                    duplicate_configurations=[list(k) for k, n in observed.items() if n > 1],
                    unexpected_configurations=[list(k) for k in observed.keys() - expected])
    # The paper suite uses two policies for unsupported intervals, fixed by
    # experiment. Old single-mode archives remain readable.
    modes_valid = len(fallbacks) <= 1 or all(
        r.get("charging_fallback") == functional_mode(r["method"], r["rest_charge_sync"]) for r in functional)
    placement_valid = placements == [STATION_PLACEMENT]
    coverage["ready"] = placement_valid and len(algorithms) <= 1 and modes_valid and not any(
        coverage[k] for k in ("missing_configurations", "duplicate_configurations", "unexpected_configurations"))
    write_json(folder / "analysis" / "coverage.json", coverage)
    if not coverage["ready"]:
        raise ValueError(f"Paper analysis requires {len(expected)} unique successful runs. Missing/invalid: {len(coverage['missing_configurations'])}; "
                         f"duplicate configurations: {len(coverage['duplicate_configurations'])}; unexpected: {len(coverage['unexpected_configurations'])}. "
                         f"Use one station placement ({STATION_PLACEMENT}) per analysis dataset (found: {placements}). "
                         f"Use one labeling algorithm per analysis dataset (found: {algorithms}). "
                         f"Use consistent charging settings (found: {fallbacks}). "
                         f"See {folder / 'analysis/coverage.json'}. For small validation batches use validate_results.py.")
    destination = folder / "analysis" / "inputs"
    destination.mkdir(parents=True, exist_ok=True)
    details = destination / "details.jsonl"
    temporary = details.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for index, row in enumerate(rows):
            stream.write(json.dumps(as_analysis_record(row, index), allow_nan=False) + "\n")
    temporary.replace(details)
    return folder, destination


def analyse(source, plots_only=False):
    folder, inputs = prepare(source)
    env = dict(os.environ, EV_TRUCK_RESULTS=str(inputs), EV_TRUCK_ANALYSIS_OUTPUT=str(folder / "analysis"),
               EV_TRUCK_FIGURES=str(folder / "figures"), MPLBACKEND="Agg")
    for module in ("analysis.conditions.audit", "analysis.conditions.run", "analysis.charging_policy.run", "analysis.simple_rules.run", "analysis.regenerate"):
        command = [sys.executable, "-m", module]
        if module == "analysis.regenerate" and plots_only:
            command.append("--plots-only")
        subprocess.run(command, cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--plots-only", action="store_true")
    parser.add_argument("--check-only", action="store_true", help="Validate coverage and prepare inputs without plotting")
    args = parser.parse_args()
    if args.check_only:
        prepare(args.results)
    else:
        analyse(args.results, plots_only=args.plots_only)


if __name__ == "__main__":
    main()
