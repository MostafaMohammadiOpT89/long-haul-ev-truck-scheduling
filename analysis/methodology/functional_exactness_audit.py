"""Reproducible exactness research; does not change production solver policies.

python -m analysis.methodology.functional_exactness_audit --trace

The root certificate is independent of label selection. The conflict audit is
only a certificate about those incoming families, not the entire functional
search. See docs/proofs/functional_exactness_audit.md for the proof and its limits.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path

from common.paths import ROOT, BENCHMARK
from common.route import load_stops, STATION_PLACEMENT
from experiments.results import validate_result, write_json
from policies.labeling.functional import labeling_algorithm as functional
from policies.labeling.functional.network import load_route
from main_parameter_settings import BASE_SCENARIO, MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS as LIMITS
from policies.labeling.functional.resources import ZERO, feasible_interval, interval_boundaries
from policies.labeling.functional.schedule import reconstruct, summarize


SOURCE = ROOT / "output/executions/grid_base/results.json"
DESTINATION = ROOT / "output/executions/grid_audit"


def base_results(source):
    """Select just one partial, rest-enabled base run per route from a batch."""
    rows = json.loads(Path(source).read_text(encoding="utf-8"))
    base = [r for r in rows if r.get("labeling_algorithm") == "functional"
            and r["method"] == "partial" and r["rest_charge_sync"]
            and all(r[k] == BASE_SCENARIO[k] for k in (
                "battery_kwh", "charging_power_kw", "station_spacing_km", "consumption_kwh_per_km"))]
    if not base or len({r["instance_id"] for r in base}) != len(base):
        raise ValueError("Expected one partial base run per route")
    if any(r.get("station_placement") != STATION_PLACEMENT for r in base):
        raise ValueError("Use fresh base runs with stations spaced from the origin")
    return base


def fraction(value):
    return value if isinstance(value, F) else F(str(value))


def ceiling(value):
    return -(-value.numerator // value.denominator)


@dataclass(frozen=True)
class StopBound:
    hours: F
    rests: int
    interruptions: int
    breaks: int
    charging_hours: F
    uncovered_charging_hours: F

    def record(self):
        return {key: (str(value) if isinstance(value, F) else value)
                for key, value in asdict(self).items()} | {"hours_float": float(self.hours)}


def stop_bound(resources, soc, driving, service, capacity, power, consumption,
               *, overlap=0, rest_sync=True):
    """An exact-arithmetic relaxation of every physical continuation.

    resources are (time, drive_R, drive_B, elapsed_R, elapsed_B). SOC is physical
    energy at a route node, NOT energy after reserving a partly driven leg.
    All four regulatory resources must be feasible physical resource values.
    """
    t, dr, db, er, eb = map(fraction, resources)
    soc, d, s, b, p, e, h = map(fraction, (soc, driving, service, capacity, power, consumption, overlap))
    if min(d, s, soc, h) < 0 or min(b, p, e) <= 0 or soc > b:
        raise ValueError("Invalid physical bound arguments")
    # Convert the shared settings from decimal strings before any arithmetic.
    rest, pause = fraction(MIN_REST_HOURS), fraction(MIN_BREAK_HOURS)
    r = max(0, ceiling((dr + d) / fraction(LIMITS.driving_since_rest)) - 1,
            ceiling((er + d + s) / fraction(LIMITS.elapsed_since_rest)) - 1)
    k = max(0, ceiling((db + d) / fraction(LIMITS.driving_since_break)) - 1,
            ceiling((eb + d + s) / fraction(LIMITS.elapsed_since_break)) - 1)
    n = max(0, k - r)
    q = max(F(0), (fraction(SPEED_KMH) * e * d - soc) / p)
    a = min(rest, b / p) if rest_sync else F(0)
    c = min(h, b / p)
    z = max(F(0), q - c - r * a - n * min(pause, b / p))
    return StopBound(t + d + s + rest * r + pause * n + z, r, k, n, q, z)


def exact_route_data(instance_path, spacing):
    """Use the same station positions as the policies, retaining exact CSV decimals."""
    stops = load_stops(instance_path, spacing, number=F)
    nodes, driving, position = [], [], F(0)
    for i, stop in enumerate(stops):
        if i:
            duration = stop["dist_from_prev"] / fraction(SPEED_KMH)
            driving.append(duration)
            position += duration
        nodes.append(dict(name=stop["name"], station=stop["kind"] == "cs",
                          service=stop["service"], position=position))
    return nodes, driving


def station_gaps(nodes):
    """Exact sufficient conditions for moving post-rest breaks to a station."""
    previous, service, gaps = None, F(0), []
    for node in nodes:
        if not node["station"]:
            service += node["service"]
            continue
        if previous is not None:
            d = node["position"] - previous["position"]
            gaps.append(dict(start=previous["name"], end=node["name"], driving=str(d),
                             work=str(d + service), sufficient=d <= fraction(LIMITS.driving_since_break)
                             and d + service <= fraction(LIMITS.elapsed_since_break)))
        previous, service = node, F(0)
    return gaps


def reconstruct_with_relocations(best, solver):
    """Translate an exchange into ordinary actions before physical replay.

    Removing a break action removes its rewind-and-redrive together, leaving
    every driving increment in place. The added break is at the station. SOC
    backtracking is unchanged because breaks neither reserve nor charge energy.
    """
    chain, current = [], best
    while current.parent is not None:
        chain.append(current)
        current = current.parent
    root, actions = current, []
    for label in reversed(chain):
        if label.action[0] != "postpone_last_break":
            actions.append(label)
            continue
        last_rest = max(i for i, earlier in enumerate(actions) if earlier.action[0] == "rest")
        tail = actions[last_rest + 1:]
        if any(earlier.action[0] == "charge" for earlier in tail):
            raise ValueError("An exchange crosses a charging opportunity actually used")
        last_break = max(i for i in range(last_rest + 1, len(actions)) if actions[i].action[0] == "break")
        actions = actions[:last_break] + actions[last_break + 1:]
        actions.append(replace(label, action=("break", ZERO)))
    parent = root
    for label in actions:
        parent = replace(label, parent=parent)
    return reconstruct(parent, solver)


def verify_input_hashes(row):
    if row.get("station_placement") != STATION_PLACEMENT:
        raise ValueError("The station layout changed. Use fresh results with stations spaced from the origin.")
    matches = {}
    for relative, expected in row["input_sha256"].items():
        data = (ROOT / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() == expected:
            matches[relative] = "byte_identical"
        elif hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest() == expected:
            matches[relative] = "identical_after_CRLF_to_LF"
        else:
            raise ValueError(f"Archived run has different input: {relative}")
    return matches


def paper_configuration_conditions():
    """Check input conditions only; never start or stage a solver job."""
    from define_experiments import build_jobs
    cache, answer = {}, []
    for job in build_jobs():
        config = job["configuration"]
        if config["method"] != "partial" or not config["rest_charge_sync"]:
            continue
        name, spacing = config["instance_id"], config["station_spacing_km"]
        if (name, spacing) not in cache:
            path = BENCHMARK / name / (name + ".txt")
            nodes, legs = exact_route_data(path, spacing)
            numeric = load_route(path, spacing)
            if ([n["name"] for n in nodes] != [n.name for n in numeric.nodes]
                    or any(abs(float(a) - b) > 1e-10 for a, b in zip(legs, numeric.driving))):
                raise ValueError("Exact decimal and production route generation disagree")
            cache[name, spacing] = station_gaps(nodes)
        gaps = cache[name, spacing]
        answer.append(dict(run_id=job["run_id"], configuration=config,
                           condition_met=all(g["sufficient"] for g in gaps), numeric_route_matches=True,
                           max_gap_driving=str(max((F(g["driving"]) for g in gaps), default=F(0))),
                           max_gap_work=str(max((F(g["work"]) for g in gaps), default=F(0)))))
    return answer


def final_report(folder, source=SOURCE):
    """Verify the saved evidence and summarize it without rerunning a solver."""
    from .rational_schedule_certificate import verify_certificate
    def read(name):
        return json.loads((folder / name).read_text(encoding="utf-8"))
    base, bounded = read("audit_relocate.json"), read("audit_bound.json")
    expected = {r["instance_id"] for r in base_results(source)}
    for rows in (base, bounded):
        if any(r.get("station_placement") != STATION_PLACEMENT for r in rows):
            raise ValueError("Regenerate the audit for the current station placement.")
        if {r["instance_id"] for r in rows} != expected or len(rows) != len(expected):
            raise ValueError("A base validation file is incomplete or has duplicate instances")
        if any(not r["trace_complete"] or not r["trace_schedule_valid"]
               or abs(r["trace_duration"] - r["archived_duration"]) > 1e-6 for r in rows):
            raise ValueError("Base comparison has an incomplete, invalid, or different solution")
    conflicts = [c for r in bounded for c in r["conflicts"]]
    if any(c.get("discard_reason") != "continuation_bound" or c["bound_gap"] >= 0 for c in conflicts):
        raise ValueError("An omitted family has not been strictly excluded by its continuation bound")
    stress = (read("stress_relocate_20261209.json")
              + read("stress_relocate_boundary_20261210.json"))
    if any(r.get("error") or not r.get("numerically_certified_match") or not r.get("functional_complete") for r in stress):
        raise ValueError("A generated case is unresolved or failed")
    conditions = read("paper_configuration_conditions.json")
    if not all(c["condition_met"] and c["numeric_route_matches"] for c in conditions):
        raise ValueError("A planned configuration fails the input-condition check")
    certified = []
    for path in sorted((folder / "rational_certificates").glob("*.json")):
        certificate = json.loads(path.read_text(encoding="utf-8"))
        duration = verify_certificate(certificate)
        certified.append(dict(instance_id=certificate["instance_id"], exact_duration=str(duration)))
    expected_certified = {r["instance_id"] for r in base if abs(r["root_gap"]) <= 1e-6}
    if {c["instance_id"] for c in certified} != expected_certified or len(certified) != len(expected_certified):
        raise ValueError("The exact rational certificate set is incomplete or has duplicates")
    gaps = [g for r in base for g in r["station_gaps"]]
    files = ["analysis/methodology/functional_exactness_audit.py", "analysis/methodology/functional_exactness_stress.py",
             "analysis/methodology/rational_schedule_certificate.py", "docs/proofs/functional_exactness_audit.md",
             "tests/test_functional_exactness_audit.py", "policies/labeling/functional/labeling_algorithm.py",
             "policies/labeling/functional/resource_extensions.py",
             "policies/labeling/functional/resources.py", "policies/labeling/functional/schedule.py",
             "policies/labeling/functional/network.py", "policies/labeling/exact/solver.py",
             "policies/labeling/exact/geometry.py", "policies/labeling/exact/schedule.py",
             "define_experiments.py", "main_parameter_settings.py", "common/route.py"]
    return dict(scope="partial charging, overnight enabled, fixed-route constant-power model",
                base_runs=dict(count=len(base), completed_and_replayed=len(base),
                               maximum_objective_difference_hours=max(abs(r["trace_duration"] - r["archived_duration"]) for r in base),
                               sampling_fallbacks=0, invariant_checks=sum(r["invariant_checks"] for r in base)),
                gap_condition=dict(base_instances=len(base), base_gaps=len(gaps),
                                   maximum_base_driving_hours=float(max((F(g["driving"]) for g in gaps), default=F(0))),
                                   maximum_base_work_hours=float(max((F(g["work"]) for g in gaps), default=F(0))),
                                   planned_configurations=len(conditions), all_planned_conditions_hold=True,
                                   sensitivity_solvers_run=False),
                omitted_family_bounds=dict(count=len(conflicts), all_excluded=True,
                                           minimum_margin_hours=min((-c["bound_gap"] for c in conflicts), default=None),
                                           maximum_margin_hours=max((-c["bound_gap"] for c in conflicts), default=None),
                                           arithmetic="buffered numerical continuation audit"),
                generated_cases=dict(count=len(stress), exact_solver_matches=len(stress), timeouts=0, errors=0,
                                     conflicts=sum(r["discarded_conflicts"] for r in stress),
                                     invariant_checks=sum(r["invariant_checks"] for r in stress)),
                rational_certificates=dict(count=len(certified), all_verified_exactly=True, instances=certified),
                reviewed_source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files})


class AuditedSolver(functional.LabelingAlgorithm):
    """Trace the manuscript rule or compare the research extensions."""
    def __init__(self, *args, conflict_handling="structural", incumbent=None, gaps=None, check_invariants=False, **kwargs):
        self.conflicts = []
        self.conflict_handling, self.audit_incumbent = conflict_handling, incumbent
        self.gaps = gaps
        self.check_invariants, self.invariant_checks, self.exchanges = check_invariants, 0, []
        if conflict_handling in {"structural", "relocate"} and (gaps is None or not all(g["sufficient"] for g in gaps)):
            raise ValueError("Structural conflict rejection needs the proved station-gap conditions")
        super().__init__(*args, **kwargs)

    def admit(self, label):
        if self.check_invariants:
            domain = feasible_interval(label.resources, max(0., label.lower), min(self.capacity, label.upper), self.rho,
                            regulatory=label.state == "original")
            if domain is not None:
                for soc in interval_boundaries((*label.resources, label.suffix), *domain, self.rho):
                    suffix = label.suffix.value(soc, self.rho)
                    if suffix < -1e-7:
                        raise AssertionError("Negative consecutive driving")
                    for curve, limit in zip(label.resources[1:], LIMITS[1:]):
                        before_drive = curve.value(soc, self.rho) - suffix
                        if not -1e-7 <= before_drive <= limit + 1e-7:
                            raise AssertionError("Virtual prefix does not start at a feasible regulatory vector")
                    if label.sync_kind:
                        indices = (2, 4) if label.sync_kind == "break" else (1, 2, 3, 4)
                        if any(abs(label.resources[i].value(soc, self.rho) - suffix) > 1e-7 for i in indices):
                            raise AssertionError("Synchronization flag and physical interruption disagree")
                    self.invariant_checks += 1
        return super().admit(label)

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        resources, rho, capacity = label.resources, self.rho, self.capacity
        # Incoming time has slope rho on these affine intervals. Then
        # stop_bound is nondecreasing in x; see the separate proof.
        monotone = upper == lower or abs(resources[0].slope(lower, upper, rho) - rho) < 1e-12
        d = sum(self.route.driving[label.node:])
        s = sum(n.service for n in self.route.nodes[label.node + 1:])
        bound = stop_bound([c.value(lower, rho) for c in resources], lower if monotone else upper,
                           d, s, capacity, 1 / rho, self.consumption, overlap=overlap,
                           rest_sync=self.rest_sync)
        # A deliberately optimistic buffer keeps integer stop-count
        # thresholds away from floating-point boundary effects. This
        # is a numerical audit, not interval-certified error analysis.
        relaxed = stop_bound([max(0., c.value(lower, rho) - 1e-6) for c in resources],
                             min(capacity, (lower if monotone else upper) + 1e-4),
                             max(0., d - 1e-6), max(0., s - 1e-6), capacity, 1 / rho,
                             self.consumption, overlap=overlap, rest_sync=self.rest_sync)
        actions, current = [], label
        while current.parent is not None and current.action[0] != "charge":
            actions.append(current.action[0])
            current = current.parent
        actions.reverse()
        interruptions = [a for a in actions if a in ("break", "rest")]
        rest_then_break = "rest" in interruptions and interruptions[-1] == "break"
        self.conflicts.append(dict(
            node=label.node, station=self.route.nodes[label.node].name,
            lower=lower, upper=upper, overlap=overlap, context=context,
            rho=rho, resources=[dict(a=None if c.constant == float('-inf') else c.constant,
                                     b=None if c.intercept == float('-inf') else c.intercept) for c in resources],
            lower_bound=bound.record(), bound_uses_correlated_arrival=monotone,
            relaxed_lower_bound=relaxed.record(), rest_then_break_since_charge=rest_then_break,
            remaining_driving=d, remaining_service=s,
        ))
        if self.conflict_handling == "bound" and float(relaxed.hours) >= self.audit_incumbent + 1e-6:
            self.conflicts[-1]["discard_reason"] = "continuation_bound"
            return []
        if self.conflict_handling in {"structural", "relocate"}:
            slopes = [c.slope(lower, upper, rho) for c in resources]
            if context is not None or not rest_then_break or slopes[1] != rho or slopes[4] != 0:
                raise ValueError("Conflict not covered by the rest-then-break exchange proof")
            if self.conflict_handling == "structural":
                self.conflicts[-1]["discard_reason"] = "station_gap_exchange_without_inserting_replacement"
                return super().handle_conflict(label, lower, upper, overlap, context, error)
            # Emit the dominating replacement explicitly. This avoids
            # depending on a different search history still being live.
            last_rest = max(i for i, a in enumerate(interruptions) if a == "rest")
            count = len(interruptions) - last_rest - 1
            t, dr, _, er, _ = resources
            # Move just the LAST break. Retaining any earlier breaks
            # keeps prefix time unchanged, so the existing queue bound
            # remains valid even when there were several such breaks.
            moved = label.extend(("postpone_last_break",), lower=lower, upper=upper,
                               resources=(t, dr, ZERO, er, ZERO),
                               suffix=ZERO, sync_kind="break")
            self.exchanges.append((label, moved))
            pieces = self.charging_intervals(moved, lower, upper, MIN_BREAK_HOURS, "break")
            for piece in pieces:
                domain = feasible_interval(piece.resources, piece.lower, piece.upper, rho)
                if domain is not None:
                    charged = moved.extend(("charge", piece), lower=domain[0], upper=domain[1],
                                         resources=piece.resources, suffix=ZERO, sync_kind=None)
                    for started in self.extend(charged, "start"):
                        started.state = "fit"
                        self.admit(started)
            self.conflicts[-1].update(discard_reason="constructive_station_gap_exchange", relocated_breaks=1,
                                      breaks_since_last_rest=count)
            return []
        raise error


def audit(row, trace=False, mode="structural", time_limit=120, check_invariants=False):
    input_matches = verify_input_hashes(row)
    instance = row["instance_id"]
    path = BENCHMARK / instance / (instance + ".txt")
    nodes, legs = exact_route_data(path, row["station_spacing_km"])
    d, s = sum(legs, F(0)), sum((n["service"] for n in nodes), F(0))
    bound = stop_bound([0] * 5, row["battery_kwh"], d, s, row["battery_kwh"], row["charging_power_kw"],
                       row["consumption_kwh_per_km"])
    validate_result(row, row)
    record = dict(instance_id=instance, station_placement=STATION_PLACEMENT, input_sha256=row["input_sha256"], input_matches=input_matches,
                  archived_duration=row["total_route_time_hours"],
                  root_bound=bound.record(), root_gap=row["total_route_time_hours"] - float(bound.hours),
                  fixed_driving=str(d), fixed_service=str(s),
                  archived_fallbacks=row.get("unsupported_charging_intervals", 0), station_gaps=station_gaps(nodes))
    if trace:
        route = load_route(path, row["station_spacing_km"])
        assert [n["name"] for n in nodes] == [n.name for n in route.nodes]
        assert all(abs(float(a) - b) < 1e-10 for a, b in zip(legs, route.driving))
        solver = AuditedSolver(route, row["battery_kwh"], row["charging_power_kw"], row["consumption_kwh_per_km"],
                               conflict_handling=mode, incumbent=row["total_route_time_hours"], gaps=record["station_gaps"],
                               check_invariants=check_invariants)
        best, complete, seconds = solver.solve(time_limit)
        record.update(trace_mode=mode, trace_complete=complete, trace_seconds=seconds,
                      conflicts=solver.conflicts, generated=solver.generated, dominated=solver.dominated,
                      invariant_checks=solver.invariant_checks)
        if best is not None:
            timeline, excess = reconstruct_with_relocations(best, solver)
            result = dict(row, **summarize(timeline, excess))
            duration = best.resources[0].value(best.lower, solver.rho)
            result.update(activity_timeline=timeline, total_route_time_hours=duration,
                          final_battery_energy_min_kWh=best.lower)
            validate_result(result, row)
            record.update(trace_duration=duration, trace_schedule_valid=True)
            for conflict in solver.conflicts:
                conflict["bound_gap"] = duration - conflict["relaxed_lower_bound"]["hours_float"]
                conflict["ruled_out_to_1e-6"] = conflict["bound_gap"] <= 1e-6
        assert all(c.get("discard_reason") for c in solver.conflicts)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--check-invariants", action="store_true")
    parser.add_argument("--paper-conditions", action="store_true", help="Only check the planned partial/overnight input conditions")
    parser.add_argument("--report", action="store_true", help="Verify and summarize the saved research evidence")
    parser.add_argument("--mode", choices=("bound", "structural", "relocate"), default="structural")
    parser.add_argument("--instance", action="append")
    args = parser.parse_args()
    if args.report:
        report = final_report(args.output, args.source)
        write_json(args.output / "report.json", report)
        print(json.dumps({key: value for key, value in report.items() if key not in ("reviewed_source_sha256", "rational_certificates")}, indent=2))
        print(f"Exact rational certificates verified: {report['rational_certificates']['count']}")
        return
    if args.paper_conditions:
        conditions = paper_configuration_conditions()
        write_json(args.output / "paper_configuration_conditions.json", conditions)
        print(f"Condition holds for {sum(c['condition_met'] for c in conditions)}/{len(conditions)} configurations. No solver runs.")
        return
    rows = base_results(args.source)
    if args.instance:
        rows = [r for r in rows if r["instance_id"] in args.instance]
    records = []
    for row in rows:
        record = audit(row, args.trace, args.mode, check_invariants=args.check_invariants)
        records.append(record)
        write_json(args.output / f"audit_{args.mode}.json", records)
        conflicts = record.get("conflicts", [])
        print(row["instance_id"], f"root gap {record['root_gap']:.6g}",
              f"conflicts {len(conflicts)}, excluded {sum(c['ruled_out_to_1e-6'] for c in conflicts)}", flush=True)
    summary = dict(instances=len(records), root_bounds_match_to_1e_minus_6=sum(abs(r["root_gap"]) <= 1e-6 for r in records),
                   instances_with_conflicts=sum(bool(r.get("conflicts")) for r in records),
                   conflict_intervals=sum(len(r.get("conflicts", [])) for r in records),
                   conflicts_excluded=sum(c["ruled_out_to_1e-6"] for r in records for c in r.get("conflicts", [])))
    write_json(args.output / f"summary_{args.mode}.json", summary)
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
