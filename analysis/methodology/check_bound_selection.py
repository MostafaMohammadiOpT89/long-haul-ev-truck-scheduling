"""Reproduce comparisons for the local bound extension.

Only the independent reference used for verification needs a solver.
python -m analysis.methodology.check_bound_selection --random 300
"""
import argparse
import csv
from math import inf, isclose, isfinite
from pathlib import Path

from policies.labeling.exact import solver as reference
from policies.labeling.exact.schedule import reconstruct as reference_schedule
from policies.labeling.functional.network import station_section_conditions
from policies.labeling.functional.schedule import reconstruct
from .bound_selection import BoundSelection
from .check_deferred_selection import benchmark, cases, check_plan


def compare(name, args, overnight, expected, limit, *, saved=False, postpone=True):
    solver = BoundSelection(*args, rest_sync=overnight, postpone=postpone)
    best, done, sec = solver.solve(limit)
    hours = inf
    if best is not None:
        events, _ = reconstruct(best, solver)
        hours = check_plan(name, args, overnight, events, best.lower)
    site, x = "", ""
    if solver.witness:
        label, x = solver.witness
        site = args[0].nodes[label.root.arrival.node].name
    if saved:
        other, complete, lower = expected, True, None
    else:
        ref = reference.Solver(*args, rest_sync=overnight)
        label, vertex, complete, lower, _ = ref.solve(limit)
        other = inf
        if label is not None:
            events, _, final = reference_schedule(label, vertex, ref)
            other = check_plan(name, args, overnight, events, final[reference.SOC])

    def same(a, b):
        return isclose(a, b, abs_tol=reference.OPT_TOL, rel_tol=0.)

    status = "timeout"
    if done and complete:
        status = "match" if (same(other, hours) and (saved or same(other, lower))
                             and (expected is None or same(hours, expected))) else "mismatch"
    return dict(case=name, overnight=overnight,
                gap_ok=station_section_conditions(args[0])["satisfied"],
                conflicts=len(solver.conflicts)+solver.covered, covered=solver.covered, split=solver.split,
                ordinary_h=solver.regular_hours, hours=hours, reference_h=other, lower_h=lower,
                site=site, x_kwh=x, evaluated=solver.evaluations, max_rows=solver.max_rows,
                seconds=sec, status=status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1106)
    parser.add_argument("--random", type=int, default=300)
    parser.add_argument("--limit", type=float, default=60.)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--no-postpone", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("output/executions/bound_selection"))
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
            if row["status"] != "match":
                print(row, flush=True)
    print(len(rows), "cases,", sum(r["status"] == "match" for r in rows), "matches,",
          sum(bool(r["conflicts"]) for r in rows), "with conflicts,",
          sum(bool(r["site"]) for r in rows), "improved,",
          sum(not isfinite(r["hours"]) and r["status"] == "match" for r in rows), "infeasible.")
    if any(r["status"] != "match" for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
