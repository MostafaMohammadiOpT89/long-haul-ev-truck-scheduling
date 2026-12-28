"""Refresh the base-case Section 5.2 tables: python -m analysis.charging_policy.run"""

import numpy as np
import pandas as pd
from analysis.common.paper_results import OUTPUT, load_summary
from analysis.common.schedules import load_details

from analysis.conditions.data import CLASSES, MEMBERS, NAMES, at_base



OUT = OUTPUT / "charging_policy/figures"
TEAL = "#247E8B"
GRID = "#DCE2E4"
TOL = 1e-5
METHODS = ["full_labeling", "partial_labeling"]


def base_pairs():
    members = MEMBERS.read_text().splitlines()
    raw = at_base(load_summary())
    runs = raw[raw.instance_id.isin(members) & raw.vehicle_type.eq("electric")
               & raw.policy.isin(METHODS) & raw.record_status.eq("record_available")]
    if runs.result_conflict.any():
        raise ValueError("Resolve conflicting base-case labeling results before plotting.")
    runs = runs[runs.synchronization_enabled.eq(True) & runs.feasible_reported.eq(True)
                & runs.makespan_hours.gt(0)]
    key = ["instance_id", "battery_kwh", "charging_power_kw", "station_spacing_km",
           "consumption_kwh_per_km", "rest_charge_sync", "job_cs_service_time_h"]
    policy_runs = [runs[runs.policy.eq(method)] for method in METHODS]
    pairs = policy_runs[0].merge(policy_runs[1], on=key, validate="one_to_one",
                                 suffixes=("_full", "_partial"))
    if set(pairs.instance_id) != set(members) or pairs.instance_id.duplicated().any():
        raise ValueError("Expected one matched base-case comparison per included instance.")
    pairs["minutes"] = 60 * (pairs.makespan_hours_full - pairs.makespan_hours_partial)
    if pairs.minutes.lt(-TOL).any():
        raise ValueError("Full charging is faster than partial charging; investigate before plotting.")
    pairs.loc[pairs.minutes.abs().lt(TOL), "minutes"] = 0.
    pairs["percent"] = 100 * pairs.minutes / (60 * pairs.makespan_hours_full)
    pairs["route_class"] = pairs.instance_id.str.split("_").str[0]
    return pairs


def load_schedules(pairs):
    wanted = set(pairs.model_run_id_full) | set(pairs.model_run_id_partial)
    schedules = {key: record["result"] for key, record in load_details().items() if key in wanted}
    if set(schedules) != wanted:
        raise ValueError("Detailed schedules must cover all 43 full/partial pairs.")
    return schedules


def schedule_parts(result):
    # The full-policy log calls both customer and station visits "service".
    # Match those events to actual charging locations by cumulative distance.
    events = []
    km = 0.0
    for event in result["activity_timeline"]:
        if event["type"] == "drive":
            km += event["distance_km"]
        events.append((round(km, 6), event))
    stations = {km for km, event in events if event["type"] == "charge"}
    totals = dict.fromkeys(["drive", "customer", "station", "break", "rest", "charge"], 0.0)
    for km, event in events:
        kind = event["type"]
        if kind == "service":
            kind = "station" if km in stations else "customer"
        elif kind.startswith("service@"):
            kind = "station" if kind.startswith("service@CS_") else "customer"
        totals[kind] += event["duration_minutes"]
    if not np.isclose(sum(totals.values()), result["total_route_time_hours"] * 60, atol=TOL, rtol=0):
        raise ValueError("Timeline components do not sum to the saved route duration.")
    return totals


def checked_details(pairs, schedules):
    rows = []
    for row in pairs.itertuples():
        if row.model_run_id_full not in schedules or row.model_run_id_partial not in schedules:
            raise ValueError(f"Missing paired schedules for {row.instance_id}")
        values = {}
        for method in ("full", "partial"):
            result = schedules[getattr(row, "model_run_id_" + method)]
            if abs(result["total_route_time_hours"] - getattr(row, "makespan_hours_" + method)) > TOL:
                raise ValueError(f"Selected schedule differs from summary for {row.instance_id}")
            values[method] = schedule_parts(result)
        delta = {k: values["full"][k] - values["partial"][k] for k in values["full"]}
        if abs(sum(delta.values()) - row.minutes) > TOL:
            raise ValueError(f"Unexplained duration difference for {row.instance_id}")
        rows.append(dict(instance_id=row.instance_id, **delta, minutes=row.minutes))
    if not rows:
        raise ValueError("No matched pairs with both schedules for the example figure.")
    return pd.DataFrame(rows).set_index("instance_id")


def main():
    pairs = base_pairs()
    schedules = load_schedules(pairs) if load_details() else {}
    components = checked_details(pairs, schedules) if schedules else None
    table_dir = OUT.parent / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    pairs.to_csv(table_dir / "paired_routes.csv", index=False)
    if components is not None:
        components.to_csv(table_dir / "time_components.csv")
    summary = pd.DataFrame([
        dict(route_class=c, n=len(g), mean_full_hours=g.makespan_hours_full.mean(),
             mean_partial_hours=g.makespan_hours_partial.mean(), mean_saving_minutes=g.minutes.mean(),
             mean_saving_pct=g.percent.mean(), median_saving_pct=g.percent.median(),
             p90_saving_pct=g.percent.quantile(.9))
        for c in [*CLASSES, "all"]
        for g in [pairs if c == "all" else pairs[pairs.route_class.eq(c)]]])
    summary.to_csv(table_dir / "summary.csv", index=False)
    lines = [r"\begin{table}[htbp]\centering", r"\caption{Route-time savings from partial charging relative to full charging at the base settings. Percentages use full-charging duration as denominator.}",
             r"\label{tab:charging_policy}", r"\begin{tabular}{lrrrr}\toprule",
             r"Route class & $n$ & Mean saving (min) & Mean saving (\%) & P90 (\%) \\", r"\midrule"]
    for r in summary.itertuples():
        lines.append(f"{NAMES[r.route_class]} & {r.n} & {r.mean_saving_minutes:.1f} & {r.mean_saving_pct:.2f} & {r.p90_saving_pct:.2f}" + r" \\")
    lines += [r"\bottomrule\end{tabular}", r"\end{table}"]
    (table_dir / "summary.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
