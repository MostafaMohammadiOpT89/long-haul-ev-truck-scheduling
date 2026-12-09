"""Continuous station-break coverage using ordinary arcs and dominance."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from analysis.methodology.functional_exactness_audit import exact_route_data, station_gaps
from analysis.methodology.ordinary_extension_coverage import (
    ObservedSolver, check_coverage, last_rest,
)
from common.paths import BENCHMARK
from experiments.results import validate_labeling_clocks
from policies.labeling.functional.network import Route, load_route
from policies.labeling.functional.resources import BREAK, ZERO
from policies.labeling.functional.schedule import reconstruct


@pytest.fixture(scope="module")
def conflicting_interval():
    name = "short_cl3_cu5_Balanced"
    path = BENCHMARK / name / (name + ".txt")
    nodes, _ = exact_route_data(path, 60)
    solver = ObservedSolver(load_route(path, 60), 500, 350, 1.49,
                            charging_fallback="stop", gaps=station_gaps(nodes))
    best, complete, _ = solver.solve(15)
    assert complete and best is not None and solver.incoming_conflicts
    assert not solver.exchanges and solver.fallback_count == 0
    return solver, solver.incoming_conflicts[0]


def test_ordinary_extensions_cover_the_whole_interval_with_dominance(conflicting_interval):
    solver, (source, lower, upper) = conflicting_interval
    assert upper > lower
    result = check_coverage(solver, source, lower, upper)
    assert result["continuous_coverage"]
    assert result["dominated"] > 0
    assert result["replayed_prefixes"] >= 2


def add_optional_breaks(source, count):
    """Insert real break activities after the last rest, before the old break.

    At the final station the original last break has reset both break-related
    resources, so only route time and daily elapsed time change.
    """
    chain, current = [], source
    while current.parent is not None:
        chain.append(current)
        current = current.parent
    chain.reverse()
    target = last_rest(source)
    parent, after_rest = current, False
    for label in chain:
        resources = list(label.resources)
        if after_rest:
            for r in (0, 3):
                resources[r] = resources[r].add(count * BREAK)
        parent = replace(label, parent=parent, resources=tuple(resources), dead=False)
        if label is target:
            after_rest = True
            for _ in range(count):
                t, dr, _, er, _ = parent.resources
                parent = replace(parent, parent=parent, action=("break", ZERO),
                                 resources=(t.add(BREAK), dr, ZERO, er.add(BREAK), ZERO),
                                 suffix=ZERO, sync_kind="break")
    return parent


@pytest.mark.parametrize("additional_breaks", [1, 3])
def test_one_station_break_covers_multiple_earlier_breaks(conflicting_interval, additional_breaks):
    solver, (source, lower, upper) = conflicting_interval
    source = add_optional_breaks(source, additional_breaks)
    replay_solver = SimpleNamespace(
        route=Route(solver.route.nodes[:source.node + 1], solver.route.driving[:source.node]),
        capacity=solver.capacity, consumption=solver.consumption, rho=solver.rho,
    )
    for energy in (lower, upper):
        timeline, _ = reconstruct(replace(source, lower=energy), replay_solver)
        validate_labeling_clocks(timeline)
        last = max(i for i, event in enumerate(timeline) if event["type"] == "rest")
        assert sum(event["type"] == "break" for event in timeline[last:]) == additional_breaks + 1
    result = check_coverage(solver, source, lower, upper)
    assert result["continuous_coverage"]
