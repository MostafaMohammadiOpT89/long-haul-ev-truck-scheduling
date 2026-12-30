"""Sensitivity plots and preparation of matched result tables."""
import math
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from analysis.common.paper_results import OUTPUT
from analysis.common.schedules import load_details
from analysis.conditions.data import BASE, CLASSES, NAMES, load_pairs, matched_slices, summarize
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


def main():
    TABLE.mkdir(parents=True, exist_ok=True)
    ev, base = load_pairs()
    frames, cohorts, overall = matched_slices(ev)
    overall.to_csv(TABLE / "sensitivity_overall.csv", index=False)
    stats = class_statistics(frames)
    summary = pd.DataFrame([dict(route_class=c, **summarize(base if c == "all" else base[base.route_class.eq(c)]))
                            for c in [*CLASSES, "all"]])
    generate_overnight(base, OUT)
    summary.to_csv(TABLE / "base_case.csv", index=False)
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
