"""Deterministic adversarial checks of the proposed station-gap theorem.

All cases use partial charging and overnight synchronization. Cases change
charging power, range, service times and gap lengths; they are not paper runs.
Timeouts are recorded as unresolved, never as successful comparisons.
"""
import argparse
from fractions import Fraction as F
import json
import random

from experiments.results import validate_result, write_json
from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.network import Node, Route
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_reconstruct
from .functional_exactness_audit import AuditedSolver, DESTINATION, station_gaps, reconstruct_with_relocations


def generated_case(rng, index, boundary=False):
    while True:
        count = rng.randint(6, 13)
        choices = (0., .25, .5, 1.5, 2., 2.25) if boundary else (.25, .5, .75, 1., 1.25, 1.5, 1.75, 2.)
        legs = tuple(rng.choice(choices) for _ in range(count))
        nodes = [Node("O")]
        for i in range(1, count):
            station = i % 3 != 2
            nodes.append(Node(f"{'S' if station else 'C'}{i}", station,
                              0. if station else rng.choice((0., .25, .75, 1.5, 2.25, 3., 4.))))
        nodes.append(Node("D"))
        position, data = F(0), []
        for i, node in enumerate(nodes):
            if i:
                position += F(str(legs[i - 1]))
            data.append(dict(name=node.name, station=node.station, service=F(str(node.service)), position=position))
        gaps = station_gaps(data)
        if not all(g["sufficient"] for g in gaps):
            continue
        consumption = rng.choice((.8, 1.49, 2.))
        energy_per_hour = SPEED_KMH * consumption
        maximum_gap = max(float(F(g["driving"])) for g in gaps)
        capacity = round(energy_per_hour * (maximum_gap + rng.choice((.1, .5, 1., 2., 3.))), 4)
        if capacity >= energy_per_hour * sum(legs):
            continue
        power = rng.choice((30., 50., 100., 200., 350., 700.))
        return dict(case=index, route=Route(tuple(nodes), legs), capacity=capacity,
                    power=power, consumption=consumption, gaps=gaps)


def replay(timeline, duration, soc, case):
    row = dict(instance_id=f"structural_stress_{case['case']}", feasible=True,
               total_route_time_hours=duration, activity_timeline=timeline,
               final_battery_energy_min_kWh=soc, battery_capacity_kWh=case["capacity"],
               energy_consumption_rate_kWh_per_km=case["consumption"])
    validate_result(row, dict(method="partial", rest_charge_sync=True, battery_kwh=case["capacity"]))


def compare(case, limit, mode="relocate"):
    route = case["route"]
    record = {key: value for key, value in case.items() if key != "route"}
    record["nodes"] = [dict(name=n.name, station=n.station, service=n.service) for n in route.nodes]
    record["driving"] = list(route.driving)
    functional = AuditedSolver(route, case["capacity"], case["power"], case["consumption"],
                               conflict_handling=mode, gaps=case["gaps"], check_invariants=True)
    best, complete, seconds = functional.solve(limit)
    record.update(functional_complete=complete, functional_seconds=seconds,
                  discarded_conflicts=len(functional.conflicts), functional_duration=None,
                  invariant_checks=functional.invariant_checks)
    incumbent = None
    if best is not None:
        timeline, _ = reconstruct_with_relocations(best, functional)
        incumbent = best.resources[0].value(best.lower, functional.rho)
        replay(timeline, incumbent, best.lower, case)
        record["functional_duration"] = incumbent
    solver = exact.Solver(route, case["capacity"], case["power"], case["consumption"])
    label, vertex, completed, bound, seconds = solver.solve(limit, incumbent=incumbent)
    record.update(exact_complete=completed, exact_seconds=seconds, exact_bound=bound,
                  exact_duration=solver.upper, exact_expanded=solver.expanded)
    if label is not None:
        timeline, _, final = exact_reconstruct(label, vertex, solver)
        replay(timeline, float(final[exact.T]), float(final[exact.SOC]), case)
    record["numerically_certified_match"] = (completed and incumbent is not None
                                                and incumbent - bound <= exact.OPT_TOL + 1e-8)
    record["counterexample"] = (incumbent is not None and solver.upper < incumbent - 1e-6
                                 or complete and incumbent is None and label is not None)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--limit", type=float, default=10)
    parser.add_argument("--mode", choices=("structural", "relocate"), default="relocate")
    parser.add_argument("--boundary", action="store_true", help="Include zero legs and gaps at the 4.5-hour driving limit")
    args = parser.parse_args()
    rng, rows = random.Random(args.seed), []
    for i in range(args.count):
        case = generated_case(rng, i, args.boundary)
        try:
            record = compare(case, args.limit, args.mode)
        except Exception as exc:
            record = dict(case=i, error=f"{type(exc).__name__}: {exc}",
                          nodes=[dict(name=n.name, station=n.station, service=n.service) for n in case['route'].nodes],
                          driving=case['route'].driving, capacity=case['capacity'], power=case['power'],
                          consumption=case['consumption'])
        rows.append(record)
        write_json(DESTINATION / f"stress_{args.mode}_{'boundary_' if args.boundary else ''}{args.seed}.json", rows)
        print(i, record.get("functional_duration"), record.get("exact_duration"),
              "match", record.get("numerically_certified_match"), "conflicts", record.get("discarded_conflicts"),
              record.get("error", ""), flush=True)
        if record.get("counterexample"):
            print("COUNTEREXAMPLE; stopping for examination", flush=True)
            break


if __name__ == "__main__":
    main()
