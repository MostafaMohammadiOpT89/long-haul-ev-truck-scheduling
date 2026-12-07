"""Isolated solver process: one JSON job in, one result on stdout."""
import argparse
import json
from pathlib import Path
from common.paths import BENCHMARK
from experiments.schema import validate_job


def solve(job, time_limit=None):
    validate_job(job)
    c = job["configuration"]
    instance = c["instance_id"]
    args = dict(instance_name=instance, instance_path=str(BENCHMARK / instance / (instance + ".txt")),
                consumption=c["consumption_kwh_per_km"], distance_per_cs=c["station_spacing_km"],
                battery_cap=c["battery_kwh"], charging_power=c["charging_power_kw"])
    if c["method"].startswith("heuristic"):
        from policies.heuristics.driver import run_one
        result = run_one(**args, policy=c["method"].removeprefix("heuristic_"), t_sync=c["t_sync_hours"])
        result.update(termination_status="completed", timed_out=False, rest_charge_sync=True, cs_service_time_h=0.0)
    else:
        from policies.labeling.partial_recharge.single_scenario_runner import run_labeling_one
        result = run_labeling_one(**args, charging_policy="full" if c["method"] == "full" else "partial",
                                  rest_charge_sync=c["rest_charge_sync"], time_limit_seconds=time_limit)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--time-limit", type=float)
    args = parser.parse_args()
    print(json.dumps(solve(json.loads(args.job.read_text(encoding="utf-8")), args.time_limit)))
