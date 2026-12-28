"""Reproduce the long station section in the conditional bounds appendix.

Run python -m analysis.methodology.base_case_counterexample from the project root.
The irregular station locations are part of this constructed route. Use
uniform_route to place stations with the benchmark rule on the same customer trip.
"""
from math import isclose

from common.route import build_stops
from main_parameter_settings import BASE_SCENARIO, SPEED_KMH
from policies.labeling.functional.network import (
    Node, Route, route_from_stops, station_section_conditions,
)
from policies.labeling.functional.schedule import reconstruct
from .archived_selection import Solver as ThreePoint
from .check_bound_selection import compare
from .check_deferred_selection import check_plan


def route(p_minutes=105, x_minutes=110):
    """Cumulative distances in km. Only the section A to B exceeds a limit."""
    km = (0, 100, 165, 330, 530, 792, 797, 1002, 1077)
    stops = (Node("O"), Node("P", service=p_minutes / 60),
             Node("F", True), Node("G", True), Node("A", True),
             Node("X", service=x_minutes / 60), Node("B", True),
             Node("E", True), Node("D"))
    return Route(stops, tuple((b - a) / SPEED_KMH for a, b in zip(km, km[1:])))


def uniform_route(spacing, visits=None):
    """Place stations from the origin. Visits give name, cumulative km and minutes."""
    if visits is None:
        visits = (("P", 100, 105), ("X", 792, 110), ("D", 1077, 0))
    legs = []
    start, previous = "O", 0
    for end, km, minutes in visits:
        legs.append({"from": start, "to": end, "distance": round(km - previous, 6),
                     "service_time": minutes / 60})
        start, previous = end, km
    return route_from_stops(build_stops(legs, spacing))


def uniform_counterexamples():
    """Tightly timed variants with four customers and the benchmark placement rule."""
    yield 255, uniform_route(255, (
        ("P", 100, 70), ("Q", 400, 69.75), ("U", 510.15, 45),
        ("X", 764.95, 60.25), ("D", 1050.1, 0),
    ))
    yield 255.5, uniform_route(255.5, (
        ("P", 100, 70), ("Q", 400, 68.5), ("U", 511.1, 45.6),
        ("X", 766.4, 59.5), ("D", 1051.06, 0),
    ))


def parameters(trip):
    return (trip, BASE_SCENARIO["battery_kwh"], BASE_SCENARIO["charging_power_kw"],
            BASE_SCENARIO["consumption_kwh_per_km"])


def three_point_hours(args):
    """Diagnostic outside the sufficient conditions, using the historical rule."""
    algorithm = ThreePoint(*args, rest_sync=True, charging_fallback="sample")
    label, complete, _ = algorithm.solve(30)
    if not complete or label is None:
        raise RuntimeError("The three-point comparison did not produce a complete result")
    events, _ = reconstruct(label, algorithm)
    return check_plan("three-point", args, True, events, label.lower)


def report(name, trip):
    print(name)
    args = parameters(trip)
    print("Section violations", station_section_conditions(trip)["violations"])
    result = compare(name, args, True, None, 30)
    if result["status"] != "match":
        raise RuntimeError(result)
    print(f"Arrival at {result['site']} in traceback: {result['x_kwh']:.6f} kWh")
    print(f"Ordinary search without the section check: {60 * result['ordinary_h']:.6f} min")
    print(f"Historical three-point rule: {60 * three_point_hours(args):.6f} min")
    print(f"Conditional bounds: {60 * result['hours']:.6f} min")
    print(f"Independent reference: {60 * result['reference_h']:.6f} min")
    print(f"Reference lower bound: {60 * result['lower_h']:.6f} min")


def main():
    report("Appendix example", route())
    # These are controls for this route, not a test of all possible routes.
    for spacing in (BASE_SCENARIO["station_spacing_km"], 150, 200, 250, 265, 270):
        row = compare(f"spacing {spacing}", parameters(uniform_route(spacing)), True, None, 30)
        if row["status"] != "match":
            raise RuntimeError(row)
        improved = not isclose(row["ordinary_h"], row["hours"], abs_tol=1e-7)
        print(f"Uniform {spacing:g} km, conditions satisfied = {row['gap_ok']}, "
              f"conditional bounds improved the ordinary search = {improved}")
    for spacing, trip in uniform_counterexamples():
        report(f"Four customers and stations every {spacing:g} km", trip)


if __name__ == "__main__":
    main()
