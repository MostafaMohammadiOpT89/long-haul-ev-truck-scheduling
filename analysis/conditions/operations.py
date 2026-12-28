"""Explain base-case penalties and reconstruct charging on minimum-time paths.

The saved charge activity duration is *additional* elapsed time. Physical
charging time is recovered from charged energy / power. For display only,
charging is left-aligned within breaks and rests (placement is not unique).
"""
import json
from pathlib import Path

import pandas as pd

from analysis.conditions.data import CLASSES, NAMES, sha
from main_parameter_settings import MIN_BREAK_HOURS
from analysis.common.schedules import DETAILS, load_details, durations as schedule_durations, reconstruct_charges as schedule_charges

TOL = 1e-6
CONTEXTS = ["break", "rest", "outside"]


def selected_records(base):
    wanted = set(base.model_run_id) | set(base.diesel_model_run_id)
    records = {key: record for key, record in load_details().items() if key in wanted}
    assert set(records) == wanted and len(records) == 86
    return records


def selected_result(record):
    return record["result"]


def durations(result):
    return schedule_durations(result)


def reconstruct_charges(result, instance_id):
    """Validate chronological energy balance and locate physical charging bars."""
    charges = schedule_charges(result, instance_id)
    timeline = result["activity_timeline"]
    for charge in charges:
        if charge["context"] in {"break", "rest"}:
            stop = next(e for e in reversed(timeline[:charge["event_index"]])
                        if e["type"] in {"break", "rest"})
            assert stop["type"] == charge["context"]
            charge["display_start_hours"] = stop["start_time"]
            charge["display_end_hours"] = stop["start_time"] + charge["physical_minutes"] / 60
            assert charge["display_end_hours"] <= stop["end_time"] + charge["outside_minutes"] / 60 + TOL
    return charges


def analyze(base):
    records = selected_records(base)
    rows, events, provenance = [], [], []
    for row in base.itertuples():
        er, dr = records[row.model_run_id], records[row.diesel_model_run_id]
        ev, diesel = selected_result(er), selected_result(dr)
        e, d = durations(ev), durations(diesel)
        delta = {k: e[k] - d[k] for k in {"drive", "service", "charge", "break", "rest"}}
        for kind in ["drive", "service", "rest"]:
            assert abs(delta[kind]) < TOL
        assert abs(delta["charge"] + delta["break"] - row.gap_minutes) < TOL
        assert delta["charge"] >= -TOL and delta["break"] >= -TOL
        extra_breaks = ev["number_of_breaks"] - diesel["number_of_breaks"]
        assert abs(60 * MIN_BREAK_HOURS * extra_breaks - delta["break"]) < TOL
        assert abs(delta["charge"] - ev["total_idle_charging_time_minutes"]) < TOL
        category = ("no penalty" if row.gap_minutes < TOL else
                    "charging only" if delta["break"] < TOL else
                    "extra breaks only" if delta["charge"] < TOL else "both")
        rows.append(dict(instance_id=row.instance_id, route_class=row.route_class,
                         label=row.instance_id.split("_", 1)[1].replace("_Balanced", " B").replace("_Unbalanced", " U"),
                         penalty_minutes=row.gap_minutes, outside_minutes=delta["charge"],
                         extra_break_minutes=delta["break"], extra_breaks=extra_breaks,
                         ev_breaks=ev["number_of_breaks"], diesel_breaks=diesel["number_of_breaks"],
                         ev_rests=ev["number_of_rests"], diesel_rests=diesel["number_of_rests"],
                         category=category))
        events.extend(reconstruct_charges(ev, row.instance_id))
        provenance.append(dict(instance_id=row.instance_id, electric_run=row.model_run_id,
                               diesel_run=row.diesel_model_run_id,
                               electric_summary_row=er["summary_row_index"],
                               diesel_summary_row=dr["summary_row_index"]))
    return pd.DataFrame(rows), pd.DataFrame(events), records, provenance


def charging_summary(events):
    rows = []
    for route in [*CLASSES, "all"]:
        group = events if route == "all" else events[events.route_class.eq(route)]
        for context in CONTEXTS:
            part = group[group.context.eq(context)]
            minutes = group.outside_minutes.sum() if context == "outside" else part.overlap_minutes.sum()
            energy = ((group.outside_minutes * group.power_kw / 60).sum() if context == "outside"
                      else (part.overlap_minutes * part.power_kw / 60).sum())
            rows.append(dict(route_class=route, context=context, instances=group.instance_id.nunique(),
                             stops=len(part), total_stops=len(group), energy_kwh=energy,
                             physical_minutes=minutes,
                             stop_share_pct=100 * len(part) / len(group),
                             energy_share_pct=100 * energy / group.energy_kwh.sum()))
    return pd.DataFrame(rows)


def penalty_summary(data):
    """Equal-instance class means, including cases with zero time penalty."""
    rows = []
    for route in [*CLASSES, "all"]:
        group = data if route == "all" else data[data.route_class.eq(route)]
        rows.append(dict(route_class=route, n=len(group),
                         no_penalty=int(group.penalty_minutes.lt(TOL).sum()),
                         with_extra_breaks=int(group.extra_breaks.gt(0).sum()),
                         mean_outside_minutes=group.outside_minutes.mean(),
                         mean_extra_break_minutes=group.extra_break_minutes.mean(),
                         mean_penalty_minutes=group.penalty_minutes.mean()))
    return pd.DataFrame(rows)


def write_penalty_table(summary, folder):
    """Keep the same columns as the manuscript's Section 5.1 table."""
    lines = [r"\begin{table}[htbp]", r"    \centering",
             r"    \caption{Sources of additional route time relative to diesel. Percentages in parentheses give each source's share of the row total.}",
             r"    \label{tab:penalty_summary}", r"    \small", r"    \setlength{\tabcolsep}{5pt}",
             r"    \begin{tabular}{@{}lcrrr@{}}", r"        \toprule",
             r"        \multirow{2}{*}{Route class} & \multirow{2}{*}{\shortstack{Instances with\\extra breaks}}",
             r"        & \multicolumn{3}{c}{Mean additional time (min)} \\",
             r"        \cmidrule(l){3-5}",
             r"        & & Uncovered charging & Extra breaks & Total \\", r"        \midrule"]
    for r in summary.itertuples():
        if r.route_class == "all":
            lines.append(r"        \midrule")
        def component(minutes):
            if r.mean_penalty_minutes < TOL:
                return "0.0"
            return f"{minutes:.1f} ({100 * minutes / r.mean_penalty_minutes:.0f}\\%)"
        cells = [NAMES[r.route_class], f"{r.with_extra_breaks}/{r.n}",
                 component(r.mean_outside_minutes), component(r.mean_extra_break_minutes),
                 f"{r.mean_penalty_minutes:.1f}"]
        lines.append("        " + " & ".join(cells) + r" \\")
    lines += [r"        \bottomrule", r"    \end{tabular}", r"\end{table}", ""]
    (folder / "penalty_summary.tex").write_text("\n".join(lines), encoding="utf-8")


def select_examples(base, data, events):
    """Select examples that actually exhibit the stated mechanism in this export."""
    ranked = data.merge(base[["instance_id", "makespan_hours"]], on="instance_id").sort_values(["makespan_hours", "instance_id"])
    rest_ids = set(events.loc[events.context.eq("rest"), "instance_id"])
    zero = ranked[ranked.penalty_minutes.lt(TOL) & ranked.instance_id.isin(rest_ids)]
    standalone = set(events.loc[events.context.eq("outside"), "instance_id"])
    outside = ranked[ranked.instance_id.isin(standalone)]
    breaks = ranked[ranked.outside_minutes.abs().lt(TOL) & ranked.extra_break_minutes.gt(TOL)]
    if zero.empty or outside.empty or breaks.empty:
        raise ValueError("The three timeline examples require a tie, a separate charge and an extra break.")
    rest = "short_cl2_cu4_Balanced" if "short_cl2_cu4_Balanced" in set(zero.instance_id) else zero.instance_id.iloc[0]
    extra = "short_cl2_cu5_Balanced" if "short_cl2_cu5_Balanced" in set(breaks.instance_id) else breaks.instance_id.iloc[0]
    return [(rest, "rest_overlap", "Charging within daily rests"),
            (outside.instance_id.iloc[0], "early_charge", "Charging outside breaks and rests"),
            (extra, "extra_breaks", "Charging within additional breaks")]


def generate(base, out):
    data, events, records, provenance = analyze(base)
    stats = charging_summary(events)
    summary = penalty_summary(data)
    data.to_csv(out / "tables/penalty_parts.csv", index=False)
    events.to_csv(out / "tables/charging_events.csv", index=False)
    stats.to_csv(out / "tables/charge_split.csv", index=False)
    summary.to_csv(out / "tables/penalty_summary.csv", index=False)
    write_penalty_table(summary, out / "tables")
    examples = select_examples(base, data, events)
    audit = dict(details_sha256=sha(DETAILS), code_sha256=sha(Path(__file__)), base_n=len(data),
                 charging_stops=len(events), physical_charging_minutes=events.physical_minutes.sum(),
                 penalty_minutes=data.penalty_minutes.sum(), outside_minutes=data.outside_minutes.sum(),
                 extra_break_minutes=data.extra_break_minutes.sum(),
                 categories=data.category.value_counts().to_dict(), provenance=provenance, examples=examples,
                 checks=["Paired duration decomposition reconciles for all 43 instances.",
                         "Chronological battery balance and stop energy reconcile on minimum-time paths.",
                         "Charging overlays lie within the stated break/rest plus additional-time window.",
                         "Every detail record matches its summary row and source job."],
                 conventions=["Pooled energy and stop shares, not equal-weight instance shares.",
                              "Charging left-aligned within breaks and rests for display; within-interruption timing is not uniquely observed.",
                              "Diesel proxy charge actions omitted from timeline.",
                              "No optimality or inevitability claim is inferred from the decomposition."])
    (out / "operations_audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(stats[stats.route_class.eq("all")].round(3).to_string(index=False))
    print("Penalty minutes:", audit["penalty_minutes"], "from uncovered charging:", audit["outside_minutes"],
          "from additional breaks:", audit["extra_break_minutes"])
