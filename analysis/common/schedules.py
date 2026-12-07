"""Join and validate the current detailed export, including concurrent charging."""
import json
from collections import defaultdict
from functools import lru_cache

import numpy as np
import pandas as pd

from analysis.common.paper_results import ROOT, SOURCE, JSON_SOURCE, RESULTS, load_summary, require

DETAILS = RESULTS / "details.jsonl"
TOL = 1e-5
ALIASES = {
    "total_route_time_hours": "total_time", "computation_time_seconds": "computation_time",
    "number_of_breaks": "num_breaks", "number_of_rests": "num_rests",
    "number_of_cs_stops": "num_charges", "number_of_synchronized_events": "num_synchronized_events",
    "battery_capacity_kWh": "battery_capacity", "charging_power_kW": "charging_power",
    "energy_consumption_rate_kWh_per_km": "consumption_rate",
    "final_battery_energy_min_kWh": "final_soc_kWh",
}


def same_value(a, b):
    if pd.isna(a) or pd.isna(b):
        return bool(pd.isna(a) and pd.isna(b))
    if isinstance(a, (int, float, np.number)) and not isinstance(a, (bool, np.bool_)):
        return bool(np.isclose(a, b, atol=TOL, rtol=0))
    return a == b


def durations(result):
    """Non-overlapping elapsed components, with physical charge overlap removed."""
    totals = defaultdict(float)
    for event in result["activity_timeline"]:
        kind = "service" if event["type"].startswith("service@") else event["type"]
        require(kind in {"drive", "service", "charge", "break", "rest"}, f"Unknown activity: {kind}")
        totals[kind] += event["idle_minutes"] if kind == "charge" and "energy_kWh" in event else event["duration_minutes"]
    require(abs(sum(totals.values()) - result["total_route_time_hours"] * 60) < TOL,
            f"Duration components disagree for {result['instance_id']}")
    return totals


def reconstruct_charges(result, instance_id=None):
    """Validate battery balance and recover physical charge intervals and overlap."""
    instance_id = instance_id or result["instance_id"]
    capacity = result["battery_capacity_kWh"]
    consumption = result["energy_consumption_rate_kWh_per_km"]
    soc, distance = float(capacity), 0.
    interruptions, charges = [], []
    timeline = result["activity_timeline"]
    for index, event in enumerate(timeline):
        start, end, minutes = event["start_time"], event["end_time"], event["duration_minutes"]
        require(abs((end - start) * 60 - minutes) < TOL and minutes >= -TOL, "Invalid activity duration")
        require(start >= -TOL and end <= result["total_route_time_hours"] + TOL, "Activity outside route horizon")
        if event["type"] == "drive":
            distance += event["distance_km"]
            soc -= event["distance_km"] * consumption
            require(soc >= -TOL, f"Negative battery energy on {instance_id}")
        if event["type"] in {"break", "rest"}:
            interruptions.append(event)
        if event["type"] != "charge":
            continue
        heuristic = "energy_kWh" in event
        energy = event["energy_kWh"] if heuristic else event["energy_charged_min_kWh"]
        arrival = event["arrival_soc_kWh"] if heuristic else event["arrival_soc_min_kWh"]
        departure = event["departure_soc_kWh"] if heuristic else event["departure_soc_min_kWh"]
        physical = 60 * energy / event["power_kW"]
        extra = event["idle_minutes"] if heuristic else event["extra_charge_time_min_minutes"]
        context = (event.get("synchronized_with") if heuristic else event["sync_window_type"]) or "outside"
        require(context in {"outside", "break", "rest"}, "Unknown charging context")
        require(abs(soc - arrival) < TOL and energy > TOL, f"Arrival energy mismatch on {instance_id}")
        require(-TOL <= extra <= physical + TOL, "Invalid uncovered charging duration")
        if heuristic:
            require(abs(physical - minutes) < TOL, "Physical charging duration disagrees with energy")
            require(abs(physical - extra - event["overlap_minutes"]) < TOL, "Charging overlap mismatch")
            matching = [e for e in timeline if e["type"] == context and
                        min(end, e["end_time"]) - max(start, e["start_time"]) > TOL]
            overlap = sum(60 * (min(end, e["end_time"]) - max(start, e["start_time"])) for e in matching)
            require(abs(overlap - (physical - extra)) < TOL, "Charging does not overlap the recorded interruption")
        else:
            require(abs(extra - minutes) < TOL and abs(start - event["arrival_time_min_hours"]) < TOL,
                    "Minimum-time charging fields disagree")
            if context == "outside":
                require(abs(physical - extra) < TOL, "Uncovered charging mismatch")
            else:
                require(bool(interruptions), "Missing charging interruption")
                stop = interruptions[-1]
                require(stop["type"] == context and abs(stop["end_time"] - start) < TOL,
                        "Charging is not adjacent to its break/rest")
                require(physical - extra <= stop["duration_minutes"] + TOL,
                        f"Charging exceeds overlap on {instance_id}, event {index}: physical={physical}, extra={extra}, interruption={stop}")
            # Right-align charging within the interruption; extensions follow it.
            start = end - physical / 60
            if context != "outside":
                require(start >= stop["start_time"] - TOL, "Charging starts before its interruption")
        soc += energy
        require(abs(soc - departure) < TOL and -TOL <= soc <= capacity + TOL,
                f"Departure energy mismatch on {instance_id}")
        charges.append(dict(instance_id=instance_id, route_class=instance_id.split("_")[0],
            event_index=index, context=context, station=event.get("cs_node", event.get("location")),
            distance_km=distance, energy_kwh=energy, physical_minutes=physical,
            outside_minutes=max(0., extra), overlap_minutes=max(0., physical - extra),
            display_start_hours=start, display_end_hours=end, power_kw=event["power_kW"],
            arrival_soc_kwh=arrival, departure_soc_kwh=soc,
            arrival_to_break_minutes=event.get("arrival_time_to_break_minutes"),
            arrival_to_rest_minutes=event.get("arrival_time_to_rest_minutes")))
    require(abs(soc - result["final_battery_energy_min_kWh"]) < TOL,
            f"Terminal battery energy mismatch on {instance_id}")
    return charges


def load_details():
    if not DETAILS.is_file():
        return {}
    stamp = tuple((p.stat().st_mtime_ns, p.stat().st_size) for p in [DETAILS, SOURCE, JSON_SOURCE] if p.exists())
    return _load_details(stamp)


@lru_cache(maxsize=1)
def _load_details(stamp):
    return validate_details(load_summary(), DETAILS)


def validate_details(summary, path):
    """Validate a proposed import before replacing any authoritative files."""
    records, seen_indices = {}, set()
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            index = record["summary_row_index"]
            require(isinstance(index, int) and 0 <= index < len(summary), "Invalid summary row index")
            require(index not in seen_indices, "Duplicate detailed observation")
            seen_indices.add(index)
            row = summary.iloc[index]
            for key in ["paper_cohort", "policy_label", "source_run"]:
                require(record[key] == row[key], f"Detail/summary mismatch: {key}, row {index}")
            for key, value in record["configuration"].items():
                require(same_value(value, row[key]), f"Configuration mismatch: {key}, row {index}")
            result = dict(record["result"])
            for key, alias in ALIASES.items():
                if result.get(key) is None and alias in result:
                    result[key] = result[alias]
            require(int(result["job_job_id"]) == int(row.job_job_id), "Source job identifier mismatch")
            for key, value in record["metrics"].items():
                if pd.isna(value):
                    value = result.get(key)
                require(same_value(value, row[key]), f"Metric mismatch: {key}, row {index}")
            for key in ["instance_id", "job_algorithm", "job_battery_cap", "job_charging_power",
                        "job_distance_per_cs", "job_consumption", "rest_charge_sync"]:
                require(same_value(result[key], row[key]), f"Raw-result mismatch: {key}, row {index}")
            require(record["activity_timeline"] == result["activity_timeline"], "Conflicting timeline copies")
            require(bool(result["activity_timeline"]), "Empty activity timeline")
            require(abs(max(e["end_time"] for e in result["activity_timeline"]) - row.makespan_hours) < TOL,
                    "Timeline does not reach the saved route duration")
            if row.policy != "driver_heuristic":
                previous = 0.
                for event in result["activity_timeline"]:
                    require(abs(event["start_time"] - previous) < TOL, "Gap/overlap in labeling timeline")
                    previous = event["end_time"]
            durations(result)
            # Diesel-proxy charge actions are bookkeeping on a nonbinding battery,
            # not physical diesel refueling or valid electric charging sessions.
            charges = reconstruct_charges(result) if row.vehicle_type == "electric" else []
            if not row.rest_charge_sync:
                require(all(c["context"] != "rest" for c in charges), "Disabled-rest run contains rest charging")
            require(sum(e["type"] == "charge" for e in result["activity_timeline"]) == int(row.number_of_cs_stops),
                    "Charge-event count mismatch")
            require(abs(sum(c["outside_minutes"] for c in charges) - row.total_idle_charging_time_minutes) < TOL,
                    "Uncovered charging does not match the summary")
            records[row.model_run_id] = dict(record, result=result, model_run_id=row.model_run_id,
                                             validated_charges=charges)
    require(len(records) == len(summary), "Detailed export does not cover every summary record")
    return records
