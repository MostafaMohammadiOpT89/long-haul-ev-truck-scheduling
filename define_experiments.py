"""Define experiments in paper order. This script never runs a solver.

Parameter values live together in main_parameter_settings.py. Each block below
corresponds to an analysis in Section 5. Shared reference runs are added once,
at their first use, and retain the names of every family that uses them.
"""
import argparse
import json
from pathlib import Path
from experiments.schema import Scenario, SCHEMA_VERSION, LABELING_ALGORITHMS, CHARGING_FALLBACKS, make_job, paper_instances
from main_parameter_settings import SENSITIVITY_VALUES, SYNCHRONIZATION_HORIZONS_HOURS, LABELING_ALGORITHM, FUNCTIONAL_CHARGING_FALLBACK

# This order follows Sections 5.1, 5.2 and 5.3, not the order of CLI arguments.
FAMILIES = ("base", "overnight", "sensitivity", "charging_policy", "heuristic", "horizon")


def build_jobs(instances=None, families=FAMILIES, labeling_algorithm=LABELING_ALGORITHM,
               charging_fallback=FUNCTIONAL_CHARGING_FALLBACK):
    instances = paper_instances() if instances is None else list(instances)
    if not instances or set(families) - set(FAMILIES):
        raise ValueError("Provide instances and valid paper experiment families")
    base = Scenario()
    jobs = {}

    def add(instance, scenario, method, family):
        job = make_job(instance, scenario, method, [family], labeling_algorithm=labeling_algorithm,
                       charging_fallback=charging_fallback)
        if job["run_id"] in jobs:
            job["families"] = sorted(set(jobs[job["run_id"]]["families"] + job["families"]))
        jobs[job["run_id"]] = job

    # 5.1 Conditions for effective electric operation
    # Base performance (Figure 4). The SAME runs also supply charging breakdowns,
    # the time decomposition and schedule examples (Figures 5-6 and Table 7).
    if "base" in families:
        for instance in instances:
            add(instance, base, "diesel", "base")
            add(instance, base, "partial", "base")

    # Availability of overnight charging (Figure 7).
    # Include the reference runs even when this family is selected on its own.
    if "overnight" in families:
        for instance in instances:
            add(instance, base, "diesel", "overnight")
            add(instance, base, "partial", "overnight")
        without_overnight = base.with_changes(rest_charge_sync=False)
        for instance in instances:
            add(instance, without_overnight, "partial", "overnight")

    # Technology and infrastructure sensitivities (Figure 8).
    # Complete each parameter/level across all instances before moving on.
    if "sensitivity" in families:
        for instance in instances:
            add(instance, base, "diesel", "sensitivity")
            add(instance, base, "partial", "sensitivity")
        for parameter, values in SENSITIVITY_VALUES.items():
            for value in values:
                scenario = base.with_changes(**{parameter: value})
                for instance in instances:
                    add(instance, scenario, "partial", "sensitivity")

    # 5.2 The value of partial versus full charging (Figures 9-10).
    if "charging_policy" in families:
        for instance in instances:
            add(instance, base, "partial", "charging_policy")
            add(instance, base, "full", "charging_policy")

    # 5.3 Simple scheduling rules
    # Compare the two heuristic policies with partial labeling (Figure 11).
    if "heuristic" in families:
        for instance in instances:
            add(instance, base, "partial", "heuristic")
            add(instance, base, "heuristic_full", "heuristic")
            add(instance, base, "heuristic_overlap", "heuristic")

    # Synchronization horizon (Figure 12), using the overlap heuristic.
    # Its base-horizon runs above are reused rather than executed a second time.
    if "horizon" in families:
        for instance in instances:
            add(instance, base, "partial", "horizon")
        for horizon in SYNCHRONIZATION_HORIZONS_HOURS:
            scenario = base.with_changes(t_sync_hours=horizon)
            for instance in instances:
                add(instance, scenario, "heuristic_overlap", "horizon")
    return list(jobs.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances", nargs="+", help="Default: all 43 paper instances")
    parser.add_argument("--families", nargs="+", choices=FAMILIES, default=list(FAMILIES))
    parser.add_argument("--labeling-algorithm", choices=LABELING_ALGORITHMS, default=LABELING_ALGORITHM)
    parser.add_argument("--charging-fallback", choices=CHARGING_FALLBACKS, default=FUNCTIONAL_CHARGING_FALLBACK)
    parser.add_argument("--output", type=Path, default=Path("experiments/plans/paper.json"))
    args = parser.parse_args()
    jobs = build_jobs(args.instances, args.families, args.labeling_algorithm, args.charging_fallback)
    plan = dict(schema_version=SCHEMA_VERSION, suite="paper", jobs=jobs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"Defined {len(jobs)} runs across {len({j['configuration']['instance_id'] for j in jobs})} instances: {args.output}")
    print("No solvers were started.")


if __name__ == "__main__":
    main()
