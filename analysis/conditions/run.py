"""Current paper figures: base comparison and class-specific sensitivity bars.

Run: python -m analysis.conditions.run
Base, sensitivity and operational panels, tables and Overleaf snippets.
"""
import json
import math
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np
import pandas as pd

from analysis.common.paper_results import OUTPUT as ANALYSIS_OUTPUT, input_audit, load_summary
from analysis.common.schedules import load_details
from analysis.conditions.operations import generate as generate_operations
from analysis.conditions.overnight import generate as generate_overnight
from analysis.conditions.data import (
    ROOT, SOURCE, MEMBERS, BASE, PARAMETERS, CLASSES, NAMES, sha,
    load_pairs, matched_slices, summarize,
)
from analysis.conditions.plot_helpers import COLORS, INK, clean, draw_base, class_statistics

OUT = ANALYSIS_OUTPUT / "conditions"
FIG = OUT / "figures"
TABLE = OUT / "tables"
LATEX = OUT / "latex"
PREVIEW = OUT / "previews"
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


def save_panel(fig, name):
    fig.savefig(FIG / f"{name}.pdf", facecolor="white", bbox_inches="tight", pad_inches=.03)
    fig.savefig(FIG / f"{name}.png", dpi=220, facecolor="white", bbox_inches="tight", pad_inches=.03)
    plt.close(fig)


def write_latex(summary, cohorts, has_overnight=False):
    def panel(file, caption, label):
        return [r"    \begin{subfigure}[t]{0.49\linewidth}", r"        \centering",
                f"        \\includegraphics[width=\\linewidth]{{figures/conditions/{file}.pdf}}",
                f"        \\caption{{{caption}}}", f"        \\label{{{label}}}", r"    \end{subfigure}"]

    base = [r"\begin{figure}[htbp]", r"    \centering"]
    base += panel("time_penalty", "Relative time penalty", "fig:conditions_base_relative")
    base[-1] += r"\hfill"
    base += panel("extra_time", "Additional route time", "fig:conditions_base_additional")
    base += [r"    \caption{Base-case route-time penalties of partial-charging electric schedules relative to diesel.",
             "    Dots show individual instances; diamonds and adjacent values show class means. Boxes span the interquartile",
             "    range, with the median shown inside. Whiskers extend to the most extreme observations",
             "    within 1.5 interquartile ranges; all observations are shown.}",
             r"    \label{fig:conditions_base}", r"\end{figure}", ""]
    (LATEX / "base_comparison.tex").write_text("\n".join(base), encoding="utf-8")

    sensitivity = [r"\begin{figure}[htbp]", r"    \centering"]
    for i, key in enumerate(KEYS):
        sensitivity += panel(key, "", f"fig:conditions_{key}")
        if i % 2 == 0:
            sensitivity[-1] += r"\hfill"
        elif i == 1:
            sensitivity += ["", r"    \medskip", ""]
    missing = cohorts["battery_kwh"]["unavailable_levels"]
    missing_text = (" Battery capacities of " + ", ".join(f"{x:g}" for x in missing) +
                    "~kWh are unavailable and omitted.") if missing else ""
    sensitivity += [r"    \caption{One-at-a-time sensitivity of the electric--diesel route-time penalty,",
                    "    separated by route class. Panels (a)--(d) vary battery capacity, charging power,",
                    "    station spacing, and energy consumption, respectively. Bold values marked with an asterisk denote the base setting.",
                    "    All parameters other than the one shown remain at base values. Bars show class means;",
                    "    whiskers span the 25th to 75th percentiles, describing variation across instances,",
                    "    not confidence intervals. All panels use the same instances at every setting." + missing_text,
                    "    All four panels use the same vertical scale.}", r"    \label{fig:conditions_sensitivity}",
                    r"\end{figure}", ""]
    (LATEX / "sensitivities.tex").write_text("\n".join(sensitivity), encoding="utf-8")

    table = [r"\begin{table}[htbp]", r"\centering",
             r"\caption{Base-case route-time comparison of partial-charging electric schedules with the diesel reference.}",
             r"\label{tab:conditions_base}", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\begin{tabular}{@{}lrrrrrr@{}}", r"\toprule",
             r"Route class & $n$ & \multicolumn{2}{c}{Mean route time (h)} & \multicolumn{2}{c}{Penalty (\%)} & Mean extra time \\",
             r"\cmidrule(lr){3-4}\cmidrule(lr){5-6}",
             r" & & Diesel & Electric & Mean & P90 & (min) \\", r"\midrule"]
    for row in summary.itertuples():
        cells = [NAMES[row.route_class], str(row.n), f"{row.diesel_hours:.2f}", f"{row.electric_hours:.2f}",
                 f"{row.mean_gap_pct:.2f}", f"{row.p90_gap_pct:.2f}", f"{row.mean_gap_minutes:.1f}"]
        if row.route_class == "all":
            table.append(r"\midrule")
            cells = [r"\textbf{" + value + "}" for value in cells]
        table.append(" & ".join(cells) + r" \\")
    table += [r"\bottomrule", r"\end{tabular}", r"\par\smallskip", r"\begin{minipage}{\linewidth}\footnotesize",
              r"Each instance receives equal weight. Percentage penalties are calculated as $100(T_i^{\mathrm{EV}}-T_i^{\mathrm{D}})/T_i^{\mathrm{D}}$ before averaging. Extra time is electric minus diesel duration.",
              r"P90 denotes the empirical 90th percentile of instance-level percentage penalties, using linear interpolation.",
              r"\end{minipage}", r"\end{table}", ""]
    (TABLE / "base_case.tex").write_text("\n".join(table), encoding="utf-8")
    (LATEX / "packages.tex").write_text("\n".join(r"\usepackage{" + p + "}" for p in
        ["graphicx", "subcaption", "booktabs", "comment"]) +
        "\n" + r"\captionsetup[figure]{skip=4pt}" +
        "\n" + r"\captionsetup[subfigure]{skip=2pt}" + "\n", encoding="utf-8")
    (LATEX / "preview.tex").write_text("\n".join([
        r"\documentclass{article}", r"\usepackage[a4paper,margin=20mm]{geometry}", r"\input{packages}",
        r"\begin{document}",
        r"\input{base_comparison}", r"\input{sensitivities}",
        *([r"\clearpage\input{overnight_charging}"] if has_overnight else []),
        *([r"\clearpage\input{tables/conditions/penalty_summary}",
           r"\clearpage\input{charge_split}", r"\clearpage\input{operations}"] if load_details() else []),
        r"\end{document}", ""]), encoding="utf-8")
    (LATEX / "backup_preview.tex").write_text("\n".join([
        r"\documentclass{article}", r"\usepackage[a4paper,margin=20mm]{geometry}", r"\input{packages}",
        r"\begin{document}", r"\input{tables/conditions/base_case}",
        *([r"\clearpage\input{tables/conditions/overnight_summary}"] if has_overnight else []),
        *([r"\clearpage\input{penalty_parts}"] if load_details() else []),
        r"\end{document}", ""]), encoding="utf-8")


def main():
    for folder in (FIG, TABLE, LATEX, PREVIEW):
        folder.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "serif", "font.serif": ["DejaVu Serif"], "font.size": 10,
                         "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
                         "axes.edgecolor": "#86939A", "axes.linewidth": .65, "pdf.fonttype": 42})
    ev, base = load_pairs()
    frames, cohorts, _ = matched_slices(ev)
    stats = class_statistics(frames)
    ymax = shared_limit(stats)
    for field, key in [("gap_pct", "time_penalty"), ("gap_minutes", "extra_time")]:
        fig, ax = plt.subplots(figsize=(4.25, 3.5))
        draw_base(ax, base, field)
        fig.subplots_adjust(left=.18, right=.98, bottom=.14, top=.98)
        save_panel(fig, key)
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.7))
    for ax, field in zip(axes, ["gap_pct", "gap_minutes"]):
        draw_base(ax, base, field)
    fig.subplots_adjust(left=.08, right=.99, bottom=.19, top=.98, wspace=.34)
    for x, label in [(.29, "(a) Relative time penalty"), (.79, "(b) Additional route time")]:
        fig.text(x, .015, label, ha="center", fontsize=11)
    fig.savefig(PREVIEW / "base_comparison.png", dpi=190, facecolor="white")
    fig.savefig(PREVIEW / "base_comparison.pdf", facecolor="white")
    plt.close(fig)
    for i, (parameter, key) in enumerate(zip(PARAMETERS, KEYS)):
        fig, ax = plt.subplots(figsize=(4.25, 3.5))
        draw_sensitivity(ax, parameter, stats, cohorts[parameter], i, ymax)
        fig.subplots_adjust(left=.17, right=.98, bottom=.15, top=.98)
        save_panel(fig, key)
    fig, axes = plt.subplots(2, 2, figsize=(8.5, 6.5))
    for i, (ax, parameter) in enumerate(zip(axes.flat, PARAMETERS)):
        draw_sensitivity(ax, parameter, stats, cohorts[parameter], i, ymax)
        ax.text(.5, -.23, f"({chr(97+i)})", ha="center", va="top", transform=ax.transAxes, fontsize=11)
    fig.subplots_adjust(left=.08, right=.99, bottom=.12, top=.99, hspace=.43, wspace=.30)
    fig.savefig(PREVIEW / "sensitivities.png", dpi=190, facecolor="white")
    fig.savefig(PREVIEW / "sensitivities.pdf", facecolor="white")
    plt.close(fig)
    summary = pd.DataFrame([dict(route_class=c, **summarize(base if c == "all" else base[base.route_class.eq(c)]))
                            for c in [*CLASSES, "all"]])
    has_overnight = generate_overnight(base, OUT)
    write_latex(summary, cohorts, has_overnight)
    summary.to_csv(TABLE / "base_case.csv", index=False)
    stats.to_csv(TABLE / "sensitivity.csv", index=False)
    base.to_csv(TABLE / "base_pairs.csv", index=False)
    pd.concat([f.assign(varied_parameter=p) for p, f in frames.items()]).to_csv(TABLE / "sensitivity_pairs.csv", index=False)
    pd.DataFrame([dict(parameter=p, instance_id=i) for p, c in cohorts.items() for i in c["instance_ids"]]).to_csv(TABLE / "matched_instances.csv", index=False)
    detail_figures = []
    if load_details():
        generate_operations(base, OUT)
        detail_figures = ["penalty_parts", "charge_split", "rest_overlap", "early_charge", "extra_breaks", "operations"]
    audit = dict(input_audit(load_summary()),
                 code_sha256={str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__), Path(__file__).with_name("data.py"), Path(__file__).with_name("plot_helpers.py"), Path(__file__).with_name("operations.py"), Path(__file__).with_name("overnight.py"), ROOT / "analysis/common/schedules.py", ROOT / "analysis/common/paper_results.py"]},
                 base_n=43, cohorts=cohorts,
                 sensitivity_y_limits=[0, ymax], statistics="Equal-weight class means and empirical IQR; not confidence intervals.",
                 generated_figures=["time_penalty", "extra_time", *KEYS, *detail_figures, *(["overnight_charging"] if has_overnight else [])])
    (OUT / "audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    with zipfile.ZipFile(OUT / "conditions.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in audit["generated_figures"]:
            path = FIG / f"{name}.pdf"
            archive.write(path, "figures/conditions/" + path.name)
        for name in ["base_comparison", "sensitivities", "packages", "preview", "backup_preview", *(["penalty_parts", "charge_split", "operations"] if detail_figures else []), *(["overnight_charging"] if has_overnight else [])]:
            path = LATEX / f"{name}.tex"
            archive.write(path, path.name)
        archive.write(TABLE / "base_case.tex", "tables/conditions/base_case.tex")
        if detail_figures:
            archive.write(TABLE / "penalty_summary.tex", "tables/conditions/penalty_summary.tex")
        if has_overnight:
            archive.write(TABLE / "overnight_summary.tex", "tables/conditions/overnight_summary.tex")
    print(f"Saved {len(audit['generated_figures'])} panels; all sensitivity axes span 0--{ymax}%.")
    print("Overleaf bundle:", OUT / "conditions.zip")


if __name__ == "__main__":
    main()
