"""Compare a new batch against matching saved paper runs; never invoke solvers."""
import argparse
import json
import math
from pathlib import Path
from common.paths import ROOT
from experiments.results import read_records, write_pair, normalize_result, validate_result


def archive_configuration(record):
    c = record["configuration"]
    label = record["policy_label"]
    method = ("diesel" if label == "diesel_lb" else "full" if label == "full" else
              "heuristic_full" if label.startswith("heuristic_full") else
              "heuristic_overlap" if label.startswith("heuristic_overlap") else "partial")
    return dict(instance_id=c["instance_id"], method=method, battery_kwh=c["job_battery_cap"],
                charging_power_kw=c["job_charging_power"], station_spacing_km=c["job_distance_per_cs"],
                consumption_kwh_per_km=c["job_consumption"], rest_charge_sync=c["job_rest_charge_sync"],
                t_sync_hours=record["result"].get("t_sync_hours") if method.startswith("heuristic") else None)


def key(c):
    return tuple(c[k] for k in ("instance_id", "method", "battery_kwh", "charging_power_kw",
                                "station_spacing_km", "consumption_kwh_per_km", "rest_charge_sync", "t_sync_hours"))


def compare(source, tolerance=1e-7):
    archive = {}
    path = ROOT / "output/runs/details.jsonl"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        record = json.loads(line)
        config_key = key(archive_configuration(record))
        if config_key in archive:
            raise ValueError("Duplicate configuration in the reference archive")
        archive[config_key] = record
    comparisons = []
    for row in read_records(source):
        reference = archive.get(key(row))
        actual = row.get("total_route_time_hours")
        expected = reference["result"].get("total_route_time_hours", reference["result"].get("total_time")) if reference else None
        validation_error = None
        try:
            valid = validate_result(dict(row), row)
        except (ValueError, KeyError) as exc:
            valid, validation_error = False, str(exc)
        match = row["status"] == "ok" and valid is True and expected is not None and actual is not None and math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance)
        metrics = {}
        if reference:
            reference_result = normalize_result(reference["result"])
            for name in ("number_of_cs_stops", "number_of_breaks", "number_of_rests", "total_idle_charging_time_minutes"):
                archived = reference["metrics"].get(name)
                metrics[name] = {"new": row.get(name), "archive": archived if archived is not None else reference_result.get(name)}
        comparisons.append(dict(batch_id=row["batch_id"], run_id=row["run_id"], instance_id=row["instance_id"],
            method=row["method"], rest_charge_sync=row["rest_charge_sync"], status=row["status"],
            labeling_algorithm=row.get("labeling_algorithm", "legacy") if not row["method"].startswith("heuristic") else None,
            station_placement=row.get("station_placement") or "historical_per_leg",
            archive_station_placement="historical_per_leg",
            archive_found=reference is not None, schedule_valid=valid, validation_error=validation_error,
            new_hours=actual, archive_hours=expected,
            difference_minutes=(actual - expected) * 60 if actual is not None and expected is not None else None,
            objective_matches=match, operational_comparison=metrics))
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--output", type=Path, help="Report stem (without suffix)")
    args = parser.parse_args()
    rows = compare(args.results)
    destination = args.output or (args.results if args.results.is_dir() else args.results.parent) / "validation"
    write_pair(destination, rows)
    if any(r["station_placement"] != r["archive_station_placement"] for r in rows):
        print("The reference archive used per-leg placement. Different station locations can change route times.")
    for row in rows:
        print(f"{'MATCH' if row['objective_matches'] else 'DIFFERENCE'} {row['run_id']}: new={row['new_hours']}, archive={row['archive_hours']}")
    print(f"{sum(r['objective_matches'] for r in rows)}/{len(rows)} objectives match with valid physical schedules.")
    return 0 if rows and all(r["objective_matches"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
