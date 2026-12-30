"""Continuous witnesses, correlated dominance, and independent physical replay."""
import numpy as np
import pytest

from policies.labeling.polyhedral.geometry import Polytope
from policies.labeling.polyhedral.solver import Solver, Label, dominates, T, DR, EB, SOC, REM, LIMITS
from policies.labeling.polyhedral.schedule import reconstruct
from policies.labeling.functional.network import Node, Route
from experiments.results import validate_labeling_clocks


def test_clip_retains_new_interior_vertex_and_predecessor_witness():
    parent = np.array([[0., 0.], [2., 0.], [0., 2.]])
    poly = Polytope.from_parent(parent, [1, 1])
    poly.clip([1, 0], 1)
    assert sorted(map(tuple, poly.points)) == [(0, 0), (0, 2), (1, 0), (1, 1)]
    assert poly.weights @ parent == pytest.approx(poly.points)
    assert poly.weights.min() >= 0
    assert poly.weights.sum(axis=1) == pytest.approx(np.ones(4))


def test_conditioned_hull_preserves_recorded_precision_case():
    from pathlib import Path
    from scipy.optimize import linprog
    # Captured from an actual P=500 kW paper run that raised QhullError before
    # intrinsic-coordinate conditioning. Check coverage, not just "no error".
    with np.load(Path(__file__).parent / "fixtures/polyhedral_hull_precision_case.npz") as data:
        points, scales = data['points'], data['scales']
    poly = Polytope.from_parent(points, scales)
    poly.reduce()
    assert poly.weights @ points == pytest.approx(poly.points)
    retained = poly.points / scales
    equality = np.vstack((retained.T, np.ones(len(retained))))
    for point in points / scales:
        if np.min(np.max(np.abs(retained - point), axis=1)) < 1e-10:
            continue
        rhs = np.append(point, 1.)
        result = linprog(np.zeros(len(retained)), A_eq=equality, b_eq=rhs,
                         bounds=(0., None), method='highs')
        assert result.success
        assert np.max(np.abs(equality @ result.x - rhs)) < 1e-8


def test_hull_failure_keeps_complete_continuous_intersection(monkeypatch):
    import policies.labeling.polyhedral.geometry as geometry
    from scipy.spatial import QhullError

    def failing_hull(*args, **kwargs):
        raise QhullError('Forced failure exercises the conservative representation')

    monkeypatch.setattr(geometry, 'ConvexHull', failing_hull)
    parent = np.array([[0., 0.], [2., 0.], [2., 2.], [0., 2.]])
    statistics = {}
    poly = Polytope.from_parent(parent, [1., 1.], statistics)
    poly.clip([1., 0.], 1.)
    assert statistics['convex_hull_fallbacks'] >= 2
    assert statistics['maximum_hull_fallback_points'] >= 4
    assert poly.weights @ parent == pytest.approx(poly.points)
    assert poly.weights.min() >= 0
    assert poly.weights.sum(axis=1) == pytest.approx(np.ones(len(poly.points)))
    # All four vertices of the true rectangle remain, while every additional
    # diagonal intersection is inside it. No sampled SOC grid is involved.
    for corner in ([0., 0.], [0., 2.], [1., 0.], [1., 2.]):
        assert np.min(np.max(np.abs(poly.points - corner), axis=1)) < 1e-10
    assert poly.points[:, 0].min() >= 0 and poly.points[:, 0].max() <= 1.
    assert poly.points[:, 1].min() >= 0 and poly.points[:, 1].max() <= 2.


def test_recorded_wide_merge_failure_loses_no_point():
    from pathlib import Path
    from scipy.optimize import linprog
    with np.load(Path(__file__).parent / 'fixtures/polyhedral_hull_wide_merge_case.npz') as data:
        points, scales = data['points'], data['scales']
    poly = Polytope.from_parent(points, scales).reduce()
    assert poly.weights @ points == pytest.approx(poly.points)
    retained = poly.points / scales
    equality = np.vstack((retained.T, np.ones(len(retained))))
    for point in points / scales:
        if np.min(np.max(np.abs(retained - point), axis=1)) < 1e-10:
            continue
        rhs = np.append(point, 1.)
        result = linprog(np.zeros(len(retained)), A_eq=equality, b_eq=rhs, bounds=(0., None), method='highs')
        assert result.success and np.max(np.abs(equality @ result.x - rhs)) < 1e-8


def test_pointwise_maximal_drive_keeps_interior_boundary_and_zero(monkeypatch):
    solver = Solver(Route((Node('o'), Node('d')), (2.,)), 500., 350., 1.49)
    points = np.array([[1., 1., 1., 1., 1., 100., 2.],
                       [4., 4., 4., 4., 4., 300., 2.]])
    children = []
    monkeypatch.setattr(solver, 'child', lambda label, poly, *args, **kwargs: children.append(poly))
    solver.drive(Label(0, 'fit', points))
    assert children[0].points == pytest.approx(points)  # immediate stop retained
    assert children[0].weights == pytest.approx(np.eye(2))
    saw_interior_switch = False
    for poly in children[1:]:
        incoming = poly.weights @ points
        delta = np.minimum(incoming[:, REM], np.min(np.asarray(LIMITS) - incoming[:, :5], axis=1))
        assert poly.points[:, :5] == pytest.approx(incoming[:, :5] + delta[:, None])
        assert poly.points[:, REM] == pytest.approx(incoming[:, REM] - delta)
        assert poly.points[:, SOC] == pytest.approx(incoming[:, SOC])
        saw_interior_switch |= np.any(np.max(np.abs(poly.weights - [.5, .5]), axis=1) < 1e-8)
    assert saw_interior_switch  # g switches from remaining distance to break clock


@pytest.mark.parametrize('state,remaining,expected', [
    ('fit', 1., None), ('dull', 1., None), ('fit', 0., 'break'),
    ('dull', 0., 'break'), ('original', 0., 'break'),
])
def test_sync_flag_is_retained_only_when_current_window_can_be_used(state, remaining, expected):
    solver = Solver(Route((Node('s', True), Node('d')), (1.,)), 500., 350., 1.49)
    points = np.zeros((1, 7)); points[0, SOC] = 100.; points[0, REM] = remaining
    label = Label(0, state, points, sync_kind='break')
    solver.admit(label)
    assert label.sync_kind == expected


def test_dominance_cannot_mix_independent_clock_minima():
    points = np.zeros((2, 7))
    points[0, [DR, EB]] = [1, 3]
    points[1, [DR, EB]] = [3, 1]
    points[:, SOC] = 100
    a = Label(0, "fit", points)
    target = points[:1].copy()
    target[0, [DR, EB]] = [1.5, 1.5]
    b = Label(0, "fit", target)
    assert not dominates(a, b, np.ones(7))
    target[0, [DR, EB]] = [2, 2]
    assert dominates(a, b, np.ones(7))  # interior convex combination is a witness


@pytest.mark.parametrize("driving,expected", [((1., 1.), 2.), ((3., 3.), 6.75), ((5., 5.), 21.75)])
def test_continuous_regulatory_schedule(driving, expected):
    route = Route((Node("o"), Node("middle"), Node("d")), driving)
    solver = Solver(route, 10000, 350, 1.49)
    best, vertex, complete, bound, _ = solver.solve(15)
    assert complete and best is not None
    timeline, _, final = reconstruct(best, vertex, solver)
    assert final[T] == pytest.approx(expected)
    assert bound == pytest.approx(expected)
    validate_labeling_clocks(timeline)


def test_charging_with_service_and_break_keeps_feasible_witness():
    route = Route((Node("o"), Node("s1", True), Node("c", service=.4), Node("s2", True), Node("d")),
                  (2., 1., 1., 2.))
    solver = Solver(route, 350., 150., 1.49)
    best, vertex, complete, bound, _ = solver.solve(30)
    assert complete and best is not None
    timeline, _, final = reconstruct(best, vertex, solver)
    assert final[T] >= 7.15 - 1e-7
    validate_labeling_clocks(timeline)
    assert any(e["type"] == "charge" for e in timeline)


@pytest.mark.parametrize("driving,capacity,power,service", [
    ((1.5, 1., 1., 1.5), 280., 180., .4),
    ((1., 1., 1., 1.5), 250., 100., .6),
    ((2., 1., 1., 2.), 350., 150., .4),
    ((1.5, 1.2, 1.1, 1.3), 300., 120., .8),
])
def test_agrees_with_independent_exhaustive_whole_route_lp(driving, capacity, power, service):
    from tests.enumerated_lp import solve
    route = Route((Node("o"), Node("s1", True), Node("c", service=service), Node("s2", True), Node("d")), driving)
    solver = Solver(route, capacity, power, 1.49)
    best, vertex, complete, _, _ = solver.solve(30)
    assert complete and best is not None
    timeline, _, final = reconstruct(best, vertex, solver)
    validate_labeling_clocks(timeline)
    oracle, count = solve(route, capacity, power, 1.49, final[T])
    assert count > 1
    assert final[T] == pytest.approx(oracle, abs=1e-7)


def test_polyhedral_charging_retains_interior_choices(monkeypatch):
    import json
    from pathlib import Path
    from policies.labeling.functional.resources import ResourceFunction
    data = json.loads((Path(__file__).parent / "fixtures/functional_charging_gap.json").read_text())
    rho = data["rho_hours_per_kwh"]
    curves = [ResourceFunction(c["constant"] if c["constant"] is not None else -np.inf,
                    c["affine_intercept"] if c["affine_intercept"] is not None else -np.inf)
              for c in data["incoming_resources"]]
    lo, hi = data["lower_soc_kwh"], data["upper_soc_kwh"]
    points = np.array([[*(c.value(x, rho) for c in curves), x, 0.] for x in (lo, hi)])
    solver = Solver(Route((Node("s", True), Node("d")), (1.,)), 500., 1 / rho, 1.49)
    captured = []
    monkeypatch.setattr(solver, "charged_start", lambda label, poly, context: captured.append(poly))
    solver.charge_start(Label(0, "original", points))
    assert len(captured) == 1
    poly = captured[0]
    quarter = lo + .25 * (hi - lo)
    poly.coordinate(SOC, lower=300., upper=300.)
    # Joint future caps isolate a narrow incoming interval missed by L/M/U.
    assert poly.coordinate(DR, upper=curves[DR].value(quarter + .1, rho)) is not None
    assert poly.coordinate(EB, upper=curves[EB].value(quarter - .1, rho) + rho * (300 - quarter + .1)) is not None
    incoming = poly.weights @ points[:, SOC]
    assert incoming.min() == pytest.approx(quarter - .1)
    assert incoming.max() == pytest.approx(quarter + .1)


def test_time_limit_returns_a_bound_without_claiming_completion():
    solver = Solver(Route((Node("o"), Node("m"), Node("d")), (3., 3.)), 1000., 350., 1.49)
    best, _, complete, bound, _ = solver.solve(0., incumbent=9.)
    assert best is None and not complete
    assert 6 <= bound <= 6.75


def test_polyhedral_plan_has_its_own_identity():
    from experiments.schema import make_job, validate_job
    polyhedral = make_job("short_cl1_cu2", labeling_algorithm="polyhedral")
    functional = make_job("short_cl1_cu2", labeling_algorithm="functional")
    assert polyhedral["run_id"] != functional["run_id"]
    assert "charging_fallback" not in polyhedral["configuration"]
    assert validate_job(polyhedral) == polyhedral


def test_certificate_keeps_a_real_sub_tolerance_gap():
    solver = Solver(Route((Node("o"), Node("d")), (1.,)), 1000., 350., 1.49)
    _, _, complete, lower, _ = solver.solve(incumbent=1.0000005)
    assert complete
    assert lower == pytest.approx(1., abs=1e-10)
    assert solver.upper - lower == pytest.approx(.0000005)


@pytest.mark.parametrize("policy,expected", [("partial", 6.75), ("full", 6 + 268.2 / 350)])
def test_polyhedral_full_policy_and_extended_break(policy, expected):
    solver = Solver(Route((Node("o"), Node("s", True), Node("d")), (3., 3.)),
                    500., 350., 1.49, policy=policy)
    best, vertex, complete, _, _ = solver.solve(10.)
    assert complete and best is not None
    timeline, _, final = reconstruct(best, vertex, solver)
    validate_labeling_clocks(timeline)
    assert final[T] == pytest.approx(expected)
    if policy == "full":
        assert all(e['departure_soc_min_kWh'] == pytest.approx(500.) for e in timeline if e['type'] == 'charge')


def test_analysis_preserves_polyhedral_solver_and_certificate():
    from experiments.schema import make_job
    from experiments.analyse import as_analysis_record
    row = dict(make_job("short_cl1_cu2", labeling_algorithm="polyhedral")["configuration"],
               batch_id="test", status="ok", activity_timeline=[], optimality_proven=True, best_bound_hours=32.)
    record = as_analysis_record(row, 0)
    assert record['configuration']['job_algorithm'] == 'polyhedral_labeling'
    assert record['result']['optimality_proven'] is True


def test_lower_bound_limits_free_rest_energy_to_one_battery():
    route = Route((Node('o'), Node('s1', True), Node('s2', True), Node('s3', True), Node('d')),
                  (3., 3., 3., 3.))
    solver = Solver(route, 300., 350., 1.49)
    point = np.zeros((1, 7)); point[0, SOC] = 300.
    bound = solver.lower_bound(Label(0, 'original', point))
    # One required rest and one required break cannot hide all 772.8 kWh of
    # charging: they can hide at most 300 + 262.5 kWh. A feasible 24.5 h
    # schedule takes breaks at s1/s3 and a rest at s2.
    assert bound == pytest.approx(12 + 11.75 + (772.8 - 300 - 262.5) / 350)
    assert 23.75 < bound <= 24.5
    _, _, complete, lower, _ = solver.solve(10., incumbent=24.5)
    assert complete and lower <= 24.5 + 1e-7
