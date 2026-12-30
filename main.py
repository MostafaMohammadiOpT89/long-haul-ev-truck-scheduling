"""Run one instance + scenario + method. Edit below, or override from the CLI."""
import argparse
from experiments.schema import Scenario, METHODS, LABELING_ALGORITHMS, make_job
from experiments.execution import run_jobs
from main_parameter_settings import LABELING_ALGORITHM

# Command-line arguments override these defaults.
INSTANCE = "short_cl1_cu2"
METHOD = "partial"  # "full" requires a full battery after each positive charge.
SCENARIO = Scenario()  # Reads the base values from main_parameter_settings.py.
BATCH_NAME = None  # None creates a fresh timestamped batch on every invocation.
TIME_LIMIT_SECONDS = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", default=INSTANCE)
    parser.add_argument("--method", choices=METHODS, default=METHOD,
                        help="Use partial or full charging for EV labeling. Both allow passing a station.")
    parser.add_argument("--labeling-algorithm", choices=LABELING_ALGORITHMS, default=LABELING_ALGORITHM,
                        help="Label representation (default: %(default)s). The paper uses functional labeling.")
    parser.add_argument("--battery", type=float, default=SCENARIO.battery_kwh)
    parser.add_argument("--power", type=float, default=SCENARIO.charging_power_kw)
    parser.add_argument("--spacing", type=float, default=SCENARIO.station_spacing_km)
    parser.add_argument("--consumption", type=float, default=SCENARIO.consumption_kwh_per_km)
    parser.add_argument("--rest-charge-sync", action=argparse.BooleanOptionalAction,
                        default=SCENARIO.rest_charge_sync,
                        help="Allow charging during daily rests. Break charging remains available for EV labeling.")
    parser.add_argument("--t-sync", type=float, default=SCENARIO.t_sync_hours)
    parser.add_argument("--batch", default=BATCH_NAME)
    parser.add_argument("--time-limit", type=float, default=TIME_LIMIT_SECONDS)
    args = parser.parse_args()

    scenario = SCENARIO.with_changes(
        battery_kwh=args.battery,
        charging_power_kw=args.power,
        station_spacing_km=args.spacing,
        consumption_kwh_per_km=args.consumption,
        rest_charge_sync=args.rest_charge_sync,
        t_sync_hours=args.t_sync,
    )

    # Define one job: an instance, a scenario, and a method.
    job = make_job(
        instance=args.instance,
        scenario=scenario,
        method=args.method,
        labeling_algorithm=args.labeling_algorithm,
        families=["single"],
    )

    # Execute that job and save its results in a new batch.
    batch_folder, results = run_jobs(
        jobs=[job],
        batch_name=args.batch,
        time_limit=args.time_limit,
    )

    # An infeasible outcome is still a completed run; errors and timeouts are not.
    result = results[0]
    if result["status"] in {"ok", "infeasible"}:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
