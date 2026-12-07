"""Validated inputs for the November 2026 paper export (no historical fallback)."""
import hashlib
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from common.paths import ROOT
from main_parameter_settings import BASE_SCENARIO, SENSITIVITY_VALUES, SYNCHRONIZATION_HORIZONS_HOURS

RESULTS = Path(os.environ.get("EV_TRUCK_RESULTS", str(ROOT / "output/runs"))).resolve()
SOURCE = RESULTS / "results.csv"
JSON_SOURCE = SOURCE.with_suffix(".json")
MEMBERS = ROOT / "instances/PAPER_INSTANCE_SET_43.txt"
OUTPUT = Path(os.environ.get("EV_TRUCK_ANALYSIS_OUTPUT", str(ROOT / "analysis")))
PARAMETERS = ("battery_kwh", "charging_power_kw", "station_spacing_km", "consumption_kwh_per_km")
BASE = tuple(BASE_SCENARIO[name] for name in PARAMETERS)
SENSITIVITIES = tuple(tuple(SENSITIVITY_VALUES[name]) for name in PARAMETERS)
PARAMETER_COLUMNS = ("job_battery_cap", "job_charging_power", "job_distance_per_cs", "job_consumption")
POLICIES = {
    "diesel_lb": ("partial_labeling", "partial", "diesel_proxy"),
    "partial": ("partial_labeling", "partial", "electric"),
    "full": ("full_labeling", "full", "electric"),
    "heuristic_full": ("driver_heuristic", "full", "electric"),
    "heuristic_overlap": ("driver_heuristic", "overlap", "electric"),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def display_path(path):
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def configurations():
    values = [BASE]
    for index, levels in enumerate(SENSITIVITIES):
        for level in levels:
            setting = list(BASE)
            setting[index] = level
            values.append(tuple(setting))
    return values


def require(condition, message):
    if not condition:
        raise ValueError(message)


def detail_summary():
    """Recover the summary columns from the checked-in per-job detail export."""
    from analysis.common.schedules import ALIASES
    rows = []
    with (SOURCE.parent / "details.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            record = json.loads(line)
            row = {k: v for k, v in record["result"].items() if not isinstance(v, (list, dict))}
            for key, alias in ALIASES.items():
                if row.get(key) is None and alias in row:
                    row[key] = row[alias]
            for key, value in record["metrics"].items():
                if value is not None or key not in row:
                    row[key] = value
            row.update(record["configuration"])
            for key in ("paper_cohort", "policy_label", "source_run", "source_file", "summary_row_index"):
                row[key] = record[key]
            rows.append(row)
    frame = pd.DataFrame(rows).fillna(np.nan).infer_objects().sort_values("summary_row_index").reset_index(drop=True)
    require(frame.summary_row_index.tolist() == list(range(len(frame))), "Invalid detail export indices")
    return frame


def load_summary(source=SOURCE, json_source=JSON_SOURCE):
    """Normalize names, retaining original job/solver metadata and unknown statuses."""
    if source == SOURCE and json_source == JSON_SOURCE and not source.exists() and not json_source.exists():
        return normalize_summary(detail_summary())
    raw = pd.read_csv(source)
    payload = json.loads(json_source.read_text(encoding="utf-8"))
    mirror = pd.DataFrame(payload["rows"]).fillna(np.nan)
    require(payload["n_rows"] == len(raw) == len(mirror), "CSV/JSON row counts differ")
    require(set(raw.columns) == set(mirror.columns), "CSV/JSON fields differ")
    pd.testing.assert_frame_equal(raw, mirror[raw.columns], check_dtype=False,
                                  check_exact=False, rtol=1e-12, atol=1e-9)
    return normalize_summary(raw)


def policy_spec(label):
    if label in POLICIES:
        return POLICIES[label]
    if label == "partial_rest_sync_off":
        return POLICIES["partial"]
    match = re.fullmatch(r"heuristic_(full|overlap)_tsync_(\d+)min", label)
    require(match is not None, f"Unknown policy label: {label}")
    return POLICIES["heuristic_" + match[1]]


CONFIGURATION_KEY = ["instance_id", "policy", "charging_policy", "vehicle_type", "solver_algorithm",
                     *PARAMETERS, "rest_charge_sync", "t_sync_hours", "job_cs_service_time_h",
                     "job_safety_buffer_frac", "synchronization_enabled"]


def normalize_summary(raw, allow_duplicate_configurations=False):
    """Validate scientific inputs and normalize labels from both export formats."""
    members = set(MEMBERS.read_text().splitlines())
    require(len(members) == 43, "Expected 43 paper instances")
    require(set(raw.instance_id) == members, "Export differs from the paper instance set")
    specs = raw.policy_label.map(policy_spec)
    for label, group in raw.groupby("policy_label"):
        match = re.fullmatch(r"heuristic_(full|overlap)_tsync_(\d+)min", label)
        if match:
            require(np.allclose(group.t_sync_hours * 60, int(match[2])), "Horizon label disagrees with settings")
        if label == "partial_rest_sync_off":
            require(group.rest_charge_sync.eq(False).all(), "Disabled-rest label has charging enabled")
    require(raw.job_status.eq("ok").all(), "Some jobs did not finish with status ok")
    require(raw.feasible.eq(True).all(), "Handle infeasible/missing outcomes before plotting")
    require(~raw.timed_out.eq(True).any(), "A timed-out run needs separate treatment")
    require(np.isfinite(raw.total_route_time_hours).all() and raw.total_route_time_hours.gt(0).all(),
            "Missing/nonpositive route duration")
    require(raw.job_rest_charge_sync.eq(raw.rest_charge_sync).all(), "Rest-sync metadata disagree")
    require(raw.synchronization_enabled.eq(True).all(), "Unexpected disabled synchronization")
    require(raw.job_cs_service_time_h.eq(0).all(), "Station service assumptions changed")
    require(~raw.duplicated(["source_run", "job_job_id"]).any(), "Duplicate source job identifier")
    # Compare each populated solver-specific alias with the authoritative job inputs.
    for job, aliases in {
        "job_battery_cap": ["battery_capacity", "battery_capacity_kWh"],
        "job_charging_power": ["charging_power", "charging_power_kW"],
        "job_distance_per_cs": ["distance_per_cs", "charging_station_interval_km"],
        "job_consumption": ["consumption_rate", "energy_consumption_rate_kWh_per_km"],
        "job_cs_service_time_h": ["cs_service_time_h"],
        "job_t_sync_hours": ["t_sync_hours"],
        "total_route_time_hours": ["total_time", "total_route_time_min_hours"],
    }.items():
        for alias in aliases:
            mask = raw[job].notna() & raw[alias].notna()
            require(np.allclose(raw.loc[mask, job], raw.loc[mask, alias], atol=1e-7, rtol=0),
                    f"Conflicting metadata: {job} and {alias}")
    frame = raw.copy()
    for target, source in zip(PARAMETERS, PARAMETER_COLUMNS):
        frame[target] = raw[source]
    for index, target in enumerate(["policy", "charging_policy", "vehicle_type"]):
        frame[target] = specs.map(lambda spec: spec[index])
    # 'full' identifies the charging restriction, not the implementation: the new
    # export explicitly uses full_from_partial_labeling, preserved here.
    frame["solver_algorithm"] = raw.job_algorithm
    frame["makespan_hours"] = raw.total_route_time_hours
    frame["feasible_reported"] = raw.feasible
    frame["schedule_valid_reported"] = raw.schedule_valid
    frame["record_status"] = "record_available"
    frame["result_conflict"] = False  # Duplicate/conflicting inputs rejected above.
    frame["model_run_id"] = raw.source_run + ":" + raw.job_job_id.astype(str)
    frame["route_class"] = raw.instance_id.str.split("_").str[0]
    if not allow_duplicate_configurations:
        require(~frame.duplicated(CONFIGURATION_KEY).any(), "Duplicate instance/policy/configuration")
    return frame


def input_audit(frame):
    """A machine-readable availability record, without inferring optimality."""
    from analysis.common.schedules import DETAILS, load_details
    details = load_details()
    pending = [] if details else ["Event-level timelines and charging energy by stop for all policies"]
    base_mask = np.logical_and.reduce([frame[p].eq(v) for p, v in zip(PARAMETERS, BASE)])
    base = frame.loc[base_mask]
    off = base[base.policy.eq("partial_labeling") & base.rest_charge_sync.eq(False)]
    if set(off.instance_id) != set(MEMBERS.read_text().splitlines()):
        pending.append("Matched base-case runs with rest_charge_sync=false")
    horizons = {}
    optional_backup_data = []
    expected_hours = SYNCHRONIZATION_HORIZONS_HOURS
    for policy in ["full", "overlap"]:
        driver = base[base.policy.eq("driver_heuristic") & base.charging_policy.eq(policy) & base.rest_charge_sync.eq(True)]
        horizons[policy] = sorted(driver.t_sync_hours.dropna().unique().tolist())
        missing = [h for h in expected_hours if driver[driver.t_sync_hours.eq(h)].instance_id.nunique() != 43]
        if missing:
            target = pending if policy == "overlap" else optional_backup_data
            target.append(f"{policy} heuristic: complete cohorts at horizons {missing} hours")
    groups = ["paper_cohort", "policy_label", *PARAMETERS, "rest_charge_sync", "t_sync_hours"]
    coverage = frame.groupby(groups, dropna=False).agg(
        records=("instance_id", "size"), instances=("instance_id", "nunique"),
        feasible_reported=("feasible_reported", "sum")).reset_index()
    source = SOURCE if SOURCE.exists() else DETAILS
    return dict(source=display_path(source), source_sha256=sha(source),
                json_source_sha256=sha(JSON_SOURCE) if JSON_SOURCE.exists() else None, membership_sha256=sha(MEMBERS),
                rows=len(frame), instances=frame.instance_id.nunique(), csv_json_agree=True if SOURCE.exists() else None,
                base_settings=dict(zip(PARAMETERS, BASE)), configurations=coverage.to_dict("records"),
                heuristic_horizons_hours=sorted(frame.loc[frame.policy.eq("driver_heuristic"), "t_sync_hours"].dropna().unique().tolist()),
                heuristic_horizons_by_policy=horizons,
                overnight_disabled_records=int(frame.rest_charge_sync.eq(False).sum()),
                detail_records=len(details),
                details_source=display_path(DETAILS) if details else None,
                details_sha256=sha(DETAILS) if details else None,
                validated_electric_schedules=sum(r["policy_label"] != "diesel_lb" for r in details.values()),
                solver_algorithms=frame.groupby("policy_label").solver_algorithm.unique().apply(list).to_dict(),
                job_status_counts=frame.job_status.value_counts().to_dict(),
                timeouts_reported=int(frame.timed_out.eq(True).sum()),
                timeout_status_missing=int(frame.timed_out.isna().sum()),
                pending=pending,
                optional_backup_data=optional_backup_data,
                limitations=(["No saved search-completion certificate or input/code hashes."]
                             if RESULTS == (ROOT / "output/runs").resolve() else []) + [
                             "Full charging uses full_from_partial_labeling in this export.",
                             "Station-spacing scenarios need not use nested station locations.",
                             "Only one-at-a-time settings; no battery-power interaction grid."])
