"""Independent scalar checks of the revised methodology, graph and integration."""
from dataclasses import replace
from math import inf
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.paths import BENCHMARK
from experiments.schema import make_job, validate_job
from experiments.results import validate_labeling_clocks, validate_result
from policies.labeling.functional.network import Node, Route, load_route
from policies.labeling.functional.resources import (
    Curve, ZERO, LIMITS, EPS, charge_interval, residual, restrict_leq,
    UnsupportedChargingInterval, sample_charge_interval, direct_charge_breakpoints,
)
from policies.labeling.functional.solver import Label, Solver, dominates
from policies.labeling.functional.schedule import reconstruct


def scalar_charge(values, incoming, outgoing, rho, context):
    """Direct Table-4 evaluation; deliberately independent of charge_interval."""
    h = {None: 0.0, "break": .75, "rest": 11.0}[context]
    extra = max(0.0, rho * (outgoing - incoming) - h)
    t, dr, db, er, eb = values
    return (t + extra, dr, db, 0.0 if context == "rest" else er + extra,
            0.0 if context else eb + extra)


@pytest.mark.parametrize("context", [None, "break", "rest"])
@pytest.mark.parametrize("driving_affine", [False, True])
def test_analytical_charging_covers_scalar_choices(context, driving_affine):
    rho, capacity, lower, upper = .01, 500.0, 100.0, 300.0
    affine = lambda intercept: Curve(-inf, intercept)
    resources = (affine(10), affine(1) if driving_affine else Curve(2), Curve(0),
                 ZERO if context == "rest" else affine(2), ZERO if context else affine(1))
    pieces = charge_interval(resources, lower, upper, capacity, rho,
                             {None: 0, "break": .75, "rest": 11}[context], context)
    for outgoing in (100., 175., 250., 300., 375., 450., 500.):
        candidates = [p for p in pieces if p.lower - EPS <= outgoing <= p.upper + EPS]
        for p in candidates:
            incoming = p.incoming(outgoing)
            assert lower - EPS <= incoming <= upper + EPS
            direct = scalar_charge([c.value(incoming, rho) for c in resources], incoming, outgoing, rho, context)
            assert [c.value(outgoing, rho) for c in p.resources] == pytest.approx(direct)
        for incoming in range(100, 301, 10):
            h = {None: 0, "break": .75, "rest": 11}[context]
            if outgoing + EPS < min(incoming + h / rho, capacity):
                continue
            direct = scalar_charge([c.value(incoming, rho) for c in resources], incoming, outgoing, rho, context)
            assert any(all(c.value(outgoing, rho) <= v + EPS for c, v in zip(p.resources, direct))
                       for p in candidates)


def test_full_battery_saturation_selects_interior_incoming_soc():
    rho = .01
    resources = (Curve(-inf, 10), Curve(2), ZERO, Curve(-inf, 3), ZERO)
    pieces = charge_interval(resources, 100, 490, 500, rho, .75, "break", full=True)
    assert len(pieces) == 1
    assert pieces[0].incoming(500) == pytest.approx(425)
    assert pieces[0].resources[0].value(500, rho) == pytest.approx(14.25)


def test_charging_rejects_unproved_slope_case_instead_of_sampling_it():
    resources = (Curve(-inf, 5), Curve(-inf, 1), ZERO, Curve(-inf, 2), Curve(1))
    with pytest.raises(UnsupportedChargingInterval, match="slope condition"):
        charge_interval(resources, 10, 100, 500, .01)


def test_recorded_customer_service_gap_has_incomparable_endpoints():
    data = json.loads((Path(__file__).parent / "fixtures/functional_charging_gap.json").read_text())
    resources = tuple(Curve(c["constant"] if c["constant"] is not None else -inf,
                            c["affine_intercept"] if c["affine_intercept"] is not None else -inf)
                      for c in data["incoming_resources"])
    lo, hi, rho = data["lower_soc_kwh"], data["upper_soc_kwh"], data["rho_hours_per_kwh"]
    a, b = [scalar_charge([c.value(x, rho) for c in resources], x, 300, rho, None) for x in (lo, hi)]
    assert a[0] == pytest.approx(b[0])
    assert a[1] < b[1]  # Smaller driving clock before daily rest.
    assert a[4] > b[4]  # But larger elapsed clock before a break.
    with pytest.raises(UnsupportedChargingInterval):
        charge_interval(resources, lo, hi, 500, rho)


def test_sampled_fallback_uses_valid_scalar_refs_without_combining_histories():
    rho = .01
    resources = (Curve(-inf, 5), Curve(-inf, 1), ZERO, Curve(-inf, 2), Curve(1))
    pieces = sample_charge_interval(resources, 10, 100, 500, rho)
    assert {p.incoming(500) for p in pieces if p.upper == 500} == {10, 55, 100}
    for p in pieces:
        for outgoing in {p.lower, (p.lower + p.upper) / 2, p.upper}:
            incoming = p.incoming(outgoing)
            expected = scalar_charge([c.value(incoming, rho) for c in resources], incoming, outgoing, rho, None)
            assert [c.value(outgoing, rho) for c in p.resources] == pytest.approx(expected)


@pytest.mark.parametrize("service,shift,arrival,duration", [
    (1.90, 0., 375., 36.55), (1.88, 0., 373., 36.53), (1.90, .10, 365., 36.55)])
def test_downstream_breakpoint_recovers_certified_schedule(service, shift, arrival, duration):
    from analysis.methodology.three_point_counterexample import example_route, CAPACITY, POWER, CONSUMPTION

    solver = Solver(example_route(service, shift), CAPACITY, POWER, CONSUMPTION, charging_fallback="breakpoints")
    best, completed, _ = solver.solve()
    assert completed and solver.fallback_count > 0
    timeline, _ = reconstruct(best, solver)
    validate_labeling_clocks(timeline)
    at_b = next(event for event in timeline if event.get("cs_node") == "B")
    assert at_b["arrival_soc_min_kWh"] == pytest.approx(arrival)
    assert timeline[-1]["end_time"] == pytest.approx(duration)


def test_full_charge_lookahead_uses_saturation_and_break_reset():
    resources = (Curve(15), Curve(2), ZERO, Curve(8), Curve(6))
    # After a synchronized break, elapsed_B starts at zero. The minimum
    # incoming level allows a full charge and a 3 h drive with 1 h service
    # exactly at elapsed_R=13. At 425 kWh the entire charge fits the break.
    args = (resources, 200., 475., 500., .01)
    assert direct_charge_breakpoints(*args, .75, "break", 3., 1., 500.) == pytest.approx([325., 475., 425.])
    assert direct_charge_breakpoints(*args, 0., None, 3., 1., 500.) == []
    assert direct_charge_breakpoints(*args, .75, "break", 3., 1., 501.) == []


def test_multistation_rule_finds_three_kwh_on_the_route():
    from analysis.methodology.direct_breakpoint_counterexample import route, CAPACITY, POWER, CONSUMPTION

    solver = Solver(route(2.35), CAPACITY, POWER, CONSUMPTION, charging_fallback="multistation")
    label, completed, _ = solver.solve()
    assert completed and label is not None
    events, _ = reconstruct(label, solver)
    validate_labeling_clocks(events)
    at_b = next(event for event in events if event.get("cs_node") == "B")
    assert at_b["arrival_soc_min_kWh"] == pytest.approx(3.)
    assert events[-1]["end_time"] == pytest.approx(36.95)


@pytest.mark.parametrize("policy,expected", [("partial", 115.), ("full", 145.)])
def test_multistation_breakpoints_account_for_later_purchases(policy, expected):
    # The target uses 360 kWh and the battery holds 250. Partial charging
    # needs 110 kWh later. Full charging requires a 140 kWh refill at A.
    route = Route((Node("S", True), Node("A", True), Node("B", True), Node("D")), (1.4, .7, 1.5))
    solver = Solver(route, 250., 100., 5 / 3, policy=policy, charging_fallback="multistation")
    label = Label(0, "original", 0., 0., 250., (ZERO, ZERO, ZERO, Curve(7.7), ZERO), sync_kind="break")
    levels = solver.charging_breakpoints(label, 0., 250., .75, "break")
    assert any(abs(x - expected) < 1e-8 for x in levels)
    # Even after visiting B, a last leg longer than the battery range is impossible.
    beyond_range = Route(route.nodes, (.5, .7, 2.55))
    truncated = Route(route.nodes[:-1], (.5, .7))

    def candidates(instance):
        scan = Solver(instance, 250., 100., 5 / 3, policy=policy, charging_fallback="multistation")
        return scan.charging_breakpoints(label, 0., 250., .75, "break")

    assert candidates(beyond_range) == candidates(truncated)


@pytest.mark.parametrize("instance,reference_hours", [
    ("short_cl3_cu5_Balanced", 44.32082049039556),
    ("short_cl3_cu10_Balanced", 44.202309940528814),
])
def test_sampled_partial_overnight_cases_are_feasible_and_not_worse_than_legacy(instance, reference_hours):
    from policies.labeling.functional.single_scenario_runner import run_labeling_one
    result = run_labeling_one(instance, str(BENCHMARK / instance / (instance + ".txt")),
                               1.49, 60, 500, 350, charging_fallback="sample", time_limit_seconds=10)
    assert result["feasible"] and result["schedule_valid"]
    assert result["total_route_time_hours"] <= reference_hours + 1e-7
    assert result["solution_class"] == "heuristic"
    assert result["charging_fallback_used"] and result["unsupported_charging_intervals"] > 0
    assert "methodology_diagnostic" in result["solver_details"]


def test_strict_plan_and_sampled_plan_have_distinct_identities():
    strict = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="stop")
    sampled = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="sample")
    assert "charging_fallback" not in strict["configuration"]
    assert strict["run_id"] != sampled["run_id"]
    assert validate_job(strict) == strict
    assert validate_job(sampled) == sampled
    revised = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="breakpoints")
    assert revised["run_id"] not in (strict["run_id"], sampled["run_id"])
    assert validate_job(revised) == revised
    multi = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="multistation")
    assert multi["run_id"] not in (strict["run_id"], sampled["run_id"], revised["run_id"])
    assert validate_job(multi) == multi


@pytest.mark.parametrize("termination", ["unsupported_methodology", "heuristic_no_solution"])
def test_unsupported_methodology_is_exported_as_error_not_infeasibility(tmp_path, monkeypatch, termination):
    from experiments.execution import execute_one
    result = dict(feasible=None, timed_out=False, termination_status=termination,
                  error="slope condition failed", activity_timeline=[], solver_details={"methodology_diagnostic": {"station": "s"}})
    monkeypatch.setattr("experiments.execution.subprocess.run", lambda *a, **k:
                        SimpleNamespace(returncode=0, stdout=json.dumps(result), stderr=""))
    row = execute_one(make_job("short_cl1_cu2", labeling_algorithm="functional"), tmp_path, "test", 5)
    assert row["status"] == "error"
    assert row["feasible"] is None
    assert row["timed_out"] is False
    assert row["error"] == "slope condition failed"
    assert row["solver_details"]["methodology_diagnostic"]["station"] == "s"


def test_residual_function_and_guard_clip_at_constraint_crossing():
    rho = .01
    resources = (Curve(-inf, 1), Curve(8, 5), Curve(4, 1), Curve(12, 9), Curve(5, 3))
    omega = residual(resources)
    for soc in (0, 100, 200, 300, 400, 500):
        assert omega.value(soc, rho) == pytest.approx(max(0, *(c.value(soc, rho) - limit
                                                            for c, limit in zip(resources[1:], LIMITS[1:]))))
    # Feasibility must be clipped at the crossing, not discard the whole family.
    f, g = Curve(0, 0), Curve(2, -2)
    assert restrict_leq(0, 600, [(f, g)], rho) == [(0, 200)]


def test_figure_one_has_no_station_to_dull_arc():
    route = Route((Node("o"), Node("s", True), Node("d")), (1., 1.))
    assert ("o", "dull_0", "start") in route.activity_arcs
    assert ("s", "fit_1", "charge_start") in route.activity_arcs
    assert not any(a == "s" and b.startswith("dull") for a, b, _ in route.activity_arcs)


def test_route_placement_matches_existing_inputs():
    from common.instance_io import load_city_arcs
    from policies.labeling.partial_recharge import network
    for instance in ("short_cl1_cu2", "short_cl3_cu12_Unbalanced"):
        path = BENCHMARK / instance / (instance + ".txt")
        route = load_route(path, 60)
        network.setGlobalParams(1.49, 60, 500, 350)
        old = network.Network(str(path), load_city_arcs(path))
        for i, (start, end) in enumerate(zip(route.nodes, route.nodes[1:])):
            assert route.driving[i] == pytest.approx(old.arcs[start.name, end.name].travelTime)
            assert end.service == old.nodes[end.name]["serviceTime"]
        assert len(route.driving) == len(old.arcs)


def test_start_reserves_energy_and_drive_does_not_consume_it_again():
    solver = Solver(Route((Node("o"), Node("d")), (1.,)), 100, 100, 1)
    original = Label(0, "original", 0, 100, 100, (ZERO,) * 5)
    solver.start(original)
    started = solver.queue[0][2]
    assert (started.lower, started.upper) == (40, 40)
    solver.drive(started)
    driven = next(item[2] for item in solver.queue if item[2].state == "dull")
    assert (driven.lower, driven.upper) == (40, 40)
    assert driven.remaining == 0


def test_modified_break_sets_reset_clocks_to_residual_driving():
    # Choose S=100: the common drive reaches the 4.5h limit at S=0,
    # but this choice already had one hour of work, requiring an earlier break.
    route = Route((Node("o"), Node("s", True), Node("d")), (0., 6.))
    solver = Solver(route, 600, 100, .01)
    root = Label(0, "original", 0, 600, 600, (ZERO,) * 5)
    # A synthetic incoming 100 kWh interval with one hour of charging work.
    # Test the algebra and physical guard directly, not an artificial trace.
    r = (Curve(-inf, 0), Curve(0), Curve(0), Curve(-inf, 0), Curve(-inf, 0))
    label = Label(1, "fit", 6, 0, 100, r, parent=root)
    solver.drive(label)
    driven = solver.queue[0][2]
    solver.regulate(driven, "break")
    broken = next(item[2] for item in solver.queue if item[2].action[0] == "break")
    assert broken.resources[2].value(100, solver.rho) == pytest.approx(0)
    # A 6h elapsed limit becomes binding before driving limits after charging.
    r = (Curve(-inf, 2), Curve(0), Curve(0), Curve(-inf, 2), Curve(-inf, 2))
    solver = Solver(route, 600, 100, .01)
    solver.drive(Label(1, "fit", 6, 0, 100, r))
    driven = solver.queue[0][2]
    solver.regulate(driven, "break")
    broken = next(item[2] for item in solver.queue if item[2].action[0] == "break")
    assert broken.resources[2].value(100, solver.rho) == pytest.approx(1.)
    assert broken.suffix.value(100, solver.rho) == pytest.approx(1.)


def test_positive_residual_reconstructs_a_physically_earlier_break():
    route = Route((Node("o"), Node("s", True), Node("d")), (2., 2.5))
    solver = Solver(route, 500, 100, 1.5)
    root = Label(0, "original", 0, 500, 500, (ZERO,) * 5)

    def child_of(parent, kind):
        return next(item[2] for item in solver.queue
                    if item[2].parent is parent and item[2].action[0] == kind)

    solver.start(root)
    started = child_of(root, "start")
    solver.drive(started)
    driven = child_of(started, "drive")
    solver.visit(driven)
    station = child_of(driven, "visit")
    piece = next(p for p in charge_interval(station.resources, 320, 320, 500, .01)
                 if p.incoming_scale == 0 and p.upper - p.lower > EPS)
    charged = solver.child(station, ("charge", piece), lower=piece.lower, upper=piece.upper,
                           resources=piece.resources, suffix=ZERO)
    solver.start(charged)
    started = child_of(charged, "start")
    solver.drive(started)
    driven = child_of(started, "drive")
    solver.regulate(driven, "break")
    broken = child_of(driven, "break")
    solver.visit(broken)
    destination = child_of(broken, "visit")
    # Select charging to 500 kWh at s. It needs a break 0.3h BEFORE the
    # common driving endpoint, although the minimum-SOC choice does not.
    destination = replace(destination, lower=275, upper=275)
    timeline, _ = reconstruct(destination, solver)
    validate_labeling_clocks(timeline)
    assert [e["type"] for e in timeline] == ["drive", "charge", "drive", "break", "drive"]
    assert [e["duration_minutes"] / 60 for e in timeline] == pytest.approx([2, 1.8, 2.2, .75, .3])
    assert timeline[-1]["end_time"] == pytest.approx(7.05)


@pytest.mark.parametrize("policy,expected", [("partial", 6.75), ("full", 6 + 268.2 / 350)])
def test_small_charge_break_schedule_and_full_policy(policy, expected):
    solver = Solver(Route((Node("o"), Node("s", True), Node("d")), (3., 3.)),
                    500, 350, 1.49, policy=policy)
    best, completed, _ = solver.solve(5)
    assert completed and best is not None
    timeline, _ = reconstruct(best, solver)
    validate_labeling_clocks(timeline)
    assert timeline[-1]["end_time"] == pytest.approx(expected)
    charge = next(e for e in timeline if e["type"] == "charge")
    assert charge["sync_window_type"] == "break"
    assert charge["departure_soc_min_kWh"] == pytest.approx(500 if policy == "full" else 494.3)


def test_modified_activity_cannot_rewind_across_service():
    solver = Solver(Route((Node("o"), Node("d")), (2.,)), 500, 350, 1.49)
    label = Label(0, "dull", 0, 100, 100, tuple(Curve(x) for x in (8, 4, 4, 8, 7)), suffix=Curve(.5))
    solver.regulate(label, "break")
    solver.regulate(label, "rest")
    assert not solver.queue  # omega=1h, but only .5h of uninterrupted driving.


@pytest.mark.parametrize("enabled", [False, True])
def test_overnight_disabled_has_no_fallback_break_overlap(enabled):
    route = Route((Node("s", True), Node("d")), (2.,))
    solver = Solver(route, 500, 350, 1.49, policy="full", rest_sync=enabled)
    label = Label(0, "original", 0, 100, 100, (Curve(11), ZERO, ZERO, ZERO, ZERO), sync_kind="rest")
    solver.charge(label)
    started = solver.queue[0][2]
    charged = started.parent
    assert charged.action[1].context == ("rest" if enabled else None)
    assert started.resources[0].value(started.lower, solver.rho) == pytest.approx(11 if enabled else 11 + 400 / 350)
    assert started.resources[4].value(started.lower, solver.rho) == pytest.approx(0 if enabled else 400 / 350)


def test_dominance_preserves_different_sync_and_rewind_options():
    base = Label(0, "dull", 0, 0, 100, (ZERO,) * 5, suffix=Curve(1))
    assert not dominates(replace(base, suffix=ZERO), base, .01)
    assert not dominates(replace(base, sync_kind="break"), base, .01)
    assert dominates(replace(base, upper=200), base, .01)


def test_algorithm_is_part_of_identity_and_old_jobs_still_validate():
    old = make_job("short_cl1_cu2", labeling_algorithm="legacy")
    new = make_job("short_cl1_cu2", labeling_algorithm="functional")
    assert "labeling_algorithm" not in old["configuration"]
    assert old["run_id"] != new["run_id"]
    assert validate_job(old) == old
    assert validate_job(new) == new
    assert make_job("short_cl1_cu2", method="heuristic_full", labeling_algorithm="functional") == make_job(
        "short_cl1_cu2", method="heuristic_full", labeling_algorithm="legacy")


def test_paper_analysis_rejects_mixed_algorithms_even_with_complete_coverage(tmp_path, monkeypatch):
    from experiments.analyse import prepare
    from experiments.results import write_pair
    jobs = [make_job("short_cl1_cu2", labeling_algorithm="legacy"),
            make_job("short_cl1_cu4", labeling_algorithm="functional")]
    monkeypatch.setattr("experiments.analyse.build_jobs", lambda: jobs)
    rows = [dict(j["configuration"], status="ok", feasible=True, schedule_valid=True, activity_timeline=[])
            for j in jobs]
    write_pair(tmp_path / "results", rows)
    with pytest.raises(ValueError, match="Use one labeling algorithm"):
        prepare(tmp_path)
    coverage = json.loads((tmp_path / "analysis/coverage.json").read_text())
    assert coverage["missing_configurations"] == []
    assert coverage["labeling_algorithms"] == ["functional", "legacy"]
    assert coverage["ready"] is False


def test_analysis_retains_functional_solver_identity():
    from experiments.analyse import as_analysis_record
    row = dict(make_job("short_cl1_cu2", labeling_algorithm="functional")["configuration"],
               batch_id="test", status="ok", activity_timeline=[])
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling_sample"
    row["charging_fallback"] = "stop"
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling"
    row["charging_fallback"] = "breakpoints"
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling_breakpoints"


def test_no_energy_feasibility_is_not_a_completed_solution():
    solver = Solver(Route((Node("o"), Node("d")), (2.,)), 100, 350, 1)
    best, completed, _ = solver.solve(5)
    assert best is None and completed


def test_time_limit_is_reported_separately_from_infeasibility():
    solver = Solver(Route((Node("o"), Node("d")), (2.,)), 500, 350, 1)
    best, completed, _ = solver.solve(0)
    assert best is None and not completed
