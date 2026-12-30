"""Compare a new batch against matching saved paper runs; never invoke solvers."""
import argparse
import math
from pathlib import Path
from common.paths import OUTPUT, PAPER_RESULTS
from common.route import STATION_PLACEMENT
from experiments.results import read_records, write_pair, validate_result


def key(c):
    return tuple(c[k] for k in ("instance_id", "method", "battery_kwh", "charging_power_kw",
                                "station_spacing_km", "consumption_kwh_per_km", "rest_charge_sync", "t_sync_hours"))


def compare(source, tolerance=1e-7):
    references = {}
    for record in read_records(PAPER_RESULTS):
        if record["station_placement"] != STATION_PLACEMENT:
            raise ValueError("The paper and the current station placement differ")
        config_key = key(record)
        if config_key in references:
            raise ValueError("Duplicate configuration in the paper results")
        references[config_key] = record
    comparisons = []
    for row in read_records(source):
        reference = references.get(key(row)) if row.get("station_placement") == STATION_PLACEMENT else None
        actual = row.get("total_route_time_hours")
        expected = reference["total_route_time_hours"] if reference else None
        validation_error = None
        try:
            valid = validate_result(dict(row), row)
        except (ValueError, KeyError) as exc:
            valid, validation_error = False, str(exc)
        match = (row["status"] == "ok" and valid is True and expected is not None
                 and actual is not None and math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance))
        metrics = {}
        if reference:
            for name in ("number_of_cs_stops", "number_of_breaks", "number_of_rests", "total_idle_charging_time_minutes"):
                metrics[name] = {"new": row.get(name), "paper": reference.get(name)}
        comparisons.append(dict(batch_id=row["batch_id"], run_id=row["run_id"], instance_id=row["instance_id"],
            method=row["method"], rest_charge_sync=row["rest_charge_sync"], status=row["status"],
            labeling_algorithm=row.get("labeling_algorithm") if not row["method"].startswith("heuristic") else None,
            station_placement=row.get("station_placement"),
            paper_station_placement=STATION_PLACEMENT,
            reference_found=reference is not None, schedule_valid=valid, validation_error=validation_error,
            new_hours=actual, paper_hours=expected,
            difference_minutes=(actual - expected) * 60 if actual is not None and expected is not None else None,
            objective_matches=match, operational_comparison=metrics))
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--output", type=Path, help="Report stem (without suffix)")
    args = parser.parse_args()
    rows = compare(args.results)
    destination = args.output or OUTPUT / "validation"
    write_pair(destination, rows)
    if any(r["station_placement"] != STATION_PLACEMENT for r in rows):
        print("Station placement differs from the paper. Those runs cannot be compared.")
    for row in rows:
        print(f"{'MATCH' if row['objective_matches'] else 'DIFFERENCE'} {row['run_id']}: new={row['new_hours']}, paper={row['paper_hours']}")
    print(f"{sum(r['objective_matches'] for r in rows)}/{len(rows)} objectives match with valid physical schedules.")
    return 0 if rows and all(r["objective_matches"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
