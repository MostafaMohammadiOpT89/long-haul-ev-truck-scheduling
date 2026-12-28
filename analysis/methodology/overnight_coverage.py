"""Check Section 3.3.5 on the 43 partial-charging routes without rest charging.

Run with python -m analysis.methodology.overnight_coverage. This experiment
does not change the policy dispatch or require the historical archive.
"""
from dataclasses import dataclass, replace
from math import ceil, isclose
from types import SimpleNamespace

from analysis.methodology.ordinary_extension_coverage import check_coverage, station_arrivals
from common.paths import BENCHMARK
from analysis.methodology.arrival_examples import examples, recorded_route
from experiments.results import validate_result
from experiments.schema import paper_instances
from policies.labeling.functional import labeling_algorithm as functional
from policies.labeling.functional.network import Route, load_route, station_section_conditions
from main_parameter_settings import BASE_SCENARIO, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS
from policies.labeling.functional.schedule import reconstruct


class OvernightAudit(functional.LabelingAlgorithm):
    """Apply the usual structural checks to the rest-disabled variant only here."""

    def check_sections(self):
        assert self.policy == "partial" and not self.rest_sync
        sections = station_section_conditions(self.route)
        assert sections["satisfied"]
        self.conflicts = []
        return sections

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        result = super().handle_conflict(label, lower, upper, overlap, context, error)
        check_coverage(self, label, lower, upper)
        self.conflicts.append((label, lower, upper))
        return result


@dataclass(frozen=True)
class Certificate:
    name: str
    work: float
    rest: float
    charging: float
    hours: float
    intervals: tuple

    @property
    def lower_bound(self):
        # No overlap between driving, service, rest and charging. Give breaks
        # zero additional cost, even if some could not coincide with charging.
        return self.work + self.rest + self.charging


def check_route(name, *, route=None):
    if route is None:
        route = load_route(BENCHMARK / name / (name + ".txt"), BASE_SCENARIO["station_spacing_km"])
    solver = OvernightAudit(route, BASE_SCENARIO["battery_kwh"], BASE_SCENARIO["charging_power_kw"],
                            BASE_SCENARIO["consumption_kwh_per_km"], rest_sync=False)
    best, done, _ = solver.solve()
    assert done and best
    timeline, _ = reconstruct(best, solver)
    hours = timeline[-1]["end_time"]
    validate_result(dict(feasible=True, total_route_time_hours=hours, activity_timeline=timeline,
                         instance_id=name, battery_capacity_kWh=solver.capacity,
                         energy_consumption_rate_kWh_per_km=solver.consumption,
                         final_battery_energy_min_kWh=best.lower),
                    dict(method="partial", rest_charge_sync=False, battery_kwh=solver.capacity))
    drive = sum(route.driving)
    work = drive + sum(node.service for node in route.nodes)
    rests = max(0, ceil(drive / TIME_LIMITS.driving_since_rest - 1e-9) - 1)
    charging = max(0, drive * SPEED_KMH * solver.consumption - solver.capacity) * solver.rho
    intervals = tuple((route.nodes[label.node].name, lo, hi) for label, lo, hi in solver.conflicts)
    result = Certificate(name, work, rests * MIN_REST_HOURS, charging, hours, intervals)
    assert hours >= result.lower_bound - 1e-6
    return result, solver


def benchmark_prefix(solver):
    """Replay the lower endpoint at customer 5 and its equal-time replacement."""
    (label, lo, hi), = solver.conflicts
    _, arrivals = station_arrivals(solver, label)
    station = next(a for a in arrivals if a.sync_kind == "break"
                   and a.lower <= lo + 1e-7 and a.upper >= hi - 1e-7
                   and a.suffix.value(lo, solver.rho) <= 1e-7
                   and abs(a.resources[0].value(lo, solver.rho)
                           - label.resources[0].value(lo, solver.rho)) < 1e-7)
    prefix = Route(solver.route.nodes[:label.node + 1], solver.route.driving[:label.node])
    short = SimpleNamespace(route=prefix, capacity=solver.capacity, rho=solver.rho,
                            consumption=solver.consumption)
    rows = []
    for arrival in (label, station):
        events, _ = reconstruct(replace(arrival, lower=lo), short)
        last = max(i for i, event in enumerate(events) if event["type"] == "rest")
        rows.append([(e["type"].split("@")[0], e["duration_minutes"]) for e in events[last + 1:]])
    assert [kind for kind, _ in rows[0]] == ["drive", "service", "break", "drive"]
    assert [kind for kind, _ in rows[1]] == ["drive", "service", "drive", "break"]
    return rows


def audit():
    """Check the current layout without assuming the historical conflict count."""
    results = []
    for name in paper_instances():
        result, _ = check_route(name)
        results.append(result)
        if result.intervals:
            print(f"{name}   {len(result.intervals)} covered   "
                  f"{result.hours:.8f} h   lower bound {result.lower_bound:.8f} h", flush=True)
    print(f"{len(results)} routes validated.")
    return results


def historical_examples():
    """Reproduce the four original per-leg examples for the illustration only."""
    results = []
    for name in examples():
        result, solver = check_route(name, route=recorded_route(name))
        assert isclose(result.hours, result.lower_bound, abs_tol=1e-6)
        if name == "short_cl3_cu5_Balanced":
            rows = benchmark_prefix(solver)
        results.append(result)
    assert len(results) == 4 and sum(len(r.intervals) for r in results) == 5
    return results, rows


if __name__ == "__main__":
    audit()
