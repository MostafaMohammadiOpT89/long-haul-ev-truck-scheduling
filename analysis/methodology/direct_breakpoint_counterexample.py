"""Reproduce the counterexample in docs/counterexamples/direct_breakpoint_counterexample.md.

From the repository root: python -m analysis.methodology.direct_breakpoint_counterexample
"""
from math import isclose

from experiments.results import validate_result
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from analysis.methodology import archived_selection
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.resources import ELAPSED_B, TIME
from policies.labeling.functional.schedule import reconstruct as functional_schedule


CAPACITY = 420.0
POWER = 1000.0
CONSUMPTION = 5 / 3  # 100 kWh per driving hour at 60 km/h


def route(service_at_p):
    nodes = (
        Node("O"), Node("P", service=service_at_p), Node("F", station=True),
        Node("G", station=True), Node("A", station=True), Node("U", service=0.80),
        Node("X", service=1.22), Node("B", station=True), Node("C", station=True),
        Node("E", station=True), Node("D"),
    )
    return Route(nodes, (1.00, 2.30, 3.60, 2.02, 1.03, 3.10, 0.02, 0.23, 4.10, 0.55))


class OneExtraLevel(archived_selection.Solver):
    """Change only the candidate set at B for the break immediately before service at X."""

    def charging_breakpoints(self, label, lower, upper, overlap, context):
        points = super().charging_breakpoints(label, lower, upper, overlap, context)
        if self.route.nodes[label.node].name == "B" and lower < 3.0 < upper:
            elapsed = label.resources[ELAPSED_B].value(3.0, self.rho)
            if isclose(elapsed, 1.24):
                candidates = sorted({lower, (lower + upper) / 2, upper, *points})
                assert len(candidates) == 3
                assert all(isclose(a, b, abs_tol=1e-8) for a, b in zip(candidates, [0, 2.5, 5]))
                print(f"  Original incoming levels at B: {candidates}. Adding 3 kWh.")
                points.add(3.0)
        return points


def check(name, timeline, duration, final_soc, expected_hours, expected_rests):
    result = dict(instance_id="direct_breakpoint_counterexample", feasible=True,
                  total_route_time_hours=duration, activity_timeline=timeline,
                  battery_capacity_kWh=CAPACITY, energy_consumption_rate_kWh_per_km=CONSUMPTION,
                  final_battery_energy_min_kWh=final_soc)
    assert validate_result(result, dict(method="partial", rest_charge_sync=True, battery_kwh=CAPACITY))
    assert isclose(duration, expected_hours, abs_tol=1e-7, rel_tol=0)
    rests = sum(event["type"] == "rest" for event in timeline)
    assert rests == expected_rests
    at_b = next(event for event in timeline if event.get("cs_node") == "B")
    print(f"{name}: {duration:.6f} h, {rests} daily rest(s), {at_b['arrival_soc_min_kWh']:g} kWh at B")


def compare(service_at_p):
    print(f"Service at P = {service_at_p:g} h")
    instance = route(service_at_p)
    # Only the duration of service at P changes between the two comparisons.
    shift = service_at_p - 2.35
    for cls, rule, name, expected_hours, rests in (
            (archived_selection.Solver, "breakpoints", "Direct breakpoints", 46.505 + shift, 2),
            (OneExtraLevel, "breakpoints", "With 3 kWh at B", 36.95 + shift, 1),
            (archived_selection.Solver, "multistation", "Combined station breakpoints", 36.95 + shift, 1)):
        solver = cls(instance, CAPACITY, POWER, CONSUMPTION, policy="partial",
                     rest_sync=True, charging_fallback=rule)
        label, completed, _ = solver.solve()
        assert completed and label is not None
        events, _ = functional_schedule(label, solver)
        check(name, events, label.resources[TIME].value(label.lower, solver.rho),
              label.lower, expected_hours, rests)

    solver = exact.Solver(instance, CAPACITY, POWER, CONSUMPTION, policy="partial", rest_sync=True)
    label, vertex, completed, bound, _ = solver.solve()  # no warm start
    assert completed and label is not None
    events, _, final = exact_schedule(label, vertex, solver)
    check("Exact search", events, float(final[exact.T]), float(final[exact.SOC]), 36.95 + shift, 1)
    assert -1e-10 <= final[exact.T] - bound <= exact.OPT_TOL
    print(f"  Certified lower bound: {bound:.6f} h")


if __name__ == "__main__":
    compare(2.35)
    compare(2.349)
