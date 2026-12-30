"""Render the matched sensitivity statistics on a common vertical scale."""
import pandas as pd
import matplotlib.pyplot as plt
from analysis.conditions.data import PARAMETERS
from analysis.conditions.run import KEYS, shared_limit, draw_sensitivity
from analysis.paper_figures.paths import FIGURES, TABLES

stats = pd.read_csv(TABLES / "conditions/tables/sensitivity.csv")
limits = shared_limit(stats)
folder = FIGURES / "conditions"
plt.rcParams.update({"font.family": "DejaVu Serif", "font.size": 10, "text.color": "#24333A",
                     "axes.labelcolor": "#24333A", "xtick.color": "#24333A", "ytick.color": "#24333A",
                     "axes.edgecolor": "#86939A", "axes.linewidth": .65, "pdf.fonttype": 42})
for i, (parameter, name) in enumerate(zip(PARAMETERS, KEYS)):
    counts = stats.loc[stats.parameter.eq(parameter)].groupby("route_class").n.first()
    fig, ax = plt.subplots(figsize=(4.25, 3.5))
    draw_sensitivity(ax, parameter, stats, {"route_classes": counts}, i, limits)
    fig.subplots_adjust(left=.17, right=.98, bottom=.15, top=.98)
    fig.savefig(folder / (name + ".pdf"), bbox_inches="tight", pad_inches=.03)
    plt.close(fig)
