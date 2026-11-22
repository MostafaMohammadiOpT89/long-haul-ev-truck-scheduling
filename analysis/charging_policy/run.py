"""Refresh the base-case Section 5.2 figures: python -m analysis.charging_policy.run"""
import json

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, StrMethodFormatter
import numpy as np
import pandas as pd
from zipfile import ZipFile, ZIP_DEFLATED
from analysis.common.paper_results import OUTPUT, load_summary, input_audit
from analysis.common.schedules import load_details

from analysis.conditions.data import BASE, CLASSES, MEMBERS, NAMES, at_base
from analysis.conditions.plot_helpers import COLORS, INK, swarm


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


def save(fig, stem):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{stem}.pdf", bbox_inches="tight", pad_inches=0.055)
    fig.savefig(OUT / f"{stem}.png", dpi=200, bbox_inches="tight", pad_inches=0.055)
    plt.close(fig)


def paired_figure(pairs, fields=("percent", "minutes"), stem="paired_route_time"):
    fig, axes = plt.subplots(1, len(fields), sharey=True,
                             figsize=(7.2 if len(fields) == 2 else 6.1, 2.55))
    fig.subplots_adjust(left=.105, right=.99, bottom=.19, top=.82, wspace=.14)
    labels = [NAMES[category] for category in CLASSES]
    for ax, field in zip(np.atleast_1d(axes), fields):
        xlabel = ("Full minus partial (% of full route time)" if field == "percent"
                  else "Full minus partial (min)")
        low = min(0, pairs[field].min())
        high = max(0, pairs[field].max())
        span = high - low or 1
        ax.set_xlim(low - .035 * span, high + .065 * span)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.set_xlabel(xlabel)
        ax.set_ylim(-.62, 2.53)
        ax.set_yticks([2, 1, 0], labels)
        ax.grid(axis="x", color=GRID, linewidth=.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "left", "right"]].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=4)
        for i, category in enumerate(CLASSES):
            x = pairs.loc[pairs.route_class.eq(category), field].sort_index().to_numpy()
            if not len(x):
                continue
            y = 2 - i
            ax.scatter(x, y + 1.75 * swarm(x, .03 * span), s=19, facecolor=COLORS[i],
                       edgecolor="white", linewidth=.4, zorder=3)
            mean = x.mean()
            mean_y = y - .37
            ax.scatter(mean, mean_y, s=26, marker="D", facecolor="white",
                       edgecolor=INK, linewidth=.9, zorder=4)
            label = f"{mean:.1f} min" if field == "minutes" else f"{mean:.2f}%"
            near_right = mean > high - .20 * span
            ax.annotate(label, (mean, mean_y), xytext=(-6 if near_right else 6, 0),
                        textcoords="offset points", ha="right" if near_right else "left",
                        va="center", fontsize=8, color=INK, zorder=5)
    handles = [Line2D([], [], linestyle="none", marker="o", color="#68777D", markersize=5),
               Line2D([], [], linestyle="none", marker="D", markerfacecolor="white",
                      markeredgecolor=INK, markersize=5)]
    fig.legend(handles, ["Instance", "Route-class mean"],
               loc="upper center", ncol=2, frameon=False)
    save(fig, stem)


def draw_energy(ax, result, policy):
    capacity, _, _, consumption = BASE
    km, soc = 0.0, capacity
    driving, charging = [], []
    for event in result["activity_timeline"]:
        if event["type"] == "drive":
            distance = event["distance_km"]
            after = soc - distance * consumption
            driving.append([(km, soc), (km + distance, after)])
            km, soc = km + distance, after
        elif event["type"] == "charge":
            if abs(soc - event["arrival_soc_min_kWh"]) > TOL:
                raise ValueError("Arrival state of charge differs from energy balance.")
            after = soc + event["energy_charged_min_kWh"]
            if abs(after - event["departure_soc_min_kWh"]) > TOL:
                raise ValueError("Departure state of charge differs from energy balance.")
            if policy == "Full" and abs(after - capacity) > TOL:
                raise ValueError("Full-charging departure is below battery capacity.")
            charging.append([(km, soc), (km, after)])
            soc = after
        if not -TOL <= soc <= capacity + TOL:
            raise ValueError("Reconstructed battery energy is out of bounds.")
    if abs(soc - result["final_battery_energy_min_kWh"]) > TOL:
        raise ValueError("Reconstructed terminal battery energy differs from the saved schedule.")
    ax.add_collection(LineCollection(driving, colors="#798891", linewidths=.9))
    ax.add_collection(LineCollection(charging, colors=TEAL, linewidths=1.5))
    ax.set(xlim=(-.015 * km, 1.018 * km), ylim=(-.035 * capacity, 1.05 * capacity),
           yticks=[0, capacity / 2, capacity])
    ax.grid(axis="y", color=GRID, linewidth=.55)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_title(f"{policy} charging", loc="left", fontsize=10, pad=4)
    return km


def battery_figure(row, schedules):
    fig, (full, partial) = plt.subplots(2, 1, sharex=True, figsize=(5.0, 3.05))
    fig.subplots_adjust(left=.13, right=.99, bottom=.16, top=.90, hspace=.42)
    full_km = draw_energy(full, schedules[row.model_run_id_full], "Full")
    partial_km = draw_energy(partial, schedules[row.model_run_id_partial], "Partial")
    if abs(full_km - partial_km) > TOL:
        raise ValueError(f"Routes differ in length for {row.name}")
    fig.legend(handles=[Line2D([], [], color="#798891", linewidth=1.1, label="Driving"),
                        Line2D([], [], marker="|", markersize=9, markeredgewidth=1.6,
                               linestyle="none", color=TEAL, label="Charging")],
               loc="upper right", bbox_to_anchor=(1, 1.025), ncol=2,
               frameon=False, fontsize=8.5, handlelength=1.1, columnspacing=1.3)
    partial.set_xlabel("Distance from origin (km)")
    partial.xaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10], integer=True))
    partial.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    fig.text(.008, .53, "Battery energy (kWh)", va="center", rotation=90)
    save(fig, "battery_profiles")


def breakdown_figure(components):
    fig, ax = plt.subplots(figsize=(4.8, 2.25))
    fig.subplots_adjust(left=.29, right=.99, bottom=.22, top=.99)
    parts = [("Charging outside\nbreaks and rests", "charge"),
             ("Breaks", "break")]
    for label, key in [("Station visit overhead", "station"), ("Daily rests", "rest"), ("Customer service", "customer"), ("Driving", "drive")]:
        if abs(components[key]) > TOL:
            parts.append((label, key))
    parts.append(("Total route time", "minutes"))
    values = [components[key] for _, key in parts]
    y = np.arange(len(parts))[::-1]
    ax.axvline(0, color="#7E898D", linewidth=.8, zorder=1)
    ax.barh(y, values, height=.46,
            color=["#A395B7" if k == "station" else TEAL if k == "charge" else
                   INK if k == "minutes" else "#B77E48" for _, k in parts], zorder=2)
    width = max(max(values), 0) - min(min(values), 0) or 1
    ax.set_xlim(min(min(values), 0) - .18 * width, max(max(values), 0) + .21 * width)
    for yy, x in zip(y, values):
        inside = x < -.24 * width
        offset = 3 if inside or x >= 0 else -3
        ax.annotate(f"{x:+.1f}", (x, yy), xytext=(offset, 0), color="white" if inside else INK,
                    textcoords="offset points", ha="left" if offset > 0 else "right", va="center", fontsize=8.4)
    ax.axhline(.5, color=GRID, linewidth=.7)
    ax.set_yticks(y, [label for label, _ in parts])
    ax.xaxis.set_major_locator(MaxNLocator(nbins=4))
    ax.set_xlabel("Full minus partial (min)")
    ax.tick_params(axis="y", length=0)
    ax.spines[["top", "left", "right"]].set_visible(False)
    save(fig, "time_breakdown")


def main():
    pairs = base_pairs()
    schedules = load_schedules(pairs) if load_details() else {}
    components = checked_details(pairs, schedules) if schedules else None
    example = pairs.set_index("instance_id").loc[pairs.loc[pairs.minutes.idxmax(), "instance_id"]]
    figures = ["paired_route_time", "paired_route_relative", "paired_route_absolute"]
    with plt.rc_context({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
                         "font.size": 9.5, "text.color": INK, "axes.labelcolor": INK,
                         "axes.edgecolor": "#87959C", "axes.linewidth": .65,
                         "xtick.color": INK, "ytick.color": INK, "xtick.labelsize": 8.6,
                         "ytick.labelsize": 8.6, "pdf.fonttype": 42, "mathtext.fontset": "stix"}):
        paired_figure(pairs)
        paired_figure(pairs, ("percent",), "paired_route_relative")
        paired_figure(pairs, ("minutes",), "paired_route_absolute")
        if schedules:
            battery_figure(example, schedules)
            breakdown_figure(components.loc[example.name])
            figures += ["battery_profiles", "time_breakdown"]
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
    lines = [r"\begin{table}[htbp]\centering", r"\caption{Route-time savings from partial rather than full charging at the base settings. Percentages use full-charging duration as denominator.}",
             r"\label{tab:charging_policy}", r"\begin{tabular}{lrrrr}\toprule",
             r"Route class & $n$ & Mean saving (min) & Mean saving (\%) & P90 (\%) \\", r"\midrule"]
    for r in summary.itertuples():
        lines.append(f"{NAMES[r.route_class]} & {r.n} & {r.mean_saving_minutes:.1f} & {r.mean_saving_pct:.2f} & {r.p90_saving_pct:.2f}" + r" \\")
    lines += [r"\bottomrule\end{tabular}", r"\end{table}"]
    (table_dir / "summary.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    caption = ("Route-time savings from partial rather than full charging, "
               "as a percentage of full-charging duration. "
               "Dots show instances; diamonds and adjacent values show class means.")
    source = OUT.parent / "charging_comparison.tex"
    latex = [r"\begin{figure}[htbp]\centering",
        r"\includegraphics[width=0.88\linewidth]{figures/charging_policy/paired_route_relative.pdf}",
        r"\caption{" + caption + "}", r"\label{fig:charging_comparison}", r"\end{figure}", "",
        r"\begin{comment}", r"\begin{figure}[htbp]\centering",
        r"\includegraphics[width=0.88\linewidth]{figures/charging_policy/paired_route_absolute.pdf}",
        r"\caption{Absolute route-time savings from partial rather than full charging, in minutes.}",
        r"\label{fig:charging_comparison_absolute}\end{figure}", r"\end{comment}", ""]
    if schedules:
        instance = example.name.replace("_", r"\_")
        latex += [r"\begin{figure}[htbp]\centering",
            r"\includegraphics[width=0.70\linewidth]{figures/charging_policy/battery_profiles.pdf}",
            r"\caption{Full and partial charging for \texttt{" + instance + "}, the base-case route with the largest time saving from partial charging (" + f"{example.minutes:.1f}" + "~min). "
            "Battery energy follows the recorded minimum-time paths; vertical segments indicate charging at a fixed route distance. "
            "Driving, customer-service and daily-rest durations are equal for this pair.}",
            r"\label{fig:charging_example}\label{fig:battery_profiles}\end{figure}", "",
            r"\begin{comment}", r"\begin{figure}[htbp]\centering",
            r"\includegraphics[width=0.70\linewidth]{figures/charging_policy/time_breakdown.pdf}",
            r"\caption{Activity contributions to the route-time difference in the charging example. Charging includes only time outside breaks and rests.}",
            r"\label{fig:time_breakdown}\end{figure}", r"\end{comment}", ""]
    source.write_text("\n".join(latex), encoding="utf-8")
    (OUT.parent / "audit.json").write_text(json.dumps(dict(input_audit(load_summary()),
        paired_instances=pairs.instance_id.tolist(), generated_figures=figures,
        validated_schedule_pairs=len(components) if components is not None else 0,
        example_instance=example.name if schedules else None,
        example_saving_minutes=float(example.minutes) if schedules else None), indent=2) + "\n", encoding="utf-8")
    with ZipFile(OUT.parent / "charging_comparison.zip", "w", ZIP_DEFLATED) as bundle:
        bundle.write(source, source.name)
        for name in figures:
            bundle.write(OUT / f"{name}.pdf", f"figures/charging_policy/{name}.pdf")
        bundle.write(table_dir / "summary.tex", "tables/charging_policy/summary.tex")
    print(f"Saved {len(figures)} charging-policy figures and tables.")


if __name__ == "__main__":
    main()
