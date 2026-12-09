"""Production integration of the manuscript's conditional exactness method."""
import pytest

from common.paths import BENCHMARK
from experiments.schema import make_job, validate_job
from policies.labeling.functional import solver as functional
from policies.labeling.functional.network import Node, Route, station_section_conditions
from policies.labeling.functional.resources import Curve, UnsupportedChargingInterval
from policies.labeling.functional.single_scenario_runner import run_labeling_one
from policies.labeling.functional.solver import Label, Solver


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
        Solver(excessive_service, 500, 350, 1.49, charging_fallback="structural")


def test_manuscript_mode_requires_daily_rest_charging():
    route = Route((Node("o"), Node("d")), (1.,))
    with pytest.raises(ValueError, match="daily-rest charging enabled"):
        Solver(route, 500, 350, 1.49, rest_sync=False, charging_fallback="structural")


def test_zero_charge_still_applies_the_station_ref():
    route = Route((Node("s", True), Node("d")), (1.,))
    solver = Solver(route, 500, 350, 1, charging_fallback="structural")
    label = Label(0, "original", 0, 100, 100,
                  tuple(Curve(v) for v in (5, 1, 1, 2, 2)), suffix=Curve(1), sync_kind="break")
    solver.charge(label)
    outgoing = solver.queue[0][2]
    assert outgoing.lower == pytest.approx(40)  # No charge, then reserve 60 kWh.
    assert outgoing.resources[0].value(outgoing.lower, solver.rho) == pytest.approx(5)
    assert outgoing.parent.action[0] == "charge"
    assert outgoing.suffix.value(outgoing.lower, solver.rho) == 0
    assert outgoing.sync_kind is None


def test_other_unsupported_intervals_are_not_silently_discarded(monkeypatch):
    solver = Solver(Route((Node("s", True), Node("d")), (1.,)),
                    500, 350, 1, charging_fallback="structural")
    def fail(*args, **kwargs):
        raise UnsupportedChargingInterval("Unexpected route-time shape")
    monkeypatch.setattr(functional, "charge_interval", fail)
    label = Label(0, "original", 0, 100, 100, (Curve(0),) * 5)
    with pytest.raises(UnsupportedChargingInterval, match="route-time shape"):
        solver.charge(label)
    assert solver.discarded_charging_intervals == 0


def test_conflicting_paper_instance_matches_reference_without_sampling(monkeypatch):
    def no_sampling(*args, **kwargs):
        pytest.fail("The manuscript algorithm must not sample arrival energies")
    monkeypatch.setattr(functional, "sample_charge_interval", no_sampling)
    name = "short_cl3_cu5_Balanced"
    result = run_labeling_one(name, BENCHMARK / name / (name + ".txt"),
                             1.49, 60, 500, 350, charging_fallback="structural")
    assert result["schedule_valid"] and result["optimality_proven"]
    assert result["solution_class"] == "conditional_exact"
    assert result["discarded_charging_intervals"] > 0
    assert not result["charging_fallback_used"]
    assert result["total_route_time_hours"] == pytest.approx(44.320820490395555, abs=1e-7)
    assert result["solver_details"]["station_section_conditions"]["satisfied"]


def test_time_limit_does_not_claim_optimality():
    name = "short_cl1_cu2"
    result = run_labeling_one(name, BENCHMARK / name / (name + ".txt"),
                             1.49, 60, 500, 350, time_limit_seconds=0,
                             charging_fallback="structural")
    assert result["timed_out"] and not result["optimality_proven"]


def test_saved_manuscript_job_has_a_distinct_reproducible_identity():
    old = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="sample")
    new = make_job("short_cl1_cu2", labeling_algorithm="functional", charging_fallback="structural")
    assert old["run_id"] != new["run_id"]
    assert validate_job(old) == old
    assert validate_job(new) == new
