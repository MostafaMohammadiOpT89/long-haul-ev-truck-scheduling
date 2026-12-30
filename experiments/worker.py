"""Isolated solver process: one JSON job in, one result on stdout."""
import argparse
import json
import time
from pathlib import Path
from common.paths import BENCHMARK
from common.route import load_stops
from experiments.schema import validate_job


def solve(job, time_limit=None):
    validate_job(job)
    c = job["configuration"]
    instance = c["instance_id"]
    args = dict(instance_name=instance, instance_path=str(BENCHMARK / instance / (instance + ".txt")),
                consumption=c["consumption_kwh_per_km"], distance_per_cs=c["station_spacing_km"],
                battery_cap=c["battery_kwh"], charging_power=c["charging_power_kw"])
    # Prepare once. Warm starts and any polyhedral restart reuse these same stops.
    args["stops"] = load_stops(args["instance_path"], args["distance_per_cs"])
    if c["method"].startswith("heuristic"):
        from policies.heuristics.driver import run_one
        result = run_one(**args, policy=c["method"].removeprefix("heuristic_"), t_sync=c["t_sync_hours"])
        result.update(termination_status="completed", timed_out=False, rest_charge_sync=True, cs_service_time_h=0.0)
    else:
        args.update(charging_policy="full" if c["method"] == "full" else "partial",
                    rest_charge_sync=c["rest_charge_sync"])
        algorithm = c["labeling_algorithm"]
        if algorithm == "polyhedral":
            from policies.labeling.polyhedral.single_scenario_runner import run_labeling_one
        else:
            from policies.labeling.functional.single_scenario_runner import run_labeling_one
            if c["method"] == "diesel":
                args["charging_policy"] = "diesel"
        started = time.perf_counter()
        result = run_labeling_one(**args, time_limit_seconds=time_limit)
        if (c.get("charging_fallback") == "polyhedral"
                and result["termination_status"] == "unsupported_methodology"):
            # Only comparison policies can restart from the origin when
            # the functional charging rule reports an unsupported interval.
            elapsed = time.perf_counter() - started
            from policies.labeling.polyhedral.single_scenario_runner import run_labeling_one as polyhedral
            remaining = None if time_limit is None else max(0., time_limit - (time.perf_counter() - started))
            detail = result["solver_details"]["methodology_diagnostic"]
            result = polyhedral(**args, time_limit_seconds=remaining, warm_start=False)
            result["computation_time_seconds"] += elapsed
            result["charging_fallback_used"] = True
            result["solver_details"].update(functional_seconds=elapsed, methodology_diagnostic=detail)
        result["solver_used"] = result["labeling_algorithm"]
        result["labeling_algorithm"] = algorithm
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--time-limit", type=float)
    args = parser.parse_args()
    print(json.dumps(solve(json.loads(args.job.read_text(encoding="utf-8")), args.time_limit)))
