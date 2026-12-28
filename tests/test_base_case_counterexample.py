"""The charging conflict with the base vehicle and a long station section."""
import pytest

from analysis.methodology.base_case_counterexample import (
    parameters, route, three_point_hours, uniform_counterexamples, uniform_route,
)
from analysis.methodology.bound_selection import BoundSelection, IntervalLabel
from analysis.methodology.check_bound_selection import compare
from analysis.methodology.check_deferred_selection import check_plan
from policies.labeling.functional.labeling_algorithm import LabelingAlgorithm
from policies.labeling.functional.network import station_section_conditions
from policies.labeling.functional.schedule import reconstruct


# The four unavoidable breaks cannot cover charging between G and E.
MINUTES = 1077 + 215 + 4 * 45 + 660 + (672 * 1.49 - 500) * 60 / 350


def test_base_vehicle_and_section_check():
    args = parameters(route())
    assert args[1:] == (500, 350, 1.49)
    violation, = station_section_conditions(args[0])["violations"]
    assert (violation["start"], violation["end"]) == ("A", "B")
    assert violation["driving_hours"] * 60 == pytest.approx(267)
    assert violation["driving_and_service_hours"] * 60 == pytest.approx(377)
    with pytest.raises(ValueError, match="between A and B"):
        LabelingAlgorithm(*args)
    assert station_section_conditions(uniform_route(60))["satisfied"]


def test_shorter_schedule_has_a_matching_independent_lower_bound():
    args = parameters(route())
    result = compare("base vehicle", args, True, None, 30)
    assert result["status"] == "match"
    assert 60 * result["lower_h"] == pytest.approx(MINUTES)
    assert 60 * result["ordinary_h"] == pytest.approx(2780.570857, abs=1e-6)
    assert three_point_hours(args) == pytest.approx(result["ordinary_h"])


@pytest.mark.parametrize("spacing,trip", uniform_counterexamples())
def test_evenly_spaced_counterexamples(spacing, trip):
    args = parameters(trip)
    section, = station_section_conditions(trip)["violations"]
    assert section["driving_hours"] * 60 == pytest.approx(spacing)
    result = compare("uniform", args, True, None, 30)
    assert result["status"] == "match" and result["site"] == "CS_3"
    assert 2219 < result["hours"] * 60 < 2220
    assert result["ordinary_h"] > result["hours"] + 8
    assert three_point_hours(args) == pytest.approx(result["ordinary_h"])


@pytest.mark.parametrize("p,x", [(105, 110), (105, 112), (107, 110), (106, 111)])
def test_charging_tradeoff_survives_longer_service(p, x):
    args = parameters(route(p, x))
    algorithm = BoundSelection(*args)
    best, done, _ = algorithm.solve(30)
    assert done and best
    events, _ = reconstruct(best, algorithm)
    hours = check_plan("long section", args, True, events, best.lower)
    assert hours * 60 == pytest.approx(MINUTES + p + x - 215)
    assert sum(e["type"] == "rest" for e in events) == 1
    assert hours < algorithm.regular_hours
    final, arrival = algorithm.witness
    assert args[0].nodes[final.root.arrival.node].name == "B"
    assert 205 * 1.49 - (150 - x) * 350 / 60 - 1e-7 <= arrival
    assert arrival <= 500 - 467 * 1.49 + (153 - p) * 350 / 60 + 1e-7
    if (p, x) == (105, 110):
        assert (final.root.lower, final.root.upper) == pytest.approx((66.67, 102.17))


def test_full_optimal_interval_can_be_traced_back():
    from dataclasses import replace

    args = parameters(route())
    algorithm = BoundSelection(*args)
    algorithm.solve(30)
    root = algorithm.witness[0].root
    for x in (205 * 1.49 - 40 * 350 / 60, 78., 84.17):
        branch = IntervalLabel.begin(replace(root, lower=x, upper=x), algorithm.rho)
        branch = branch.charge(algorithm).drive(algorithm).interrupt(algorithm, "break").visit(algorithm)
        branch = branch.charge(algorithm, "break", free=True).drive(algorithm).visit(algorithm)
        best, recovered = branch.traceback(algorithm.rho)
        assert recovered == pytest.approx(x)
        events, _ = reconstruct(best, algorithm)
        assert check_plan("interval", args, True, events, best.lower) * 60 == pytest.approx(MINUTES)
