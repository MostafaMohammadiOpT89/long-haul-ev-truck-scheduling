"""Constructed routes for Section 3.3.5. No changes to the production solver.

The experiment deliberately runs the interval discard outside the station
bounds. One extra arrival energy is then retained on the indicated piece
to isolate the loss. The optimal schedule comes from a separate continuous
solve without a supplied incumbent.
"""
from dataclasses import dataclass
from math import isclose

from analysis.methodology import direct_breakpoint_counterexample as direct
from analysis.methodology import multistation_counterexample as multi
from experiments.results import validate_result
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from policies.labeling.functional import labeling_algorithm as functional
from policies.labeling.functional.network import Node, Route, station_section_conditions
from policies.labeling.functional.resource_extensions import charge_interval
from policies.labeling.functional.schedule import reconstruct, validate_route_events


def roadside(service):
    nodes = (Node("O"), Node("P", service=service), Node("A", station=True),
             Node("X", service=1.90), Node("B", station=True), Node("C", station=True), Node("D"))
    return Route(nodes, (2., 2.25, 8.90, .15, 3.85, .8))


@dataclass(frozen=True)
class Case:
    slug: str
    route: Route
    capacity: int
    power: int
    overnight: bool
    piece: tuple
    target: int
    expected: tuple

    @property
    def args(self):
        return self.route, self.capacity, self.power, 5 / 3


CASES = (
    Case("roadside-break", roadside(2.10), 1660, 100, False, (370, 405), 375, (46.20, 36.55)),
    Case("service-limit", direct.route(2.35), 420, 1000, True, (0, 5), 3, (46.505, 36.95)),
    Case("extra-energy", multi.example_route(), 2500, 100, True, (885, 945), 920, (56.55, 56.40)),
    Case("first-charge", roadside(2.55), 1705, 100, False, (375, 405), 375, (36.55, 36.55)),
)


class DiscardExperiment(functional.LabelingAlgorithm):
    """Bypass only the route/scope guard. Keep the other conflict checks."""

    def __init__(self, case, restore=False):
        self.case, self.restore, self.seen = case, restore, False
        super().__init__(*case.args, rest_sync=case.overnight)

    def check_sections(self):
        sections = station_section_conditions(self.route)
        bad, = sections["violations"]
        assert (bad["start"], bad["end"]) == ("A", "B")
        # A non-None return opts into the structural rule for this diagnostic.
        return sections

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        result = super().handle_conflict(label, lower, upper, overlap, context, error)
        lo, hi = self.case.piece
        if (self.route.nodes[label.node].name == "B" and isclose(lo, lower, abs_tol=1e-7)
                and isclose(hi, upper, abs_tol=1e-7) and not self.seen):
            self.seen = True
            if self.restore:
                x = self.case.target
                assert lower < x < upper
                return charge_interval(label.resources, x, x, self.capacity, self.rho, overlap, context)
        return result


def validate(case, events, final_soc, expected):
    validate_route_events(events, case.route)
    hours = events[-1]["end_time"]
    assert isclose(hours, expected, abs_tol=1e-6)
    validate_result(dict(instance_id=case.slug, feasible=True, total_route_time_hours=hours,
                         activity_timeline=events, final_battery_energy_min_kWh=final_soc,
                         battery_capacity_kWh=case.capacity, energy_consumption_rate_kWh_per_km=case.args[-1]),
                    dict(method="partial", rest_charge_sync=case.overnight, battery_kwh=case.capacity))


def compare(case):
    def trial(restore):
        solver = DiscardExperiment(case, restore)
        label, done, _ = solver.solve()
        assert done and label and solver.seen
        events, _ = reconstruct(label, solver)
        validate(case, events, label.lower, case.expected[int(restore)])
        return events

    diagnostic = trial(False)
    continuous = exact.Solver(*case.args, rest_sync=case.overnight)
    label, vertex, done, bound, _ = continuous.solve(60)
    assert done and label and vertex is not None
    optimal, _, final = exact_schedule(label, vertex, continuous)
    assert abs(final[exact.T] - bound) <= exact.OPT_TOL
    validate(case, optimal, final[exact.SOC], case.expected[1])
    check = trial(True) if case.expected[0] > case.expected[1] else diagnostic
    for events in (check, optimal):
        b = next(e for e in events if e.get("cs_node") == "B")
        assert isclose(b["arrival_soc_min_kWh"], case.target, abs_tol=1e-6)
        if not case.overnight:
            stop = next(i for i, e in enumerate(events) if e["type"] == "rest")
            before = events[:stop]
            assert [e.get("cs_node") for e in before if e["type"] == "charge"] == (
                ["A"] if case.slug == "roadside-break" else [])
            assert not any(e.get("sync_window_type") for e in before)
            assert sum(e["type"] == "break" for e in before) == 2
    print(f"{case.slug}   discard {case.expected[0]:g} h   optimum {bound:g} h   "
          f"B {case.target} kWh   verified", flush=True)
    return diagnostic, optimal
