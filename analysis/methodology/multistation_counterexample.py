"""Reproduce docs/counterexamples/multistation_breakpoint_counterexample.md from the repository root.

python -m analysis.methodology.multistation_counterexample
"""
from math import isclose

from experiments.results import validate_result
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from analysis.methodology import archived_selection
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.resources import TIME
from policies.labeling.functional.schedule import reconstruct as functional_schedule


CAPACITY, POWER, CONSUMPTION = 2500., 100., 5 / 3


def example_route():
    nodes = (Node("O"), Node("P", service=2.50), Node("A", station=True),
             Node("U", service=.65), Node("X", service=1.60), Node("B", station=True),
             Node("C", station=True), Node("D"))
    return Route(nodes, (2., 5.95, 2.05, 2.90, 4., .10, 9.20))


class OneExtraLevel(archived_selection.Solver):
    """Add a single arrival value on the relevant incoming piece at B."""

    def charging_breakpoints(self, label, lower, upper, overlap, context):
        points = super().charging_breakpoints(label, lower, upper, overlap, context)
        if self.route.nodes[label.node].name == "B" and isclose(lower, 885.) and isclose(upper, 945.):
            candidates = {round(x, 7) for x in (lower, (lower + upper) / 2, upper, *points)}
            assert candidates == {885., 915., 945.}
            points.add(920.)
        return points


def check_schedule(timeline, duration, final_soc):
    result = dict(instance_id="multistation_counterexample", feasible=True,
                  total_route_time_hours=duration, activity_timeline=timeline,
                  battery_capacity_kWh=CAPACITY, energy_consumption_rate_kWh_per_km=CONSUMPTION,
                  final_battery_energy_min_kWh=final_soc)
    assert validate_result(result, dict(method="partial", rest_charge_sync=True, battery_kwh=CAPACITY))
    assert sum(event["type"] == "rest" for event in timeline) == 2
    # A is the only charger before B, which is 1,690 kWh from the origin.
    purchased = sum(event["energy_charged_min_kWh"] for event in timeline if event.get("cs_node") == "A")
    return CAPACITY + purchased - 1690.


def compare():
    route = example_route()
    for cls, name, expected_time, expected_energy in (
            (archived_selection.Solver, "Combined station breakpoints", 56.55, 945.),
            (OneExtraLevel, "Add 920 kWh on the piece at B", 56.40, 920.)):
        solver = cls(route, CAPACITY, POWER, CONSUMPTION, charging_fallback="multistation")
        label, completed, _ = solver.solve()
        assert completed and label is not None
        events, _ = functional_schedule(label, solver)
        duration = label.resources[TIME].value(label.lower, solver.rho)
        energy = check_schedule(events, duration, label.lower)
        assert isclose(duration, expected_time, abs_tol=1e-7)
        assert isclose(energy, expected_energy, abs_tol=1e-7)
        print(f"{name}: {duration:.6f} h, arrival at B {energy:g} kWh")

    solver = exact.Solver(route, CAPACITY, POWER, CONSUMPTION)
    label, vertex, completed, bound, _ = solver.solve()
    assert completed and label is not None
    events, _, final = exact_schedule(label, vertex, solver)
    duration = final[exact.T]
    energy = check_schedule(events, duration, final[exact.SOC])
    assert isclose(duration, 56.40, abs_tol=1e-7)
    assert -1e-7 <= duration - bound <= exact.OPT_TOL
    assert 920. - 1e-7 <= energy <= 930. + 1e-7
    print(f"Exact search: {duration:.6f} h, arrival at B {energy:g} kWh, lower bound {bound:.6f} h")


if __name__ == "__main__":
    compare()
