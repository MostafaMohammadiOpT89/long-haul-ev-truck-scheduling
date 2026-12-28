"""Test splitting an arrival interval at B and revisiting it after a drive.

Run with python -m analysis.methodology.reactive_split from the repository root.
Only the experiment subclasses the functional solver. This targeted retry is
a heuristic: it can miss effects across another charge or a daily rest.
"""
from dataclasses import replace
from math import isclose

from analysis.methodology import direct_breakpoint_counterexample as two_stations
from analysis.methodology import multistation_counterexample as later_rest
from analysis.methodology import three_point_counterexample as original
from experiments.results import validate_result
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.resource_extensions import ChargingSlopeConflict, charge_interval
from policies.labeling.functional.resources import (
    ELAPSED_B, EPS, LIMITS, TIME, interval_boundaries,
)
from policies.labeling.functional.schedule import reconstruct
from analysis.methodology.archived_selection import Solver


class MidpointSplit(Solver):
    """Extend both halves with their endpoints and midpoints, using only the interval."""

    def charging_breakpoints(self, label, lower, upper, overlap, context):
        # The base method already adds both endpoints and the midpoint.
        return ((3 * lower + upper) / 4, (lower + 3 * upper) / 4)


def conflicts(label, lo, hi, solver):
    """Test the ordinary selection rule for an unsynchronized charging arc."""
    try:
        charge_interval(label.resources, lo, hi, solver.capacity, solver.rho)
    except ChargingSlopeConflict:
        return True
    return False


class RetryAfterDrive(Solver):
    """Reopen the last arrival label when the six-hour limit cuts a drive short."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.retries = []

    def extend(self, label, kind):
        if (kind == "break" and label.time_to_next > EPS and label.action[0] == "drive"
                and isclose(label.resources[ELAPSED_B].value(label.lower, self.rho),
                            LIMITS[ELAPSED_B], abs_tol=EPS)):
            self.retry(label)
        yield from super().extend(label, kind)

    def retry(self, stopped):
        # START already reserved the entire leg. Undo those reservations to
        # recover the last departure energy, including the unfinished drive.
        departure = stopped.lower
        charged = stopped.parent
        while charged.action and charged.action[0] in {"drive", "visit", "start"}:
            if charged.action[0] == "start":
                departure += charged.action[1]
            charged = charged.parent
        if not charged.action or charged.action[0] != "charge":
            return
        piece, arrival = charged.action[1], charged.parent
        if piece.context or arrival.sync_kind:
            return
        x = piece.incoming(departure)
        points = interval_boundaries((*arrival.resources, arrival.suffix), arrival.lower, arrival.upper, self.rho)
        for lo, hi in zip(points, points[1:]):
            if hi - lo <= EPS or not isclose(lo, x, abs_tol=EPS):
                continue
            if not conflicts(arrival, lo, hi, self):
                continue
            # Each additional incoming kWh saves rho hours on the break
            # clock after charging. Stay inside this affine piece and keep
            # enough of the charge at this station to make the shift feasible.
            if arrival.resources[ELAPSED_B].slope(lo, hi, self.rho) != 0:
                continue
            cut = x + stopped.time_to_next / self.rho
            if not lo + EPS < cut < hi - EPS or cut > departure + EPS:
                continue
            self.retries.append((arrival, lo, hi, departure, stopped.time_to_next, cut))
            # The existing children remain in the search. Only the new shared
            # boundary is needed for the retry. All normal windows still apply.
            self.expand(replace(arrival, lower=cut, upper=cut))


def variation(minutes):
    """Keep the entire route through B, and the B-C driving distance, fixed."""
    route = original.example_route(1.90)
    if not minutes:
        return route
    hours = minutes / 60
    return Route(route.nodes[:5] + (Node("Y", service=hours),) + route.nodes[5:],
                 route.driving[:4] + (1.0, 2.85, 0.8 - hours))


def run(cls, route, data=original):
    args = (route, data.CAPACITY, data.POWER, data.CONSUMPTION)
    if cls is exact.Solver:
        solver = cls(*args)
        best, vertex, completed, bound, _ = solver.solve()
        assert completed and best is not None
        events, _, final = exact_schedule(best, vertex, solver)
        duration, soc = float(final[exact.T]), float(final[exact.SOC])
        assert -1e-7 <= duration - bound <= exact.OPT_TOL
    else:
        mode = "breakpoints" if cls is MidpointSplit else "sample"
        solver = cls(*args, charging_fallback=mode)
        best, completed, _ = solver.solve()
        assert completed and best is not None
        events, _ = reconstruct(best, solver)
        duration, soc = best.resources[TIME].value(best.lower, solver.rho), best.lower
    result = dict(instance_id="reactive_split", feasible=True, total_route_time_hours=duration,
                  activity_timeline=events, final_battery_energy_min_kWh=soc,
                  battery_capacity_kWh=data.CAPACITY, energy_consumption_rate_kWh_per_km=data.CONSUMPTION)
    validate_result(result, dict(method="partial", rest_charge_sync=True, battery_kwh=data.CAPACITY))
    return duration, events, solver


def check_original():
    route = variation(0)
    baseline, _, _ = run(Solver, route)
    bisected, _, _ = run(MidpointSplit, route)
    retried, _, solver = run(RetryAfterDrive, route)
    assert isclose(baseline, 45.15) and isclose(bisected, baseline)
    print(f"Original route (hours)   endpoints + midpoint {baseline:g}   "
          f"bisected {bisected:g}   retry {retried:g}")
    (arrival, lo, hi, departure, shortfall, cut), = solver.retries
    assert all(isclose(a, b) for a, b in zip((lo, hi, departure, shortfall, cut),
                                            (370, 405, 385, 3 / 60, 375)))
    for boundary in ((lo + hi) / 2, cut):
        assert conflicts(arrival, lo, boundary, solver) and conflicts(arrival, boundary, hi, solver)
    print("Departure at B with 385 kWh. Times and driver clocks in minutes")
    print("Arrival kWh    Charge    Departure    Daily driving    Elapsed since break")
    for x in (370, 375, 380, 385):
        charge = (departure - x) * solver.rho
        t, dr, _, _, eb = (r.value(x, solver.rho) for r in arrival.resources)
        print(f"{x:11g} {60*charge:9g} {60*(t+charge):12g} {60*dr:16g} {60*(eb+charge):22g}")


def compare():
    print("Service after B (min)   Arrival B (kWh)   Departure B (kWh)   Retry (h)   Exact (h)")
    for minutes in (0, 0.6, 1.2, 1.5, 1.8, 2.4, 3):
        route = variation(minutes)
        retry, events, _ = run(RetryAfterDrive, route)
        optimum, reference, _ = run(exact.Solver, route)
        assert isclose(retry, optimum, abs_tol=1e-7)
        for schedule in (events, reference):
            charge = next(e for e in schedule if e.get("cs_node") == "B")
            x, y = charge["arrival_soc_min_kWh"], charge["departure_soc_min_kWh"]
            assert isclose(x, 375 + minutes * original.POWER / 60) and isclose(y, 385)
        print(f"{minutes:21g} {x:17g} {y:19g} {retry:11g} {optimum:11g}")

    # The restriction to the last charging arc misses both examples.
    for data, route in ((two_stations, two_stations.route(2.35)),
                        (later_rest, later_rest.example_route())):
        retry, _, _ = run(RetryAfterDrive, route, data)
        optimum, _, _ = run(exact.Solver, route, data)
        print(f"{data.__name__.split('.')[-1]}   retry {retry:g} h   exact {optimum:g} h")
        assert retry > optimum + exact.OPT_TOL


if __name__ == "__main__":
    check_original()
    compare()
