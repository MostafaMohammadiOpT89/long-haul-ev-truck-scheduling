"""Checks of conditional bounds, interval cuts, clock resets and traceback."""
from dataclasses import replace
from pathlib import Path
import subprocess
import sys

import pytest

from analysis.methodology.bound_selection import BoundSelection, IntervalLabel
from analysis.methodology.charging_cases import CASES
from analysis.methodology.check_deferred_selection import check_plan, repeated_route
from analysis.methodology.direct_breakpoint_counterexample import route as service_route
from analysis.methodology.interval_bounds import (
    Bounds, Empty, T, DR, DB, ER, EB, SOC, TEMP, UNIT, negative, combine,
)
from analysis.methodology.reactive_split import variation
from policies.labeling.functional.schedule import reconstruct


def run(args, overnight=True, **kwargs):
    solver = BoundSelection(*args, rest_sync=overnight, **kwargs)
    best, done, _ = solver.solve()
    assert done and best
    events, _ = reconstruct(best, solver)
    hours = check_plan("bounds", args, overnight, events, best.lower)
    return solver, hours, events


def test_algorithm_runs_without_an_optimizer_or_numerical_packages():
    # -S disables site-packages. This subprocess invokes neither reference.
    script = """
import sys
from analysis.methodology.bound_selection import BoundSelection
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.schedule import reconstruct
nodes = (Node('O'), Node('P',service=1.8), Node('A',True), Node('X',service=1.9),
         Node('B',True), Node('C',True), Node('D'))
s = BoundSelection(Route(nodes,(2.,5.95,5.2,.15,3.85,.8)),1555,100,5/3)
b, done, _ = s.solve()
events, _ = reconstruct(b, s)
assert done and abs(events[-1]['end_time']-36.55)<1e-7 and abs(s.witness[1]-375)<1e-7
assert 'scipy' not in sys.modules and 'numpy' not in sys.modules
"""
    subprocess.run([sys.executable, "-S", "-c", script], check=True,
                   cwd=Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.slug)
def test_constructed_examples(case):
    solver, hours, _ = run(case.args, case.overnight)
    assert hours == pytest.approx(case.expected[-1], abs=1e-7)
    if case.slug == "first-charge":
        assert solver.witness is None
    elif case.slug == "extra-energy":
        assert 920.-1e-7 <= solver.witness[1] <= 930.+1e-7
    else:
        assert solver.witness[1] == pytest.approx(case.target, abs=1e-7)


@pytest.mark.parametrize("minutes", [0., .01, .875, 1.37, 2.993, 3.])
def test_unique_values_are_determined_by_later_constraints(minutes):
    solver, hours, events = run((variation(minutes), 1555., 100., 5/3))
    assert solver.witness[1] == pytest.approx(375+100*minutes/60, abs=1e-7)
    assert hours == pytest.approx(36.55-minutes/60, abs=1e-7)
    b = next(e for e in events if e.get("cs_node") == "B")
    assert b["departure_soc_min_kWh"] == pytest.approx(385., abs=1e-7)


def test_conditional_bounds_survive_several_activities():
    solver, _, _ = run((variation(0.), 1555., 100., 5/3))
    root = solver.witness[0].root
    label = IntervalLabel.begin(root, solver.rho)

    def arrivals(l):
        # On this path DR continues to encode x until the destination.
        rows = Bounds(l.rows)
        for k in (EB, DB, ER, SOC, T):
            rows.remove(k)
        d = sum(solver.route.driving[root.arrival.node:l.node])
        offset = root.arrival.resources[DR].intercept + d
        return tuple((v-offset)/solver.rho for v in
                     (-rows[negative(UNIT[DR])], rows[UNIT[DR]]))

    assert arrivals(label) == pytest.approx((370., 405.))
    label = label.charge(solver).drive(solver).interrupt(solver, "break").visit(solver)
    assert arrivals(label) == pytest.approx((370., 405.))
    label = label.charge(solver, "break")
    assert arrivals(label) == pytest.approx((375., 405.))
    label = label.drive(solver).visit(solver)
    assert arrivals(label) == pytest.approx((375., 375.))


@pytest.mark.parametrize("args,levels", [
    ((service_route(2.349), 420., 1000., 5/3), (3., 3.351, 4.)),
    (CASES[2].args, (920., 924.315, 930.)),
])
def test_replay_interior_and_endpoints_on_same_activity_sequence(args, levels):
    solver, optimum, _ = run(args)
    final = solver.witness[0]
    history, steps = final.history, []
    while history:
        steps.append(history)
        history = history.parent
    for x in levels:
        label = IntervalLabel.begin(replace(final.root, lower=x, upper=x), solver.rho)
        for event in reversed(steps):
            if event.kind == "charge":
                context, paid, _ = event.data
                label = label.charge(solver, context, free=not paid)
            elif event.kind in ("break", "rest"):
                label = label.interrupt(solver, event.kind)
            elif event.kind == "drive":
                label = label.drive(solver)
            else:
                label = label.visit(solver)
            label.rows.simplify()
        best, recovered = label.traceback(solver.rho)
        assert recovered == pytest.approx(x)
        events, _ = reconstruct(best, solver)
        assert check_plan("ties", args, True, events, best.lower) == pytest.approx(optimum)


def test_repeated_conflict_including_an_overnight_charge():
    solver, hours, events = run((repeated_route(1.37), 1555, 100, 5/3))
    assert solver.regular_hours > hours
    assert hours == pytest.approx(88.65-1.37/60, abs=1e-7)
    charges = {e["cs_node"]: e for e in events if e["type"] == "charge"}
    assert charges["B"]["arrival_soc_min_kWh"] == pytest.approx(375.)
    assert charges["B2"]["arrival_soc_min_kWh"] == pytest.approx(375+100*1.37/60)
    assert charges["M"]["sync_window_type"] == "rest"


def test_bounds_with_no_shared_value_and_singleton_intersection():
    rows = Bounds()
    # x >= 370, x >= y-10, x <= 375. Removing x must leave y <= 385.
    rows.window(TEMP, 370., 375.)
    rows.limit(combine(UNIT[SOC], 1, UNIT[TEMP], -1), 10.)
    back = rows.remove(TEMP)
    assert rows[UNIT[SOC]] == 385.
    p = [0.]*7
    p[SOC] = 385.
    back.recover(p)
    assert p[TEMP] == 375.
    with pytest.raises(Empty):
        rows.limit(negative(UNIT[SOC]), -385.01)


def test_timeout_is_incomplete():
    assert BoundSelection(variation(0.), 1555, 100, 5/3).solve(0.)[:2] == (None, False)
