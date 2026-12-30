"""Lossless JSON/CSV mirrors, with one record per run attempt."""
import csv
import json
import math
from pathlib import Path

from experiments.schema import normalize_labeling_names
from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, TIME_LIMITS


# Read left to right: configuration, execution, headline results, summaries,
# diagnostics, and finally the potentially large operational records.
COLUMN_GROUPS = (
    ("run_id", "batch_id", "families", "instance_id", "method", "labeling_algorithm", "solver_used", "charging_fallback", "battery_kwh",
     "charging_power_kw", "station_spacing_km", "station_placement", "consumption_kwh_per_km",
     "rest_charge_sync", "t_sync_hours", "cs_service_time_h", "synchronization_enabled",
     "number_of_customer_locations", "number_of_cs_on_route"),
    ("machine_id", "started_at", "time_limit_seconds"),
    ("status", "feasible", "schedule_valid", "solution_class", "optimality_proven", "charging_fallback_used", "timed_out", "total_route_time_hours",
     "best_bound_hours", "optimality_gap_hours", "optimality_tolerance_hours",
     "computation_time_seconds", "elapsed_seconds"),
    ("total_driving_time_hours", "total_service_time_hours", "total_break_time_hours",
     "total_rest_time_hours", "total_charging_time_minutes", "total_idle_charging_time_minutes",
     "total_energy_charged_kWh", "number_of_cs_stops", "number_of_breaks", "number_of_rests",
     "number_of_synchronized_events", "number_of_unsynchronized_charging_events",
     "number_of_rest_synchronized_charging_events", "number_of_break_synchronized_charging_events",
     "number_of_break_fully_synchronized_charging_events", "number_of_break_partial_synchronized_charging_events",
     "number_of_unsynchronized_breaks", "number_of_unsynchronized_rests",
     "percentage_of_charging_events_synchronized", "final_battery_energy_min_kWh", "final_battery_energy_max_kWh"),
    ("number_of_labels_generated", "number_of_labels_dominated", "unsupported_charging_intervals", "discarded_charging_intervals", "num_rule2_sync_stops",
     "num_rule3_forced_charges", "num_rule4_road_interruptions", "num_customer_interruptions",
     "num_cs_passed", "num_guard_break_to_rest", "termination_status", "reason_if_infeasible",
     "error", "validation_errors", "schema_version", "input_sha256", "provenance"),
    ("solver_details", "activity_timeline", "decision_log"),
)

# One public name for each quantity. Original solver names/values remain intact
# in solver_details and can be expanded for the existing analysis interface.
RESULT_ALIASES = {
    "battery_kwh": ("battery_capacity_kWh", "battery_capacity"),
    "charging_power_kw": ("charging_power_kW", "charging_power"),
    "station_spacing_km": ("charging_station_interval_km", "distance_per_cs"),
    "consumption_kwh_per_km": ("energy_consumption_rate_kWh_per_km", "consumption_rate"),
    "total_route_time_hours": ("total_time",),
    "computation_time_seconds": ("computation_time",),
    "number_of_breaks": ("num_breaks",),
    "number_of_rests": ("num_rests",),
    "number_of_cs_stops": ("num_charges",),
    "number_of_cs_on_route": ("num_cs_on_route",),
    "number_of_synchronized_events": ("num_synchronized_events",),
    "number_of_unsynchronized_charging_events": ("num_unsynchronized_charging_events",),
    "number_of_unsynchronized_breaks": ("num_unsynchronized_breaks",),
    "number_of_unsynchronized_rests": ("num_unsynchronized_rests",),
    "number_of_rest_synchronized_charging_events": ("num_charges_sync_with_rest",),
    "number_of_break_synchronized_charging_events": ("num_charges_sync_with_break",),
    "final_battery_energy_min_kWh": ("final_soc_kWh",),
}
RAW_SOLVER_FIELDS = {
    "test_bed_id", "policy", "charging_policy", "activity_list", "counters",
    "methodology_diagnostic", "charging_beyond_minimum_interruption_minutes",
    "incumbent_source", "polyhedral_search_seconds", "warm_start_seconds", "labels_expanded",
    "labels_bound_pruned", "maximum_polytope_vertices",
    "convex_hull_fallbacks", "maximum_hull_fallback_points",
    "total_route_time_min_hours", "total_route_time_max_hours",
    *(alias for aliases in RESULT_ALIASES.values() for alias in aliases),
}


def ordered_fields(fields):
    fields = set(fields)
    front = [name for group in COLUMN_GROUPS[:-1] for name in group if name in fields]
    tail = [name for name in COLUMN_GROUPS[-1] if name in fields]
    # Future/unrecognized fields are retained, but never follow the timelines.
    extra = sorted(fields - set(front) - set(tail))
    return front + extra + tail


def expand_result(row):
    """Restore the original solver fields without changing the saved record."""
    result = dict(row.get("solver_details") or {})
    result.update({k: v for k, v in row.items() if k != "solver_details"})
    return result


def format_result(row, machine_id=None):
    """Pack solver aliases and order one run record; safe to apply repeatedly."""
    row = clean(row)
    details = dict(row.pop("solver_details", None) or {})
    normalize_labeling_names(row)
    for fields in (row, details):
        if "exact_search_seconds" in fields:
            fields["polyhedral_search_seconds"] = fields.pop("exact_search_seconds")
    source = {**details, **row}
    for name, aliases in RESULT_ALIASES.items():
        if row.get(name) is None:
            for alias in aliases:
                if source.get(alias) is not None:
                    row[name] = source[alias]
                    break
    for name in RAW_SOLVER_FIELDS:
        if name in row:
            if name in details and details[name] != row[name]:
                raise ValueError(f"Conflicting original solver field: {name}")
            details[name] = row.pop(name)
    provenance = row.get("provenance") or {}
    row["machine_id"] = row.get("machine_id") or provenance.get("host") or row.get("_cluster_host") or machine_id
    if details:
        row["solver_details"] = {k: details[k] for k in sorted(details)}
    return {k: row[k] for k in ordered_fields(row)}


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    return value


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(clean(payload), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_pair(stem, rows):
    stem = Path(stem)
    rows = clean(rows)
    rows = [format_result(row) if "method" in row and "activity_timeline" in row else row for row in rows]
    fields = ordered_fields({key for row in rows for key in row})
    # JSON objects follow the CSV header order; absent optional fields stay absent.
    rows = [{k: row[k] for k in fields if k in row} for row in rows]
    write_json(stem.with_suffix(".json"), rows)
    path = stem.with_suffix(".csv")
    temporary = path.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, allow_nan=False, separators=(",", ":"))
                             if isinstance(v, (list, dict)) else v for k, v in row.items()})
    temporary.replace(path)


def normalize_result(result):
    from analysis.common.schedules import ALIASES
    result = expand_result(result)
    # The schedule analysis uses these solver fields internally. Rebuild
    # them from the public columns when a record has no original solver aliases.
    for field, public in {
        "battery_capacity_kWh": "battery_kwh", "charging_power_kW": "charging_power_kw",
        "charging_station_interval_km": "station_spacing_km",
        "energy_consumption_rate_kWh_per_km": "consumption_kwh_per_km",
    }.items():
        if result.get(field) is None and result.get(public) is not None:
            result[field] = result[public]
    for target, alias in ALIASES.items():
        if result.get(target) is None and alias in result:
            result[target] = result[alias]
    return result


def validate_result(result, config):
    """Check reported feasibility separately from physical schedule consistency."""
    result.update(normalize_result(result))
    if not result.get("feasible"):
        return None
    if result.get("schedule_valid") is False:
        raise ValueError(f"Solver's schedule validator failed: {result.get('validation_errors')}")
    if not config["method"].startswith("heuristic"):
        validate_labeling_clocks(result["activity_timeline"])
    from analysis.common.schedules import durations, reconstruct_charges
    durations(result)
    if config["method"] != "diesel":
        charges = reconstruct_charges(result)
        if not config["rest_charge_sync"] and any(c["context"] == "rest" for c in charges):
            raise ValueError("Overnight-disabled result contains daily-rest charging")
        if config["method"] == "full" and any(abs(c["departure_soc_kwh"] - config["battery_kwh"]) > 1e-5 for c in charges):
            raise ValueError("Full-charging result leaves a charging stop without a full battery")
        result["total_idle_charging_time_minutes"] = sum(c["outside_minutes"] for c in charges)
        result["total_energy_charged_kWh"] = sum(c["energy_kwh"] for c in charges)
    else:
        result["total_idle_charging_time_minutes"] = 0.0
    return True


def validate_labeling_clocks(timeline):
    """Independently replay the non-overlapping labeling activity timeline."""
    drive_b = drive_r = elapsed_b = elapsed_r = cursor = 0.0
    tolerance = 1e-6
    for event in timeline:
        duration = event["duration_minutes"] / 60
        if abs(event["start_time"] - cursor) > tolerance or duration < -tolerance:
            raise ValueError("Gap, overlap or negative duration in labeling schedule")
        kind = event["type"]
        if kind == "rest":
            if duration + tolerance < MIN_REST_HOURS:
                raise ValueError("Daily rest shorter than required")
            drive_b = drive_r = elapsed_b = elapsed_r = 0.0
        elif kind == "break":
            if duration + tolerance < MIN_BREAK_HOURS:
                raise ValueError("Break shorter than required")
            drive_b = elapsed_b = 0.0
            elapsed_r += duration
        else:
            elapsed_b += duration
            elapsed_r += duration
            if kind == "drive":
                drive_b += duration
                drive_r += duration
        for clock, limit in ((drive_b, TIME_LIMITS.driving_since_break), (drive_r, TIME_LIMITS.driving_since_rest),
                             (elapsed_b, TIME_LIMITS.elapsed_since_break), (elapsed_r, TIME_LIMITS.elapsed_since_rest)):
            if clock > limit + tolerance:
                raise ValueError(f"Hours-of-service limit exceeded after {kind}: {clock} > {limit}")
        cursor = event["end_time"]


def read_records(source):
    source = Path(source)
    if source.is_dir():
        source = source / "results.json"
    rows = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError(f"Expected a result list: {source}")
    # Recover machine names only from a matching saved manifest.
    # Never assign the hostname of the machine merely reading/merging a result.
    batch_folder = source.parent.parent.parent if source.parent.parent.name == "runs" else source.parent
    manifest_path = batch_folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    return [format_result(row, machine_id=manifest.get("host") if manifest.get("batch_id") == row.get("batch_id") else None)
            if "method" in row and "activity_timeline" in row else row for row in rows]


def merge(sources, destination):
    records = {}
    for source in sources:
        for row in read_records(source):
            key = (row["batch_id"], row["run_id"])
            if key in records and records[key] != row:
                raise ValueError(f"Conflicting results for the same attempt: {key}")
            records[key] = row
    rows = sorted(records.values(), key=lambda r: (r["batch_id"], r["run_id"]))
    write_pair(Path(destination) / "results", rows)
    return rows
