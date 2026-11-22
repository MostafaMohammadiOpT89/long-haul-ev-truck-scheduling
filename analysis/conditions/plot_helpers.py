"""Shared rendering helpers for the current base and sensitivity figures."""
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator
from analysis.conditions.data import CLASSES, NAMES, summarize
COLORS = ["#247E8B", "#BF783C", "#7967A3"]
INK = "#24333A"

def swarm(values, y_separation):
    """Deterministic offsets keep coincident/nearby observations visible."""
    offsets = np.zeros(len(values))
    candidates = [0.] + [sign * step * .045 for step in range(1, 8) for sign in (1, -1)]
    placed = []
    for index in np.argsort(values, kind="stable"):
        for candidate in candidates:
            if all(abs(values[index] - values[j]) >= y_separation or
                   abs(candidate - offsets[j]) >= .044 for j in placed):
                offsets[index] = candidate
                break
        placed.append(index)
    return offsets


def clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#DEE4E7", linewidth=.65)
    ax.set_axisbelow(True)
    ax.tick_params(length=3, color="#86939A")


def draw_base(ax, base, field):
    peak_row = base.loc[base[field].idxmax()]
    peak = peak_row[field]
    ymax = max(1, 1.15 * peak)
    for i, (route, color) in enumerate(zip(CLASSES, COLORS), 1):
        values = base[base.route_class.eq(route)].sort_values("instance_id")[field].to_numpy()
        ax.boxplot(values, positions=[i], widths=.45, showfliers=False, patch_artist=True,
                   boxprops=dict(facecolor=color, edgecolor=color, alpha=.18),
                   medianprops=dict(color=color, linewidth=1.6),
                   whiskerprops=dict(color=color), capprops=dict(color=color))
        ax.scatter(i + swarm(values, ymax * .029), values, color=color, s=25,
                   edgecolor="white", linewidth=.5, zorder=4)
        ax.scatter(i, values.mean(), marker="D", s=43, facecolor="white", edgecolor=INK, zorder=5)
        mean_label = f"{values.mean():.2f}%" if field == "gap_pct" else f"{values.mean():.1f} min"
        ax.annotate(mean_label, (i, values.mean()), xytext=(-9 if i == 3 else 9, 0),
                    textcoords="offset points", ha="right" if i == 3 else "left",
                    va="center", fontsize=9, color=INK, zorder=6,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=.88, pad=1))
    ax.set_xticks([1, 2, 3], [NAMES[c] for c in CLASSES])
    ax.set_xlim(.5, 3.5)
    ax.set_ylim(-ymax * .035, ymax)
    ax.set_ylabel("Electric minus diesel (%)" if field == "gap_pct" else "Electric minus diesel (minutes)")
    ax.yaxis.set_major_locator(MaxNLocator(nbins=7, integer=field == "gap_minutes"))
    peak_class = CLASSES.index(peak_row.route_class)
    x = peak_class + 1
    ax.annotate(f"{peak:.2f}%" if field == "gap_pct" else f"{peak:.0f} min",
                xy=(x, peak), xytext=(-14 if x == 3 else 14, 0), textcoords="offset points",
                ha="right" if x == 3 else "left", va="center", fontsize=9, color=COLORS[peak_class])
    clean(ax)


def class_statistics(frames):
    rows = []
    for parameter, frame in frames.items():
        for (route, level), group in frame.groupby(["route_class", parameter]):
            rows.append(dict(parameter=parameter, route_class=route, level=level,
                             **summarize(group), q25=group.gap_pct.quantile(.25),
                             q75=group.gap_pct.quantile(.75)))
    return pd.DataFrame(rows)
