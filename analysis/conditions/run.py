"""Sensitivity plots and preparation of matched result tables."""
import math
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from analysis.common.paper_results import OUTPUT
from analysis.common.schedules import load_details
from analysis.conditions.data import BASE, CLASSES, NAMES, PARAMETERS, load_pairs, matched_slices, summarize
from analysis.conditions.plot_helpers import COLORS, INK, clean, class_statistics
from analysis.conditions.overnight import generate as generate_overnight
from analysis.conditions.operations import generate as generate_operations
OUT = OUTPUT / "conditions"
TABLE = OUT / "tables"
KEYS = ["battery", "power", "spacing", "consumption"]
UNITS = ["kWh", "kW", "km", "kWh/km"]


def shared_limit(stats):
    return max(1, math.ceil(1.08 * max(stats.q75.max(), stats.mean_gap_pct.max())))


def draw_sensitivity(ax, parameter, stats, cohort, index, ymax):
    selected = stats[stats.parameter.eq(parameter)]
    levels = sorted(selected.level.unique())
    present = [route for route in CLASSES if cohort["route_classes"][route] > 0]
    ticks = np.arange(len(levels))
    handles = []
    for route, color in zip(CLASSES, COLORS):
        n = cohort["route_classes"][route]
        if n == 0:
            handles.append(Line2D([], [], color="#ADB5BA", marker="x", ls="",
                                  label=f"{NAMES[route]}: no matched data", markersize=5))
            continue
        values = selected[selected.route_class.eq(route)].sort_values("level")
        assert list(values.level) == levels and values.n.eq(n).all()
        means, q25, q75 = values.mean_gap_pct.to_numpy(), values.q25.to_numpy(), values.q75.to_numpy()
        width = .70 / len(present)
        x = ticks + (present.index(route) - (len(present) - 1) / 2) * width
        ax.bar(x, means, width=width * .90, color=color, alpha=.86,
               edgecolor=color, linewidth=.6, zorder=3)
        # IQR endpoints, not confidence intervals or errors around the mean.
        ax.vlines(x, q25, q75, colors=INK, linewidth=1.05, zorder=4)
        for quantile in (q25, q75):
            ax.hlines(quantile, x - width * .16, x + width * .16, color=INK, linewidth=1.05, zorder=4)
        zero = np.isclose(means, 0, atol=1e-12)
        ax.scatter(x[zero], means[zero], marker="_", s=65, color=color,
                   linewidth=2.2, zorder=5, clip_on=False)
        handles.append(Patch(facecolor=color, alpha=.86, label=NAMES[route]))
    ax.set_xticks(ticks, [f"{v:g}" + ("*" if v == BASE[index] else "")
                          for v in levels])
    for tick, level in zip(ax.get_xticklabels(), levels):
        tick.set_fontweight("bold" if level == BASE[index] else "normal")
    ax.set_xlim(-.6, len(levels) - .15)
    ax.set_ylabel("Electric minus diesel (%)")
    ax.set_ylim(0, ymax)
    ax.set_yticks(np.arange(0, ymax + .1, max(1, math.ceil(ymax / 5))))
    clean(ax)
    # Use the tick-label transform so the unit follows the same baseline and padding.
    tick_label = ax.get_xticklabels()[-1]
    ax.text(ax.get_xlim()[1], 0, UNITS[index], transform=tick_label.get_transform(),
            ha="right", va=tick_label.get_va(), fontsize=tick_label.get_fontsize(),
            color=tick_label.get_color())
    ax.legend(handles=handles, loc="upper right" if index < 2 else "upper left",
              frameon=False, fontsize=9.5, handlelength=1.6, labelspacing=.35, borderaxespad=.5)


def write_base_table(summary, folder):
    lines = [r"\begin{table}[htbp]", r"\centering",
             r"\caption{Base-case route-time comparison of partial-charging electric schedules with the diesel reference.}",
             r"\label{tab:conditions_base}", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\begin{tabular}{@{}lrrrrrr@{}}", r"\toprule",
             r"Route class & $n$ & \multicolumn{2}{c}{Mean route time (h)} & \multicolumn{2}{c}{Penalty (\%)} & Mean extra time \\",
             r"\cmidrule(lr){3-4}\cmidrule(lr){5-6}",
             r" & & Diesel & Electric & Mean & P90 & (min) \\", r"\midrule"]
    for row in summary.itertuples():
        cells = [NAMES[row.route_class], str(row.n), f"{row.diesel_hours:.2f}",
                 f"{row.electric_hours:.2f}", f"{row.mean_gap_pct:.2f}",
                 f"{row.p90_gap_pct:.2f}", f"{row.mean_gap_minutes:.1f}"]
        if row.route_class == "all":
            lines.append(r"\midrule")
            cells = [r"\textbf{" + cell + "}" for cell in cells]
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\par\smallskip",
              r"\begin{minipage}{\linewidth}\footnotesize",
              r"Each instance receives equal weight. Percentage penalties are calculated as $100(T_i^{\mathrm{EV}}-T_i^{\mathrm{D}})/T_i^{\mathrm{D}}$ before averaging. Extra time is electric minus diesel duration.",
              r"P90 denotes the empirical 90th percentile of instance-level percentage penalties, using linear interpolation.",
              r"\end{minipage}", r"\end{table}", ""]
    (folder / "base_case.tex").write_text("\n".join(lines), encoding="utf-8")


def write_sensitivity_table(overall, folder):
    labels = ["Battery capacity", "Charging power", "Station spacing", "Consumption"]
    lines = [r"\begin{table}[htbp]\centering",
             r"\caption{Sensitivity results across all 43 routes. Mean penalties are relative to diesel. Bold levels indicate the base case.}",
             r"\label{tab:sensitivity_summary}", r"\small",
             r"\begin{tabular}{@{}llrrr@{}}\toprule",
             r"Parameter & Level & Mean penalty (\%) & Mean extra time (min) & Ties with diesel \\",
             r"\midrule"]
    for index, (key, label, unit, base) in enumerate(zip(PARAMETERS, labels, UNITS, BASE)):
        if index:
            lines.append(r"\addlinespace")
        rows = overall.loc[overall.parameter.eq(key)].sort_values("level")
        for j, row in enumerate(rows.itertuples()):
            name = f"{label} ({unit})" if j == 0 else ""
            level = f"{row.level:g}"
            if row.level == base:
                level = rf"\textbf{{{level}}}"
            lines.append(" & ".join([name, level, f"{row.mean_gap_pct:.2f}",
                                     f"{row.mean_gap_minutes:.1f}", str(row.zero_gap)]) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])
    (folder / "sensitivity_summary.tex").write_text("\n".join(lines), encoding="utf-8")


def main():
    TABLE.mkdir(parents=True, exist_ok=True)
    ev, base = load_pairs()
    frames, cohorts, overall = matched_slices(ev)
    overall.to_csv(TABLE / "sensitivity_overall.csv", index=False)
    write_sensitivity_table(overall, TABLE)
    stats = class_statistics(frames)
    summary = pd.DataFrame([dict(route_class=c, **summarize(base if c == "all" else base[base.route_class.eq(c)]))
                            for c in [*CLASSES, "all"]])
    generate_overnight(base, OUT)
    summary.to_csv(TABLE / "base_case.csv", index=False)
    write_base_table(summary, TABLE)
    stats.to_csv(TABLE / "sensitivity.csv", index=False)
    audit = OUT / "audit.json"
    coverage = TABLE / "coverage.json"
    if coverage.is_file():
        import json
        info = json.loads(coverage.read_text(encoding="utf-8"))
        info["sensitivity_y_limits"] = [0, shared_limit(stats)]
        audit.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    base.to_csv(TABLE / "base_pairs.csv", index=False)
    pd.concat([f.assign(varied_parameter=p) for p, f in frames.items()]).to_csv(TABLE / "sensitivity_pairs.csv", index=False)
    pd.DataFrame([dict(parameter=p, instance_id=i) for p, c in cohorts.items() for i in c["instance_ids"]]).to_csv(TABLE / "matched_instances.csv", index=False)
    if load_details():
        generate_operations(base, OUT)


if __name__ == "__main__":
    main()
