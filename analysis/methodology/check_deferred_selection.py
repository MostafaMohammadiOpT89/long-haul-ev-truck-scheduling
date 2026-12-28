"""Reproducible comparisons on out-of-scope routes, without supplied incumbents.

python -m analysis.methodology.check_deferred_selection --random 100
"""
import argparse
import csv
import json
from dataclasses import replace
from math import inf, isclose, isfinite
from pathlib import Path
import random

from common.paths import BENCHMARK, ROOT
from experiments.schema import paper_instances
from experiments.results import validate_result
from main_parameter_settings import SPEED_KMH
from policies.labeling.exact import solver as reference
from policies.labeling.exact.schedule import reconstruct as reference_schedule
from policies.labeling.functional.network import Node, Route, load_route, station_section_conditions
from policies.labeling.functional.schedule import reconstruct, validate_route_events
from . import direct_breakpoint_counterexample as direct
from .charging_cases import CASES
from .deferred_selection import DeferredSelection
from .reactive_split import variation
from .three_point_counterexample import example_route


def repeated_route(minutes):
    """Two copies of the example joined by an additional charging station."""
    first, second = variation(0.), variation(minutes)
    nodes = (first.nodes[:-1] + (Node("M", station=True),) +
             tuple(replace(n, name=n.name+"2") for n in second.nodes[1:]))
    return Route(nodes, first.driving + second.driving)


def cases(seed, count):
    for c in CASES:
        yield c.slug, c.args, c.overnight, c.expected[-1]
    for minutes in (0., .01, .3, .875, 1., 1.37, 1.5, 2., 2.993, 3.):
        yield f"shift-{minutes:g}", (variation(minutes), 1555, 100, 5/3), True, 36.55 - minutes/60
    yield "service-slack", (direct.route(2.349), 420, 1000, 5/3), True, 36.949
    yield "earlier-service", (example_route(1.88), 1555, 100, 5/3), True, 36.53
    yield "moved-station", (example_route(1.90, .1), 1555, 100, 5/3), True, 36.55
    for minutes in (0., 1.37):
        yield f"repeat-{minutes:g}", (repeated_route(minutes), 1555, 100, 5/3), True, None
    rng = random.Random(seed)
    for k in range(count):
        overnight = (k // 2) % 2 == 0
        if k % 2 == 0:
            # Preserve the long section but move customers, change charging
            # parameters, and perturb some of the tight windows.
            c = rng.choice(CASES[:3])
            route = c.route
            nodes = tuple(replace(n, service=n.service + rng.uniform(-.15, .15))
                          if n.service else n for n in route.nodes)
            legs = tuple(t * rng.uniform(.97, 1.03) for t in route.driving)
            args = (Route(nodes, legs), c.capacity * rng.uniform(.97, 1.03),
                    c.power * rng.uniform(.95, 1.05), 5/3)
            yield f"perturb-{k}", args, overnight, None
        else:
            # Draw fresh routes, including infeasible ranges and short gaps.
            n = rng.randint(5, 9)
            sites = set(rng.sample(range(1, n), rng.randint(2, min(n-1, 4))))
            nodes = [Node("O")]
            for i in range(1, n):
                nodes.append(Node(str(i), i in sites, 0. if i in sites else
                                  rng.choice((.25, .75, 1.25, 2., 3.25, 4.))))
            nodes.append(Node("D"))
            legs = tuple(rng.choice((.15, .4, .75, 1., 2., 3., 4.25, 5.25)) for _ in range(n))
            rate = rng.choice((.8, 1.49, 5/3))
            endpoints = [0, *sorted(sites), n]
            gap = max(sum(legs[i:j]) for i, j in zip(endpoints, endpoints[1:]))
            capacity = (gap + rng.choice((-.05, 0., .25, 1., 3.))) * rate * SPEED_KMH
            args = (Route(tuple(nodes), legs), capacity, rng.choice((50, 100, 350, 1000)), rate)
            yield f"new-{k}", args, overnight, None


def check_plan(name, args, overnight, events, final_soc):
    route, capacity, _, consumption = args
    validate_route_events(events, route)
    value = events[-1]["end_time"]
    validate_result(dict(instance_id=name, feasible=True, total_route_time_hours=value,
                         activity_timeline=events, final_battery_energy_min_kWh=final_soc,
                         battery_capacity_kWh=capacity, energy_consumption_rate_kWh_per_km=consumption),
                    dict(method="partial", rest_charge_sync=overnight, battery_kwh=capacity))
    return value


def benchmark():
    """Compare with the saved base results, separately from the independent checks."""
    seen = set()
    with (ROOT / "output/runs/fixed_from_origin/details.jsonl").open(encoding="utf-8-sig") as stream:
        for record in map(json.loads, stream):
            job = record["configuration"]
            if (record["policy_label"] not in ("partial", "partial_rest_sync_off") or
                    job["job_experiment"] not in ("base_case", "base_partial_rest_sync_off")):
                continue
            name, overnight = job["instance_id"], job["job_rest_charge_sync"]
            assert (name, overnight) not in seen
            seen.add((name, overnight))
            route = load_route(BENCHMARK / name / (name + ".txt"), job["job_distance_per_cs"])
            args = (route, job["job_battery_cap"], job["job_charging_power"], job["job_consumption"])
            yield name, args, overnight, record["result"]["total_route_time_hours"]
    assert seen == {(name, mode) for name in paper_instances() for mode in (True, False)}


def compare(name, args, overnight, expected, limit, *, saved=False, postpone=True):
    solver = DeferredSelection(*args, rest_sync=overnight, postpone=postpone)
    best, done, sec = solver.solve(limit)
    value = inf
    if best is not None:
        events, _ = reconstruct(best, solver)
        value = check_plan(name, args, overnight, events, best.lower)
    witness = solver.witness
    site, lo, hi = "", "", ""
    if witness:
        branch, point = witness
        site = solver.route.nodes[branch.root.arrival.node].name
        lo, hi = branch.optimal_arrivals(point, solver.rho)
    if saved:
        other, complete, lower, elapsed = expected, True, None, None
    else:
        ref = reference.Solver(*args, rest_sync=overnight)
        label, vertex, complete, lower, elapsed = ref.solve(limit)
        other = inf
        if label is not None:
            events, _, final = reference_schedule(label, vertex, ref)
            other = check_plan(name, args, overnight, events, final[reference.SOC])

    def same(a, b):
        return isclose(a, b, abs_tol=reference.OPT_TOL, rel_tol=0.)

    status = "timeout"
    if done and complete:
        status = "match" if (same(other, value) and (saved or same(other, lower))
                             and (expected is None or same(value, expected))) else "mismatch"
    return dict(case=name, overnight=overnight,
                gap_ok=station_section_conditions(args[0])["satisfied"],
                conflicts=len(solver.conflicts)+solver.covered, covered=solver.covered, split=solver.split,
                ordinary_h=solver.regular_hours, hours=value, reference_h=other, lower_h=lower,
                site=site, min_kwh=lo, max_kwh=hi, lp_count=solver.lp_count, max_variables=solver.max_variables,
                deferred_sec=sec, reference_sec=elapsed, status=status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1106)
    parser.add_argument("--random", type=int, default=100)
    parser.add_argument("--limit", type=float, default=30.)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--no-postpone", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("output/executions/deferred_selection"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    name = "benchmark" if args.benchmark else f"checks_{args.seed}_{args.random}"
    if args.no_postpone:
        name += "_unpruned"
    with (args.output / f"{name}.csv").open("w", newline="") as stream:
        for case in (benchmark() if args.benchmark else cases(args.seed, args.random)):
            row = compare(*case, args.limit, saved=args.benchmark, postpone=not args.no_postpone)
            if not rows:
                writer = csv.DictWriter(stream, row.keys())
                writer.writeheader()
            writer.writerow(row)
            stream.flush()
            rows.append(row)
            if row["status"] != "match" or len(rows) % 25 == 0:
                print(len(rows), row, flush=True)
    print(len(rows), "cases,", sum(r["status"] == "match" for r in rows), "matches,",
          sum(bool(r["conflicts"]) for r in rows), "with conflicts,",
          sum(bool(r["site"]) for r in rows), "improved,",
          sum(not isfinite(r["hours"]) and r["status"] == "match" for r in rows), "infeasible.")
    if any(r["status"] != "match" for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
