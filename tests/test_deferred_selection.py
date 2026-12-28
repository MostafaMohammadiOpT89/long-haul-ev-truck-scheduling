"""Value, traceback, and continuous-interval checks for deferred charging."""
from dataclasses import replace

import numpy as np
import pytest

from analysis.methodology import direct_breakpoint_counterexample as direct
from analysis.methodology.charging_cases import CASES
from analysis.methodology.check_deferred_selection import check_plan, repeated_route
from analysis.methodology.deferred_selection import Continuation, DeferredSelection, postponement_end
from analysis.methodology.reactive_split import variation
from policies.labeling.exact import solver as reference
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.schedule import reconstruct


def solve(args, overnight=True, **kwargs):
    algorithm = DeferredSelection(*args, rest_sync=overnight, **kwargs)
    label, complete, _ = algorithm.solve()
    assert complete and label is not None
    events, _ = reconstruct(label, algorithm)
    hours = check_plan("test", args, overnight, events, label.lower)
    assert hours == pytest.approx(label.resources[0].value(label.lower, algorithm.rho), abs=1e-7)
    return algorithm, hours, events


def optimal_range(solver):
    branch, point = solver.witness
    return branch.optimal_arrivals(point, solver.rho)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.slug)
def test_known_examples(case):
    solver, hours, _ = solve(case.args, case.overnight)
    assert hours == pytest.approx(case.expected[1], abs=1e-7)
    assert solver.regular_hours == pytest.approx(case.expected[0], abs=1e-7)
    if case.slug == "first-charge":
        assert solver.witness is None
    else:
        upper = 930. if case.slug == "extra-energy" else case.target
        assert optimal_range(solver) == pytest.approx((case.target, upper), abs=1e-7)


@pytest.mark.parametrize("minutes", [0., .01, .875, 1.37, 2.993, 3.])
def test_same_prefix_requires_different_interior_levels(minutes):
    solver, hours, events = solve((variation(minutes), 1555., 100., 5/3))
    x = 375 + 100 * minutes / 60
    assert hours == pytest.approx(36.55 - minutes/60, abs=1e-7)
    assert optimal_range(solver) == pytest.approx((x, x), abs=1e-7)
    b = next(e for e in events if e.get("cs_node") == "B")
    assert b["arrival_soc_min_kWh"] == pytest.approx(x, abs=1e-7)
    assert b["departure_soc_min_kWh"] == pytest.approx(385., abs=1e-7)


def test_later_constraints_narrow_an_earlier_interval():
    solver, _, _ = solve((variation(0.), 1555, 100, 5/3))
    branch = Continuation.begin(solver.witness[0].root, solver.rho)

    def projection():
        objective = np.zeros(branch.state.shape[1])
        objective[1] = 1.
        return tuple(branch.root.lower + branch.minimize(sign * objective)[1] / solver.rho
                     for sign in (1, -1))

    assert projection() == pytest.approx((370, 405))
    branch = branch.start(solver).interrupt("break").finish(solver.route.nodes[-2])
    # The last break may still have been on the road.
    assert projection() == pytest.approx((370, 405))
    branch = branch.start(solver, "break")
    assert projection() == pytest.approx((375, 405))
    branch = branch.finish(solver.route.nodes[-1])
    assert projection() == pytest.approx((375, 375))


def test_service_slack_gives_a_continuum_and_each_endpoint_replays():
    args = (direct.route(2.349), 420, 1000, 5/3)
    solver, hours, _ = solve(args)
    assert optimal_range(solver) == pytest.approx((3., 4.), abs=1e-7)
    branch, _ = solver.witness
    for soc in (3., 3.351, 4.):
        constrained = branch.fork(0)
        x = np.zeros(branch.state.shape[1])
        x[1] = 1.
        value = (soc - branch.root.lower)*solver.rho
        constrained.limit(x, value)
        constrained.limit(-x, -value)
        point = constrained.minimize(branch.state[0])
        assert point is not None
        label = constrained.traceback(point, solver.rho)
        events, _ = reconstruct(label, solver)
        assert check_plan("tie", args, True, events, label.lower) == pytest.approx(hours, abs=1e-7)


def test_partial_postponement_is_an_actual_split():
    route = Route((Node("O"), Node("A", True), Node("P", service=.75),
                   Node("X", service=3.25), Node("B", True), Node("Y", service=.75),
                   Node("Z", service=3.25), Node("W", service=4.), Node("D")),
                  (2., .15, 4.25, .75, 3., 3., 1., 2.))
    args = route, 1072.8, 50, 1.49
    fast, hours, _ = solve(args, False)
    full, baseline, _ = solve(args, False, postpone=False)
    assert fast.split == 1 and len(full.conflicts) == 1
    conflict, = full.conflicts
    cut = postponement_end(conflict.arrival, full.rho)
    assert conflict.lower < cut < conflict.upper
    assert fast.conflicts[0].lower == pytest.approx(cut)
    assert hours == pytest.approx(baseline, abs=1e-7)


def test_two_interior_choices_and_a_synchronized_daily_rest():
    args = repeated_route(1.37), 1555., 100., 5/3
    solver, hours, events = solve(args)
    ref = reference.Solver(*args)
    _, _, done, lower, _ = ref.solve()
    assert done and hours == pytest.approx(lower, abs=reference.OPT_TOL)
    assert solver.regular_hours > hours
    charges = {e["cs_node"]: e for e in events if e["type"] == "charge"}
    assert charges["B"]["arrival_soc_min_kWh"] == pytest.approx(375.)
    assert charges["B2"]["arrival_soc_min_kWh"] == pytest.approx(375 + 100 * 1.37/60)
    assert charges["M"]["sync_window_type"] == "rest"


def test_range_and_timeout_are_different_outcomes():
    route = variation(0.)
    limited = DeferredSelection(route, 1555., 100., 5/3)
    assert limited.solve(0.)[:2] == (None, False)
    impossible = DeferredSelection(route, 100., 100., 5/3)
    assert impossible.solve()[:2] == (None, True)
    assert impossible.lp_count == 0
    with pytest.raises(ValueError, match="partial"):
        DeferredSelection(route, 1555., 100., 5/3, policy="full")
    bad = replace(route, nodes=tuple(replace(n, service=1.) if n.station else n for n in route.nodes))
    with pytest.raises(ValueError, match="service"):
        DeferredSelection(bad, 1555., 100., 5/3)
