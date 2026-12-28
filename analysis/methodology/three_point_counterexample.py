"""Reproduce the fixed-route example in docs/counterexamples/three_point_charging_counterexample.md.

Run from the repository root with python -m analysis.methodology.three_point_counterexample.
"""
from experiments.results import validate_result
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from analysis.methodology import archived_selection
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.schedule import reconstruct as functional_schedule


CAPACITY = 1555.0
POWER = 100.0
CONSUMPTION = 5 / 3  # kWh/km at the model speed of 60 km/h


def example_route(service_at_x, station_b_shift_hours=0.0):
    nodes = (Node("O"), Node("P", service=1.8), Node("A", station=True),
             Node("X", service=service_at_x), Node("B", station=True),
             Node("C", station=True), Node("D"))
    return Route(nodes, (2.0, 5.95, 5.2, 0.15 + station_b_shift_hours, 3.85 - station_b_shift_hours, 0.8))


def check_schedule(timeline, duration, final_soc):
    result = dict(instance_id="three_point_counterexample", feasible=True,
                  total_route_time_hours=duration, activity_timeline=timeline, final_battery_energy_min_kWh=final_soc,
                  battery_capacity_kWh=CAPACITY, energy_consumption_rate_kWh_per_km=CONSUMPTION)
    validate_result(result, dict(method="partial", rest_charge_sync=True, battery_kwh=CAPACITY))
    charges = [(e["cs_node"], round(float(e["arrival_soc_min_kWh"]), 6) + 0.0,
                round(float(e["departure_soc_min_kWh"]), 6)) for e in timeline if e["type"] == "charge"]
    rests = sum(e["type"] == "rest" for e in timeline)
    print(f"  {duration:.6f} h, {rests} daily rest(s), charges (station, arrival kWh, departure kWh) = {charges}")


def compare(service_at_x, station_b_shift_hours=0.0):
    print(f"Service at X = {service_at_x:.2f} h, station B shifted forward {60 * station_b_shift_hours:g} km")
    route = example_route(service_at_x, station_b_shift_hours)
    for mode in ("sample", "breakpoints"):
        print(f"Functional search ({mode})")
        solver = archived_selection.Solver(route, CAPACITY, POWER, CONSUMPTION, policy="partial",
                                   rest_sync=True, charging_fallback=mode)
        label, completed, _ = solver.solve()
        assert completed and label is not None
        timeline, _ = functional_schedule(label, solver)
        check_schedule(timeline, label.resources[0].value(label.lower, solver.rho), label.lower)

    print("Continuous exact search, started without an incumbent")
    solver = exact.Solver(route, CAPACITY, POWER, CONSUMPTION, policy="partial", rest_sync=True)
    label, vertex, completed, bound, _ = solver.solve()
    assert completed and label is not None
    timeline, _, final = exact_schedule(label, vertex, solver)
    check_schedule(timeline, float(final[exact.T]), float(final[exact.SOC]))
    assert -1e-10 <= final[exact.T] - bound <= exact.OPT_TOL
    print(f"  Certified lower bound = {bound:.6f} h")


if __name__ == "__main__":
    compare(1.90)
    compare(1.88)
    compare(1.90, station_b_shift_hours=0.10)
