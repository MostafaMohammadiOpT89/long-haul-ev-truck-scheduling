"""Route preparation on small, synthetic routes."""
import json
from fractions import Fraction
from itertools import accumulate
from unittest.mock import patch

import pytest

from common.route import STATION_PLACEMENT, build_stops, load_stops
from experiments import schema, worker
from experiments.results import normalize_result
from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.network import route_from_stops, station_section_conditions


def legs(*lengths):
    return [{"from": str(i), "to": str(i+1), "distance": d, "service_time": 0}
            for i, d in enumerate(lengths)]


def positions(stops):
    distances = accumulate(stop["dist_from_prev"] for stop in stops)
    return [(s["kind"], km) for s, km in zip(stops, distances)]


def test_spacing_continues_through_customers_and_long_legs():
    stops = build_stops(legs(40, 10, 135), 60)
    assert positions(stops) == [("depot", 0), ("customer", 40), ("customer", 50),
                                ("cs", 60), ("cs", 120), ("cs", 180), ("destination", 185)]


def test_station_before_service_and_none_at_terminal_distance():
    route = legs(60, 0, 10, 50, 0)
    route[0]["service_time"] = 2
    route[2]["service_time"] = 3.6
    stops = build_stops(route, 30)
    assert positions(stops) == [("depot", 0), ("cs", 30), ("cs", 60),
                                ("customer", 60), ("customer", 60), ("customer", 70),
                                ("cs", 90), ("customer", 120), ("destination", 120)]
    conditions = station_section_conditions(route_from_stops(stops))
    assert conditions["max_driving_and_service_hours"] == pytest.approx(30 / SPEED_KMH + 5.6)
    assert not conditions["satisfied"]


def test_decimal_boundaries():
    stops = build_stops(legs(.1, .2, .3), .3, number=Fraction)
    assert positions(stops) == [("depot", 0), ("customer", Fraction("0.1")),
                                ("cs", Fraction("0.3")), ("customer", Fraction("0.3")),
                                ("destination", Fraction("0.6"))]


@pytest.mark.parametrize("invalid", [0, -1, float("inf"), float("nan")])
def test_invalid_spacing(invalid):
    with pytest.raises(ValueError):
        build_stops(legs(100), invalid)


@pytest.fixture
def tiny_route(tmp_path, monkeypatch):
    folder = tmp_path / "tiny"
    folder.mkdir()
    path = folder / "tiny.txt"
    path.write_text("VehicleId,Location,LocationId\n1,O,1\n\nNodeId,Location,LocationId\n"
                    "2,Cust1,2,0,0,0,0,0,0.2\n3,Cust2,3,0,0,0,0,0,0.1\n4,D,4,0,0,0,0,0,0\n")
    for kind, divisor in [("Distance", 1), ("Time", SPEED_KMH)]:
        (folder / f"tiny_{kind}Matrix.csv").write_text(
            f",O,Cust1,Cust2,D\nO,0,{40/divisor},0,0\nCust1,0,0,{10/divisor},0\n"
            f"Cust2,0,0,0,{100/divisor}\nD,0,0,0,0\n")
    monkeypatch.setattr(schema, "ROOT", tmp_path)
    monkeypatch.setattr(schema, "BENCHMARK", tmp_path)
    monkeypatch.setattr(worker, "BENCHMARK", tmp_path)
    monkeypatch.setattr(schema, "paper_instances", lambda: ["tiny"])
    return path


def test_overview_and_exact_checks_use_the_same_locations(tiny_route, monkeypatch):
    from analysis import instance_visualization as overview
    from analysis.methodology.functional_exactness_audit import exact_route_data, station_gaps

    monkeypatch.setattr(overview, "ROOT", tiny_route.parent.parent)
    monkeypatch.setattr(overview, "CS_INTERVAL_KM", 60)
    # Only cluster identifiers come from diagnostics. Route order comes from the instance.
    tiny_route.with_name("tiny_Diagnostics.csv").write_text("Node,ClusterIdx\nCust2,1\nCust1,0\n")
    sequence, km = overview.load_route("tiny")
    nodes, _ = exact_route_data(tiny_route, 60)
    assert km == [0, 40, 50, 60, 120, 150]
    assert [node.cluster_idx for node in sequence[1:3]] == [0, 1]
    assert [node["position"] * SPEED_KMH for node in nodes] == pytest.approx(km)
    assert [node["name"] for node in nodes if node["station"]] == ["CS_1", "CS_2"]
    gap, = station_gaps(nodes)
    assert gap["start"] == "CS_1" and gap["end"] == "CS_2"
    assert Fraction(gap["driving"]) == Fraction(60, 1) / Fraction(SPEED_KMH)


def test_audit_selects_only_current_base_partial(tiny_route):
    from analysis.methodology.functional_exactness_audit import base_results

    source = tiny_route.parent / "runs.json"
    base = schema.make_job("tiny")["configuration"]
    rows = [base, dict(base, station_spacing_km=100), dict(base, method="diesel"),
            dict(base, rest_charge_sync=False)]
    source.write_text(json.dumps(rows))
    assert base_results(source) == [base]
    del base["station_placement"]
    source.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="fresh base runs"):
        base_results(source)


@pytest.mark.parametrize("method,algorithm", [
    ("partial", "functional"), ("partial", "exact"), ("full", "functional"),
    ("heuristic_overlap", "functional"), ("diesel", "functional"),
])
def test_one_prepared_route_per_job(tiny_route, method, algorithm):
    scenario = schema.Scenario(station_spacing_km=60, consumption_kwh_per_km=1, battery_kwh=100)
    job = schema.make_job("tiny", scenario, method, labeling_algorithm=algorithm)
    assert job["configuration"]["station_placement"] == STATION_PLACEMENT
    stops = load_stops(tiny_route, 60)
    assert positions(stops)[3:] == [("cs", 60), ("cs", 120), ("destination", 150)]
    with patch.object(worker, "load_stops", return_value=stops) as prepare:
        result = worker.solve(job)
    prepare.assert_called_once_with(str(tiny_route), 60)
    assert result["feasible"] and result["schedule_valid"]
    if method != "diesel":
        assert normalize_result(result)["number_of_cs_stops"] > 0
    distance = 0
    for event in result["activity_timeline"]:
        if event["type"] == "drive":
            distance += event["distance_km"]
        if event["type"] == "charge":
            name = event.get("cs_node", event.get("location"))
            assert distance == pytest.approx({"CS_1": 60, "CS_2": 120}[name])
    assert distance == pytest.approx(150)


def test_old_plan_cannot_be_reused(tiny_route):
    job = schema.make_job("tiny")
    del job["configuration"]["station_placement"]
    with pytest.raises(ValueError, match="Station placement"):
        schema.validate_job(job)


def test_mixed_layout_batch_is_rejected_before_plotting(tiny_route, monkeypatch):
    from experiments.analyse import prepare
    from experiments.results import write_pair

    jobs = [schema.make_job("tiny", method=m) for m in ("partial", "full")]
    monkeypatch.setattr("experiments.analyse.build_jobs", lambda: jobs)
    rows = [dict(j["configuration"], status="ok", feasible=True, schedule_valid=True) for j in jobs]
    del rows[0]["station_placement"]
    write_pair(tiny_route.parent / "results", rows)
    with pytest.raises(ValueError, match="Use one station placement"):
        prepare(tiny_route.parent)
