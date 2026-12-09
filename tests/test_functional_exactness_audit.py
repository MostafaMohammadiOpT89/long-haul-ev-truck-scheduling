"""Proof-oriented tests: exact certificates and constructive exchange replay."""
from dataclasses import replace
from fractions import Fraction as F
from unittest.mock import patch

import pytest

from common.paths import BENCHMARK
from experiments.results import validate_labeling_clocks
from analysis.methodology.functional_exactness_audit import (
    AuditedSolver, exact_route_data, station_gaps, stop_bound, reconstruct_with_relocations,
)
from analysis.methodology.rational_schedule_certificate import fixed_pattern_problem
from policies.labeling.functional.network import load_route
from policies.labeling.functional.resources import ZERO


def test_rational_schedule_matches_lower_bound_without_numerical_tolerance():
    nodes = [dict(name="O", position=F(0), service=F(0), station=False),
             dict(name="S", position=F(3), service=F(0), station=True),
             dict(name="D", position=F(6), service=F(0), station=False)]
    pattern = [dict(type="drive"), dict(type="break"),
               dict(type="charge", cs_node="S", sync_window_type="break"), dict(type="drive")]
    lower = stop_bound([0] * 5, 500, 6, 0, 500, 350, F('1.49'))
    assert lower.hours == F('6.75')
    problem = fixed_pattern_problem(nodes, pattern, 500, 350, F('1.49'), lower.hours)
    point = problem.propose()
    assert not problem.errors(point)
    # This perturbation is much smaller than ordinary LP tolerances, but the
    # exact verifier rejects it. A rounded floating answer is not a certificate.
    point[0] += F(1, 10**12)
    assert problem.errors(point)


def test_integer_count_bound_allows_more_interruptions_and_rest_substitution():
    # Check the monotonicity argument against explicit feasible stop counts;
    # the minimizing continuation is not assumed to use only minimum counts.
    for capacity, power in ((500, 350), (500, 30), (100, 1000)):
        bound = stop_bound([5, 7, 3, 8, 4], 50, 12, 2, capacity, power, 1.49)
        q, a, b = bound.charging_hours, min(F(11), F(capacity, power)), min(F('.75'), F(capacity, power))
        candidates = [F(5 + 12 + 2) + 11 * r + F('.75') * n + max(F(0), q - a * r - b * n)
                      for r in range(bound.rests, bound.rests + 8)
                      for n in range(bound.interruptions + 8) if r + n >= bound.interruptions]
        assert min(candidates) == bound.hours


def test_exact_ceil_does_not_hide_an_extra_required_daily_rest():
    common = ([0] * 5, 500, F(9), 0, 500, 350, 1.49)
    assert stop_bound(*common).rests == 0
    args = list(common)
    args[2] += F(1, 10**20)
    assert stop_bound(*args).rests == 1


def make_solver():
    name = "short_cl3_cu5_Balanced"
    path = BENCHMARK / name / (name + ".txt")
    nodes, _ = exact_route_data(path, 60)
    return AuditedSolver(load_route(path, 60), 500, 350, 1.49, charging_fallback="stop",
                         conflict_handling="relocate", gaps=station_gaps(nodes), check_invariants=True)


def solve_seed(solver, seed):
    solver.admit(seed)
    admit = solver.admit
    # Production solve normally inserts the initial battery. Here only the
    # chosen prefix is allowed, forcing reconstruction to use the exchange.
    with patch.object(solver, "admit", lambda label: admit(label) if label.parent is not None else None):
        best, complete, _ = solver.solve(15)
    assert complete and best is not None
    timeline, _ = reconstruct_with_relocations(best, solver)
    validate_labeling_clocks(timeline)
    return best, timeline


@pytest.fixture(scope="module")
def conflicting_prefix():
    solver = make_solver()
    best, complete, _ = solver.solve(15)
    assert complete and best is not None and solver.exchanges
    assert solver.fallback_count == 0
    assert solver.invariant_checks > 0
    return solver.exchanges[0]


def test_exchange_is_used_and_reconstructs_a_real_station_break(conflicting_prefix):
    source, moved = conflicting_prefix
    assert moved.resources[0] == source.resources[0]
    assert moved.resources[3] == source.resources[3]
    _, timeline = solve_seed(make_solver(), moved)
    charge = next(e for e in timeline if e.get("cs_node") == "CS_5_6_0")
    assert charge["sync_window_type"] == "break"


def add_extra_break_after_last_rest(source):
    chain, label = [], source
    while label.parent is not None:
        chain.append(label)
        label = label.parent
    chain.reverse()
    last_rest = max(i for i, node in enumerate(chain) if node.action[0] == "rest")
    parent = label
    for i, node in enumerate(chain):
        curves = list(node.resources)
        if i > last_rest:
            for r in (0, 3):
                curves[r] = curves[r].add(.75)
        parent = replace(node, parent=parent, resources=tuple(curves))
        if i == last_rest:
            t, dr, _, er, _ = parent.resources
            parent = replace(parent, parent=parent, action=("break", ZERO),
                             resources=(t.add(.75), dr, ZERO, er.add(.75), ZERO), suffix=ZERO, sync_kind="break")
    return parent


def test_exchange_moves_only_last_break_and_does_not_reduce_prefix_time(conflicting_prefix):
    source, _ = conflicting_prefix
    source = add_extra_break_after_last_rest(source)
    solver = make_solver()
    _, timeline = solve_seed(solver, source)
    assert solver.conflicts[0]["breaks_since_last_rest"] == 2
    original, moved = solver.exchanges[0]
    assert moved.resources[0] == original.resources[0]
    assert moved.resources[3] == original.resources[3]
    target = next(i for i, e in enumerate(timeline) if e.get("cs_node") == "CS_5_6_0")
    last_rest = max(i for i, e in enumerate(timeline[:target]) if e["type"] == "rest")
    assert sum(e["type"] == "break" for e in timeline[last_rest:target]) == 2


def test_station_condition_checks_both_driving_and_service():
    data = [dict(name="S", position=F(0), service=F(0), station=True),
            dict(name="C", position=F(1), service=F('4.1'), station=False),
            dict(name="T", position=F(2), service=F(0), station=True)]
    assert not station_gaps(data)[0]["sufficient"]
    data[1]["service"] = F('1.5')
    data[2]["position"] = F('4.5')
    assert station_gaps(data)[0]["sufficient"]
    data[1]["service"] += F(1, 10**20)
    assert not station_gaps(data)[0]["sufficient"]
    data[1]["service"] = F(0)
    data[2]["position"] = F('4.6')
    assert not station_gaps(data)[0]["sufficient"]


def test_structural_extension_refuses_known_out_of_class_counterexample():
    from analysis.methodology.three_point_counterexample import example_route, CAPACITY, POWER, CONSUMPTION
    route = example_route(1.90)
    position, nodes = F(0), []
    for i, node in enumerate(route.nodes):
        if i:
            position += F(str(route.driving[i - 1]))
        nodes.append(dict(name=node.name, station=node.station, service=F(str(node.service)), position=position))
    with pytest.raises(ValueError, match="station-gap"):
        AuditedSolver(route, CAPACITY, POWER, CONSUMPTION, conflict_handling="relocate", gaps=station_gaps(nodes))
