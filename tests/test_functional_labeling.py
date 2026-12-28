"""Independent scalar checks of the revised methodology, graph and integration."""
from dataclasses import replace
from math import ceil, inf
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.paths import BENCHMARK
from analysis.methodology.arrival_examples import recorded_stops
from common.instance_io import travel_time_hours
from main_parameter_settings import SPEED_KMH, TIME_LIMITS
from experiments.schema import make_job, validate_job
from experiments.results import validate_labeling_clocks, validate_result
from policies.labeling.functional.network import Node, Route, load_route
from policies.labeling.functional.resources import (
    TIME, DRIVE_R, DRIVE_B, ELAPSED_R, ELAPSED_B,
    ResourceFunction, ZERO, LIMITS, EPS, residual_driving, restrict_leq,
)
from policies.labeling.functional.resource_extensions import UnsupportedChargingInterval, charge_interval
from policies.labeling.functional import Label, LabelingAlgorithm
from policies.labeling.functional.labeling_algorithm import dominates
from policies.labeling.functional.schedule import reconstruct


def follow(algorithm, label, activity):
    """Exercise a single outgoing arc through the same dispatch as the search."""
    arcs = algorithm.network[label.node, label.state]
    arc, = [a for a in arcs if a.activity == activity]
    algorithm.extend_along(label, arc)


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
    affine = lambda intercept: ResourceFunction(-inf, intercept)
    resources = (affine(10), affine(1) if driving_affine else ResourceFunction(2), ResourceFunction(0),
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
    resources = (ResourceFunction(-inf, 10), ResourceFunction(2), ZERO, ResourceFunction(-inf, 3), ZERO)
    pieces = charge_interval(resources, 100, 490, 500, rho, .75, "break", full=True)
    assert len(pieces) == 1
    assert pieces[0].incoming(500) == pytest.approx(425)
    assert pieces[0].resources[0].value(500, rho) == pytest.approx(14.25)


def test_charging_rejects_unproved_slope_case_instead_of_sampling_it():
    resources = (ResourceFunction(-inf, 5), ResourceFunction(-inf, 1), ZERO, ResourceFunction(-inf, 2), ResourceFunction(1))
    with pytest.raises(UnsupportedChargingInterval, match="slope condition"):
        charge_interval(resources, 10, 100, 500, .01)


def test_recorded_customer_service_gap_has_incomparable_endpoints():
    data = json.loads((Path(__file__).parent / "fixtures/functional_charging_gap.json").read_text())
    resources = tuple(ResourceFunction(c["constant"] if c["constant"] is not None else -inf,
                            c["affine_intercept"] if c["affine_intercept"] is not None else -inf)
                      for c in data["incoming_resources"])
    lo, hi, rho = data["lower_soc_kwh"], data["upper_soc_kwh"], data["rho_hours_per_kwh"]
    a, b = [scalar_charge([c.value(x, rho) for c in resources], x, 300, rho, None) for x in (lo, hi)]
    assert a[0] == pytest.approx(b[0])
    assert a[1] < b[1]  # Smaller driving clock before daily rest.
    assert a[4] > b[4]  # But larger elapsed clock before a break.
    with pytest.raises(UnsupportedChargingInterval):
        charge_interval(resources, lo, hi, 500, rho)


# Historical rules are exercised only for the out-of-scope examples.
def test_sampled_fallback_uses_valid_scalar_refs_without_combining_histories():
    from analysis.methodology.archived_selection import sample_charge_interval
    rho = .01
    resources = (ResourceFunction(-inf, 5), ResourceFunction(-inf, 1), ZERO, ResourceFunction(-inf, 2), ResourceFunction(1))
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
    from analysis.methodology.archived_selection import Solver as HistoricalSolver
    from analysis.methodology.three_point_counterexample import example_route, CAPACITY, POWER, CONSUMPTION

    solver = HistoricalSolver(example_route(service, shift), CAPACITY, POWER, CONSUMPTION, charging_fallback="breakpoints")
    best, completed, _ = solver.solve()
    assert completed and solver.fallback_count > 0
    timeline, _ = reconstruct(best, solver)
    validate_labeling_clocks(timeline)
    at_b = next(event for event in timeline if event.get("cs_node") == "B")
    assert at_b["arrival_soc_min_kWh"] == pytest.approx(arrival)
    assert timeline[-1]["end_time"] == pytest.approx(duration)


def test_full_charge_lookahead_uses_saturation_and_break_reset():
    from analysis.methodology.archived_selection import direct_charge_breakpoints
    resources = (ResourceFunction(15), ResourceFunction(2), ZERO, ResourceFunction(8), ResourceFunction(6))
    # After a synchronized break, elapsed_B starts at zero. The minimum
    # incoming level allows a full charge and a 3 h drive with 1 h service
    # exactly at elapsed_R=13. At 425 kWh the entire charge fits the break.
    args = (resources, 200., 475., 500., .01)
    assert direct_charge_breakpoints(*args, .75, "break", 3., 1., 500.) == pytest.approx([325., 475., 425.])
    assert direct_charge_breakpoints(*args, 0., None, 3., 1., 500.) == []
    assert direct_charge_breakpoints(*args, .75, "break", 3., 1., 501.) == []


def test_multistation_rule_finds_three_kwh_on_the_route():
    from analysis.methodology.archived_selection import Solver as HistoricalSolver
    from analysis.methodology.direct_breakpoint_counterexample import route, CAPACITY, POWER, CONSUMPTION

    solver = HistoricalSolver(route(2.35), CAPACITY, POWER, CONSUMPTION, charging_fallback="multistation")
    label, completed, _ = solver.solve()
    assert completed and label is not None
    events, _ = reconstruct(label, solver)
    validate_labeling_clocks(events)
    at_b = next(event for event in events if event.get("cs_node") == "B")
    assert at_b["arrival_soc_min_kWh"] == pytest.approx(3.)
    assert events[-1]["end_time"] == pytest.approx(36.95)


@pytest.mark.parametrize("policy,expected", [("partial", 115.), ("full", 145.)])
def test_multistation_breakpoints_account_for_later_purchases(policy, expected):
    from analysis.methodology.archived_selection import Solver as HistoricalSolver
    # The target uses 360 kWh and the battery holds 250. Partial charging
    # needs 110 kWh later. Full charging requires a 140 kWh refill at A.
    route = Route((Node("S", True), Node("A", True), Node("B", True), Node("D")), (1.4, .7, 1.5))
    solver = HistoricalSolver(route, 250., 100., 5 / 3, policy=policy, charging_fallback="multistation")
    label = Label(0, "original", 0., 0., 250., (ZERO, ZERO, ZERO, ResourceFunction(7.7), ZERO), sync_kind="break")
    levels = solver.charging_breakpoints(label, 0., 250., .75, "break")
    assert any(abs(x - expected) < 1e-8 for x in levels)
    # Even after visiting B, a last leg longer than the battery range is impossible.
    beyond_range = Route(route.nodes, (.5, .7, 2.55))
    truncated = Route(route.nodes[:-1], (.5, .7))

    def candidates(instance):
        scan = HistoricalSolver(instance, 250., 100., 5 / 3, policy=policy, charging_fallback="multistation")
        return scan.charging_breakpoints(label, 0., 250., .75, "break")

    assert candidates(beyond_range) == candidates(truncated)


@pytest.mark.parametrize("instance,reference_hours", [
    ("short_cl3_cu5_Balanced", 44.32082049039556),
    ("short_cl3_cu10_Balanced", 44.202309940528814),
])
def test_recorded_partial_cases_match_reference(instance, reference_hours):
    from policies.labeling.functional.single_scenario_runner import run_labeling_one
    result = run_labeling_one(instance, BENCHMARK / instance / (instance + ".txt"),
                              1.49, 60, 500, 350, time_limit_seconds=10, stops=recorded_stops(instance))
    assert result["feasible"] and result["schedule_valid"]
    assert result["total_route_time_hours"] <= reference_hours + 1e-7
    assert result["solution_class"] == "conditional_exact"
    assert not result["charging_fallback_used"] and result["discarded_charging_intervals"] > 0


@pytest.mark.parametrize("mode", ["sample", "breakpoints", "multistation", "stop", None])
def test_retired_plans_cannot_silently_change_solvers(mode):
    job = make_job("short_cl1_cu2")
    if mode is None:
        job["configuration"].pop("labeling_algorithm")
        job["configuration"].pop("charging_fallback")
    else:
        job["configuration"]["charging_fallback"] = mode
    with pytest.raises(ValueError, match="Regenerate"):
        validate_job(job)


def test_unsupported_methodology_is_exported_as_error_not_infeasibility(tmp_path, monkeypatch):
    from experiments.execution import execute_one
    result = dict(feasible=None, timed_out=False, termination_status="unsupported_methodology",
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
    resources = (ResourceFunction(-inf, 1), ResourceFunction(8, 5), ResourceFunction(4, 1), ResourceFunction(12, 9), ResourceFunction(5, 3))
    omega = residual_driving(resources)
    for soc in (0, 100, 200, 300, 400, 500):
        assert omega.value(soc, rho) == pytest.approx(max(0, *(c.value(soc, rho) - limit
                                                            for c, limit in zip(resources[1:], LIMITS[1:]))))
    # Feasibility must be clipped at the crossing, not discard the whole family.
    f, g = ResourceFunction(0, 0), ResourceFunction(2, -2)
    assert restrict_leq(0, 600, [(f, g)], rho) == [(0, 200)]


def test_every_start_goes_to_fit():
    route = Route((Node("o"), Node("c", service=1.), Node("s", True), Node("d")), (1., 1., 1.))
    assert [arc for arc in route.activity_arcs if arc[2].endswith("start")] == [
        ("o", "fit_0", "start"), ("c", "fit_1", "start"), ("s", "fit_2", "charge_start")]


def test_outgoing_arcs_of_a_station_leg():
    route = Route((Node("o"), Node("s", station=True), Node("d")), (1., 1.))
    network = LabelingAlgorithm(route, 500, 350, 1.49).network
    assert network[1, "original"] == (("charge_start", (1, "fit")),)
    assert set(network[1, "fit"]) == {("drive", (1, "dull")), ("visit", (2, "original"))}
    assert set(network[1, "dull"]) == {
        ("break", (1, "fit")), ("rest", (1, "fit")), ("visit", (2, "original")),
    }
    assert network[2, "original"] == ()


@pytest.mark.parametrize("kind", ["break", "rest"])
def test_customer_zero_drive_preserves_state_and_permits_immediate_interruption(kind):
    route = Route((Node("o"), Node("c", service=.5), Node("d")), (1., 1.))
    solver = LabelingAlgorithm(route, 500, 350, 1)
    customer = Label(1, "original", 0, 440, 440, tuple(ResourceFunction(v) for v in (1.5, 1, 1, 1.5, 1.5)))
    follow(solver, customer, "start")
    (fit,) = [item[2] for item in solver.queue]
    assert fit.state == "fit" and fit.lower == 380
    follow(solver, fit, "drive")
    children = [item[2] for item in solver.queue if item[2].parent is fit]
    assert sorted(child.action for child in children) == [("drive", 0.), ("drive", 1.)]
    zero = next(child for child in children if child.time_to_next == 1.)
    assert zero.state == "dull"
    assert zero.resources == fit.resources and zero.suffix == fit.suffix
    assert (zero.lower, zero.upper) == (fit.lower, fit.upper)
    follow(solver, zero, kind)
    reset, = [item[2] for item in solver.queue if item[2].parent is zero]
    assert reset.state == "fit" and reset.time_to_next == 1.
    assert reset.resources[0].value(reset.lower, solver.rho) == (2.25 if kind == "break" else 12.5)
    follow(solver, reset, "drive")
    assert not any(child.parent is reset and child.action == ("drive", 0.) for _, _, child in solver.queue)


@pytest.mark.parametrize("duration,clock", [(0., 1.), (1., 4.5)])
def test_zero_maximum_drive_emits_one_dull_label(duration, clock):
    solver = LabelingAlgorithm(Route((Node("c"), Node("d")), (duration,)), 500, 350, 1)
    follow(solver, Label(0, "original", 0, 500, 500, (ResourceFunction(clock),) * 5), "start")
    follow(solver, solver.queue[0][2], "drive")
    assert solver.generated == 2
    assert [child.action for _, _, child in solver.queue if child.state == "dull"] == [("drive", 0.)]


@pytest.mark.parametrize("instance,customers,driving,service", [
    ("short_cl1_cu2", 2, 17.59617865638589, .8038),
    ("short_cl3_cu12_Unbalanced", 12, 16.136308891819386, 1.5217),
])
def test_route_placement_matches_existing_inputs(instance, customers, driving, service):
    route = load_route(BENCHMARK / instance / (instance + ".txt"), 60)
    distances = [sum(route.driving[:i]) * SPEED_KMH for i, n in enumerate(route.nodes) if n.station]
    assert distances == pytest.approx([i * 60 for i in range(1, ceil(driving * SPEED_KMH / 60))])
    assert len(route.driving) == customers + 1 + len(distances)
    assert sum(route.driving) == pytest.approx(driving)
    assert sum(n.service for n in route.nodes) == pytest.approx(service)
    assert max(route.driving) <= 1 + EPS
    assert all(n.service == 0 for n in route.nodes if n.station)


def test_clock_indices_follow_the_shared_time_limits():
    assert LIMITS is TIME_LIMITS
    assert LIMITS[TIME] == TIME_LIMITS.route_time
    assert LIMITS[DRIVE_R] == TIME_LIMITS.driving_since_rest
    assert LIMITS[DRIVE_B] == TIME_LIMITS.driving_since_break
    assert LIMITS[ELAPSED_R] == TIME_LIMITS.elapsed_since_rest
    assert LIMITS[ELAPSED_B] == TIME_LIMITS.elapsed_since_break


def test_speed_must_match_route_matrices():
    origin = SimpleNamespace(name="o", times={"d": 2}, distances={"d": 2 * SPEED_KMH})
    assert travel_time_hours(origin, "d") == 2
    origin.times["d"] = 1
    with pytest.raises(ValueError, match="SPEED_KMH"):
        travel_time_hours(origin, "d")


def test_start_reserves_energy_and_drive_does_not_consume_it_again():
    solver = LabelingAlgorithm(Route((Node("o"), Node("d")), (1.,)), 100, 100, 1)
    original = Label(0, "original", 0, 100, 100, (ZERO,) * 5)
    follow(solver, original, "start")
    started = solver.queue[0][2]
    assert started.time_to_next == 1
    assert (started.lower, started.upper) == (40, 40)
    follow(solver, started, "drive")
    driven = next(item[2] for item in solver.queue if item[2].state == "dull")
    assert (driven.lower, driven.upper) == (40, 40)
    assert driven.time_to_next == 0


def test_modified_break_sets_reset_clocks_to_residual_driving():
    # Choose S=100: the common drive reaches the 4.5h limit at S=0,
    # but this choice already had one hour of work, requiring an earlier break.
    route = Route((Node("o"), Node("s", True), Node("d")), (0., 6.))
    solver = LabelingAlgorithm(route, 600, 100, .01)
    root = Label(0, "original", 0, 600, 600, (ZERO,) * 5)
    # A synthetic incoming 100 kWh interval with one hour of charging work.
    # Test the algebra and physical guard directly, not an artificial trace.
    r = (ResourceFunction(-inf, 0), ResourceFunction(0), ResourceFunction(0), ResourceFunction(-inf, 0), ResourceFunction(-inf, 0))
    label = Label(1, "fit", 6, 0, 100, r, parent=root)
    follow(solver, label, "drive")
    driven = solver.queue[0][2]
    follow(solver, driven, "break")
    broken = next(item[2] for item in solver.queue if item[2].action[0] == "break")
    assert driven.time_to_next == broken.time_to_next == 1.5
    assert broken.resources[DRIVE_B].value(100, solver.rho) == pytest.approx(0)
    # A 6h elapsed limit becomes binding before driving limits after charging.
    r = (ResourceFunction(-inf, 2), ResourceFunction(0), ResourceFunction(0), ResourceFunction(-inf, 2), ResourceFunction(-inf, 2))
    solver = LabelingAlgorithm(route, 600, 100, .01)
    follow(solver, Label(1, "fit", 6, 0, 100, r), "drive")
    driven = solver.queue[0][2]
    follow(solver, driven, "break")
    broken = next(item[2] for item in solver.queue if item[2].action[0] == "break")
    assert driven.time_to_next == broken.time_to_next == 2
    assert broken.resources[DRIVE_B].value(100, solver.rho) == pytest.approx(1.)
    assert broken.suffix.value(100, solver.rho) == pytest.approx(1.)


def test_positive_residual_reconstructs_a_physically_earlier_break():
    route = Route((Node("o"), Node("s", True), Node("d")), (2., 2.5))
    solver = LabelingAlgorithm(route, 500, 100, 1.5)
    root = Label(0, "original", 0, 500, 500, (ZERO,) * 5)

    def child_of(parent, kind):
        return next(item[2] for item in solver.queue
                    if item[2].parent is parent and item[2].action[0] == kind)

    follow(solver, root, "start")
    started = child_of(root, "start")
    follow(solver, started, "drive")
    driven = child_of(started, "drive")
    follow(solver, driven, "visit")
    station = child_of(driven, "visit")
    follow(solver, station, "charge_start")
    started = next(item[2] for item in solver.queue if item[2].parent is not None and item[2].parent.parent is station
                   and item[2].upper > item[2].lower + EPS)
    follow(solver, started, "drive")
    driven = child_of(started, "drive")
    follow(solver, driven, "break")
    broken = child_of(driven, "break")
    follow(solver, broken, "visit")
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
    route = Route((Node("o"), Node("s", True), Node("d")), (3., 3.))
    algorithm = LabelingAlgorithm(route, 500, 350, 1.49, policy=policy)
    best, completed, _ = algorithm.solve(5)
    assert completed and best is not None
    # The last leg reserves 268.2 kWh. Partial charging keeps the whole
    # interval up to the destination, including energies between its endpoints.
    assert best.lower == pytest.approx(231.8 if policy == "full" else 226.1)
    assert best.upper == pytest.approx(231.8)
    if policy == "partial":
        arrival = 497.0 - 268.2
        assert best.resources[0].value(arrival, algorithm.rho) == pytest.approx(6.75 + 2.7 / 350)
    timeline, _ = reconstruct(best, algorithm)
    validate_labeling_clocks(timeline)
    assert timeline[-1]["end_time"] == pytest.approx(expected)
    charge = next(e for e in timeline if e["type"] == "charge")
    assert charge["sync_window_type"] == "break"
    assert charge["departure_soc_min_kWh"] == pytest.approx(500 if policy == "full" else 494.3)


def test_modified_activity_cannot_rewind_across_service():
    solver = LabelingAlgorithm(Route((Node("o"), Node("d")), (2.,)), 500, 350, 1.49)
    label = Label(0, "dull", 0, 100, 100, tuple(ResourceFunction(x) for x in (8, 4, 4, 8, 7)), suffix=ResourceFunction(.5))
    follow(solver, label, "break")
    follow(solver, label, "rest")
    assert not solver.queue  # omega=1h, but only .5h of uninterrupted driving.


@pytest.mark.parametrize("enabled", [False, True])
def test_overnight_disabled_has_no_fallback_break_overlap(enabled):
    route = Route((Node("s", True), Node("d")), (2.,))
    solver = LabelingAlgorithm(route, 500, 350, 1.49, policy="full", rest_sync=enabled)
    label = Label(0, "original", 0, 100, 100, (ResourceFunction(11), ZERO, ZERO, ZERO, ZERO), sync_kind="rest")
    solver.expand(label)
    started = solver.queue[0][2]
    charged = started.parent
    assert charged.action[1].context == ("rest" if enabled else None)
    assert started.resources[0].value(started.lower, solver.rho) == pytest.approx(11 if enabled else 11 + 400 / 350)
    assert started.resources[4].value(started.lower, solver.rho) == pytest.approx(0 if enabled else 400 / 350)


def test_dominance_preserves_different_sync_and_rewind_options():
    base = Label(0, "dull", 0, 0, 100, (ZERO,) * 5, suffix=ResourceFunction(1))
    assert not dominates(replace(base, suffix=ZERO), base, .01)
    assert not dominates(replace(base, sync_kind="break"), base, .01)
    assert dominates(replace(base, upper=200), base, .01)


def test_default_jobs_are_functional_and_heuristics_are_independent():
    job = make_job("short_cl1_cu2")
    assert job["configuration"]["labeling_algorithm"] == "functional"
    assert job["configuration"]["charging_fallback"] == "structural"
    assert validate_job(job) == job
    assert make_job("short_cl1_cu2", method="heuristic_overlap") == make_job(
        "short_cl1_cu2", method="heuristic_overlap", labeling_algorithm="exact")


def test_paper_analysis_rejects_mixed_algorithms_even_with_complete_coverage(tmp_path, monkeypatch):
    from experiments.analyse import prepare
    from experiments.results import write_pair
    jobs = [make_job("short_cl1_cu2", labeling_algorithm="exact"),
            make_job("short_cl1_cu4", labeling_algorithm="functional")]
    monkeypatch.setattr("experiments.analyse.build_jobs", lambda: jobs)
    rows = [dict(j["configuration"], status="ok", feasible=True, schedule_valid=True, activity_timeline=[])
            for j in jobs]
    write_pair(tmp_path / "results", rows)
    with pytest.raises(ValueError, match="Use one labeling algorithm"):
        prepare(tmp_path)
    coverage = json.loads((tmp_path / "analysis/coverage.json").read_text())
    assert coverage["missing_configurations"] == []
    assert coverage["labeling_algorithms"] == ["exact", "functional"]
    assert coverage["ready"] is False


def test_analysis_retains_functional_solver_identity():
    from experiments.analyse import as_analysis_record
    row = dict(make_job("short_cl1_cu2", labeling_algorithm="functional")["configuration"],
               batch_id="test", status="ok", activity_timeline=[])
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling_structural"
    row["solver_used"] = "exact"
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "polyhedral_exact_labeling"
    row.pop("solver_used")
    row["charging_fallback"] = "stop"
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling"
    row["charging_fallback"] = "breakpoints"
    assert as_analysis_record(row, 0)["configuration"]["job_algorithm"] == "functional_labeling_breakpoints"


def test_no_energy_feasibility_is_not_a_completed_solution():
    solver = LabelingAlgorithm(Route((Node("o"), Node("d")), (2.,)), 100, 350, 1)
    best, completed, _ = solver.solve(5)
    assert best is None and completed


def test_time_limit_is_reported_separately_from_infeasibility():
    solver = LabelingAlgorithm(Route((Node("o"), Node("d")), (2.,)), 500, 350, 1)
    best, completed, _ = solver.solve(0)
    assert best is None and not completed
