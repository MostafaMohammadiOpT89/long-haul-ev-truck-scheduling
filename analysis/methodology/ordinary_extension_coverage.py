"""Audit ordinary station-break coverage without moving a recorded break.

This research check runs the existing non-charging extensions with their normal
dominance test, starting from the last-rest ancestor of a conflicting arrival.
It checks continuous interval coverage, rather than only the final objective.
"""
from __future__ import annotations

from dataclasses import replace
import heapq
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common.paths import BENCHMARK
from experiments.results import validate_labeling_clocks, write_json
from policies.labeling.functional import solver as functional
from policies.labeling.functional.network import Route, load_route
from policies.labeling.functional.resources import (
    EPS, ZERO, knots, restrict_leq, UnsupportedChargingInterval,
)
from policies.labeling.functional.schedule import reconstruct
from .functional_exactness_audit import (
    AuditedSolver, SOURCE, exact_route_data, station_gaps,
)


DESTINATION = Path("output/executions/ordinary_extension_coverage_20261209")


class ObservedSolver(AuditedSolver):
    """Keep the actual incoming labels; structural mode changes no histories."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, conflict_handling="structural", **kwargs)
        self.incoming_conflicts = []

    def charge(self, label):
        original = functional.charge_interval

        def observe(resources, lower, upper, *args, **kwargs):
            try:
                return original(resources, lower, upper, *args, **kwargs)
            except UnsupportedChargingInterval:
                self.incoming_conflicts.append((label, lower, upper))
                raise

        with patch.object(functional, "charge_interval", observe):
            return super().charge(label)


def last_rest(source):
    current = source
    while current.parent is not None:
        if current.action[0] == "rest":
            return current
        if current.action[0] == "charge":
            raise AssertionError("No daily rest since the preceding station")
        current = current.parent
    raise AssertionError("No daily rest in this prefix")


def station_arrivals(solver, source, seed=None, max_expansions=100000):
    """Explore ordinary arcs to this station, keeping production dominance.

    The prefix is seeded before its subsequent breaks. No break action is
    deleted, relocated or refunded by this search.
    """
    probe = functional.Solver(solver.route, solver.capacity, 1 / solver.rho,
                              solver.consumption, charging_fallback="stop")
    seed = last_rest(source) if seed is None else seed
    probe.admit(replace(seed, dead=False))
    while probe.queue:
        _, _, label = heapq.heappop(probe.queue)
        if label.dead:
            continue
        probe.expanded += 1
        if probe.expanded > max_expansions:
            raise AssertionError("Station-prefix search did not finish")
        if label.node == source.node:
            continue
        if label.state == "original":
            if probe.route.nodes[label.node].station:
                raise AssertionError("A charging station lies inside this section")
            probe.start(label)
            probe.start(label, "dull")
        else:
            probe.visit(label)
            if label.state == "fit":
                probe.drive(label)
            else:
                probe.regulate(label, "break")
                probe.regulate(label, "rest")
    arrivals = [
        label for bucket in probe.buckets.values() for label in bucket
        if label.node == source.node and label.state == "original"
    ]
    return probe, arrivals


def covering_intervals(source, arrivals, lower, upper, rho):
    """Joint coverage at identical energy; all functions are checked together."""
    covered = []
    for label in arrivals:
        if label.sync_kind != "break":
            continue
        lo, hi = max(lower, label.lower), min(upper, label.upper)
        if lo > hi + EPS:
            continue
        inequalities = list(zip(label.resources, source.resources))
        inequalities += [(label.resources[i], ZERO) for i in (2, 4)]
        inequalities.append((label.suffix, ZERO))
        for left, right in restrict_leq(lo, hi, inequalities, rho):
            covered.append((left, right, label))
    cursor = lower
    for left, right, _ in sorted(covered, key=lambda item: (item[0], item[1])):
        if left > cursor + 1e-7:
            raise AssertionError(f"Uncovered arrival interval [{cursor}, {left}]")
        cursor = max(cursor, right)
    if cursor < upper - 1e-7 or not covered:
        raise AssertionError(f"Uncovered arrival interval [{cursor}, {upper}]")
    return covered


def check_coverage(solver, source, lower, upper, seed=None):
    probe, arrivals = station_arrivals(solver, source, seed=seed)
    covered = covering_intervals(source, arrivals, lower, upper, solver.rho)
    prefix = Route(solver.route.nodes[:source.node + 1], solver.route.driving[:source.node])
    replay_solver = SimpleNamespace(
        route=prefix, capacity=solver.capacity, consumption=solver.consumption,
        rho=solver.rho,
    )
    replayed = 0
    for left, right, label in covered:
        for energy in knots((*label.resources, label.suffix), left, right, solver.rho):
            timeline, _ = reconstruct(replace(label, lower=energy), replay_solver)
            validate_labeling_clocks(timeline)
            assert timeline[-1]["type"] == "break"
            replayed += 1
    return dict(lower=lower, upper=upper, continuous_coverage=True,
                station=solver.route.nodes[source.node].name,
                coverage_intervals=len(covered), replayed_prefixes=replayed,
                generated=probe.generated, dominated=probe.dominated, expanded=probe.expanded)


def main():
    # Only routes with conflicts in the fresh structural audit need this check.
    audit = json.loads((DESTINATION / "audit_structural.json").read_text(encoding="utf-8"))
    names = {row["instance_id"] for row in audit if row["conflicts"]}
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = [row for row in source
            if row["labeling_algorithm"] == "functional" and row["instance_id"] in names]
    records = []
    for row in rows:
        name = row["instance_id"]
        path = BENCHMARK / name / (name + ".txt")
        nodes, _ = exact_route_data(path, row["station_spacing_km"])
        solver = ObservedSolver(load_route(path, row["station_spacing_km"]),
                                row["battery_kwh"], row["charging_power_kw"],
                                row["consumption_kwh_per_km"], charging_fallback="stop",
                                gaps=station_gaps(nodes))
        best, complete, _ = solver.solve(120)
        assert complete and best is not None and not solver.exchanges
        assert not solver.fallback_count
        checks = [check_coverage(solver, label, lo, hi)
                  for label, lo, hi in solver.incoming_conflicts]
        records.append(dict(instance_id=name, intervals=checks))
        write_json(DESTINATION / "continuous_coverage.json", records)
        print(name, "covered", len(checks), flush=True)


if __name__ == "__main__":
    main()
