"""Run an explicit experiment plan. Every invocation creates a NEW batch."""
import argparse
from pathlib import Path
from experiments.execution import run_jobs
from experiments.schema import load_plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--batch", help="New batch name; default includes a timestamp")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--time-limit", type=float, help="Optional seconds per solver run")
    parser.add_argument("--shard", help="Disjoint portion, e.g. 1/4, 2/4, 3/4, 4/4 on four machines")
    parser.add_argument("--run-id", action="append", help="Select a run; repeat to retry several jobs in a NEW batch")
    parser.add_argument("--analyse", action="store_true")
    parser.add_argument("--plots-only", action="store_true", help="Analysis: skip TeX illustrations")
    args = parser.parse_args()
    jobs = load_plan(args.plan)["jobs"]
    if args.run_id:
        missing = set(args.run_id) - {j["run_id"] for j in jobs}
        if missing:
            parser.error(f"Unknown run IDs: {sorted(missing)}")
        jobs = [j for j in jobs if j["run_id"] in args.run_id]
    if args.shard:
        try:
            index, total = map(int, args.shard.split("/"))
            assert 1 <= index <= total
        except (ValueError, AssertionError):
            parser.error("--shard must be INDEX/TOTAL, with 1 <= INDEX <= TOTAL")
        jobs = jobs[index - 1::total]
    folder, rows = run_jobs(jobs, batch_name=args.batch, workers=args.workers, time_limit=args.time_limit)
    if args.analyse:
        from experiments.analyse import analyse
        analyse(folder, plots_only=args.plots_only)
    return 0 if all(r["status"] in {"ok", "infeasible"} for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
