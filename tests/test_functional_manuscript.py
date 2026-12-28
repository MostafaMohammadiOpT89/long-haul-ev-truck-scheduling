"""Conditional exactness, synchronization and reporting for functional labeling."""
import pytest

from common.paths import BENCHMARK
from analysis.methodology.arrival_examples import recorded_stops
from experiments.schema import make_job, validate_job
from policies.labeling.functional import resource_extensions as refs
from policies.labeling.functional.network import Node, Route, station_section_conditions
from policies.labeling.functional.resources import ResourceFunction
from policies.labeling.functional.resource_extensions import UnsupportedChargingInterval
from policies.labeling.functional.single_scenario_runner import run_labeling_one
from policies.labeling.functional.labeling_algorithm import Label, LabelingAlgorithm


def test_station_section_bounds_include_customer_service_and_boundary_values():
    nodes = (Node("s", True), Node("c", service=1.5), Node("t", True))
    boundary = Route(nodes, (2., 2.5))
    assert station_section_conditions(boundary)["satisfied"]
    assert not station_section_conditions(Route(nodes, (2., 2.5000001)))["satisfied"]
    excessive_service = Route((nodes[0], Node("c", service=1.500001), nodes[2]), (2., 2.5))
    conditions = station_section_conditions(excessive_service)
    assert not conditions["satisfied"]
    assert conditions["max_driving_hours"] == 4.5
    with pytest.raises(ValueError, match="station-section condition"):
        LabelingAlgorithm(excessive_service, 500, 350, 1.49)


def test_disabled_rest_charging_skips_station_section_check():
    route = Route((Node("o"), Node("d")), (1.,))
    assert LabelingAlgorithm(route, 500, 350, 1.49, rest_sync=False).station_conditions is None


def test_zero_charge_still_applies_the_station_ref():
    route = Route((Node("s", True), Node("d")), (1.,))
    solver = LabelingAlgorithm(route, 500, 350, 1)
    label = Label(0, "original", 0, 100, 100,
                  tuple(ResourceFunction(v) for v in (5, 1, 1, 2, 2)), suffix=ResourceFunction(1), sync_kind="break")
    solver.expand(label)
    outgoing = solver.queue[0][2]
    assert outgoing.lower == pytest.approx(40)  # No charge, then reserve 60 kWh.
    assert outgoing.resources[0].value(outgoing.lower, solver.rho) == pytest.approx(5)
    assert outgoing.parent.action[0] == "charge"
    assert outgoing.suffix.value(outgoing.lower, solver.rho) == 0
    assert outgoing.sync_kind is None


def test_other_unsupported_intervals_are_not_silently_discarded(monkeypatch):
    solver = LabelingAlgorithm(Route((Node("s", True), Node("d")), (1.,)),
                    500, 350, 1)
    def fail(*args, **kwargs):
        raise UnsupportedChargingInterval("Unexpected route-time shape")
    monkeypatch.setattr(refs, "charge_interval", fail)
    label = Label(0, "original", 0, 100, 100, (ResourceFunction(0),) * 5)
    with pytest.raises(UnsupportedChargingInterval, match="route-time shape"):
        solver.expand(label)
    assert solver.discarded_charging_intervals == 0


def test_recorded_conflict_matches_reference_without_sampling():
    assert not hasattr(refs, "sample_charge_interval")
    name = "short_cl3_cu5_Balanced"
    result = run_labeling_one(name, BENCHMARK / name / (name + ".txt"),
                             1.49, 60, 500, 350, stops=recorded_stops(name))
    assert result["schedule_valid"] and result["optimality_proven"]
    assert result["solution_class"] == "conditional_exact"
    assert result["discarded_charging_intervals"] > 0
    assert not result["charging_fallback_used"]
    assert result["total_route_time_hours"] == pytest.approx(44.320820490395555, abs=1e-7)
    assert result["solver_details"]["station_section_conditions"]["satisfied"]


def test_time_limit_does_not_claim_optimality():
    name = "short_cl1_cu2"
    result = run_labeling_one(name, BENCHMARK / name / (name + ".txt"),
                             1.49, 60, 500, 350, time_limit_seconds=0)
    assert result["timed_out"] and not result["optimality_proven"]


def test_default_job_uses_functional_labeling():
    job = make_job("short_cl1_cu2")
    assert job == make_job("short_cl1_cu2", labeling_algorithm="functional")
    assert validate_job(job) == job


def test_comparison_with_unsupported_interval_runs_continuous_search(monkeypatch):
    # Reproduce a known conflict independently of the current station layout.
    monkeypatch.setattr("experiments.worker.load_stops",
                        lambda *_: recorded_stops("short_cl3_cu5_Balanced"))
    from experiments.schema import Scenario
    from experiments.worker import solve
    job = make_job("short_cl3_cu5_Balanced", Scenario(rest_charge_sync=False))
    result = solve(job, time_limit=60)
    assert result["solver_used"] == "exact" and result["charging_fallback_used"]
    assert result["optimality_proven"] and result["schedule_valid"]
    assert result["total_route_time_hours"] == pytest.approx(46.37569126708516)
    assert result["solver_details"]["methodology_diagnostic"]["station"]
