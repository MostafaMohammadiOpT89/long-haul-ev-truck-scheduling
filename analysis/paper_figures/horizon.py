"""Render the overlap-policy sweep using the same instances at every horizon."""
import pandas as pd
import matplotlib.pyplot as plt
from analysis.paper_figures.paths import ROOT, FIGURES, TABLES, DETAILS, TABLES, DETAILS
from analysis.simple_rules.run import draw_horizons

pairs = pd.read_csv(TABLES / "simple_rules/tables/paired_routes.csv")
selected = pairs[pairs.charging_policy.eq("overlap") & pairs.valid]
sweep = selected.pivot(index="instance_id", columns=["t_sync_hours", "charging_policy"], values="gap").dropna()
with plt.rc_context({"font.family":"serif", "font.serif":["Times New Roman","Liberation Serif","DejaVu Serif"],
                     "mathtext.fontset":"stix", "font.size":9.5,"text.color":"#24333A","axes.labelcolor":"#24333A",
                     "axes.edgecolor":"#8A979D","axes.linewidth":.65,"xtick.color":"#24333A","ytick.color":"#24333A",
                     "xtick.labelsize":8.1,"ytick.labelsize":8.5,"pdf.fonttype":42}):
    draw_horizons(sweep, FIGURES / "simple_rules/sync_horizon.pdf")
