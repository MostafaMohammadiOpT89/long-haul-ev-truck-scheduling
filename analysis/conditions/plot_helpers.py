"""Shared rendering helpers for the current base and sensitivity figures."""
import pandas as pd
from analysis.conditions.data import summarize
COLORS = ["#007A78", "#E5A34C", "#A195B8"]
INK = "#24333A"

def clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#DEE4E7", linewidth=.65)
    ax.set_axisbelow(True)
    ax.tick_params(length=3, color="#86939A")


def class_statistics(frames):
    rows = []
    for parameter, frame in frames.items():
        for (route, level), group in frame.groupby(["route_class", parameter]):
            rows.append(dict(parameter=parameter, route_class=route, level=level,
                             **summarize(group), q25=group.gap_pct.quantile(.25),
                             q75=group.gap_pct.quantile(.75)))
    return pd.DataFrame(rows)
