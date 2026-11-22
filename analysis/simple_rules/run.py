"""Regenerate the Section 5.3 paper figures: python -m analysis.simple_rules.run"""
from pathlib import Path
import json
from zipfile import ZIP_DEFLATED, ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

from analysis.conditions.data import BASE, CLASSES, MEMBERS, NAMES, SOURCE, at_base
from analysis.conditions.plot_helpers import INK
from analysis.common.paper_results import OUTPUT, load_summary, input_audit


OUT = OUTPUT / "simple_rules"
FIG = OUT / "figures"
BASE_HOURS = 1.0
POLICIES = ["full", "overlap"]
LABEL = {"full": "Full-charge heuristic", "overlap": "Driver-inspired heuristic"}
COLOR = {"full": "#B06C32", "overlap": "#197F85"}
MARKER = {"full": "D", "overlap": "o"}
GRID = "#DFE5E7"


def matched_results():
    members = MEMBERS.read_text().splitlines()
    if len(set(members)) != len(members):
        raise ValueError("Duplicate instance in the paper membership list.")
    raw = at_base(load_summary())
    raw = raw[raw.instance_id.isin(members) & raw.vehicle_type.eq("electric")
              & raw.synchronization_enabled.eq(True) & raw.record_status.eq("record_available")]
    reference = raw[raw.policy.eq("partial_labeling") & raw.charging_policy.eq("partial")]
    driver = raw[raw.policy.eq("driver_heuristic") & raw.charging_policy.isin(POLICIES)].copy()
    if driver.result_conflict.any() or reference.result_conflict.any():
        raise ValueError("Resolve conflicting model runs before comparing route times.")
    if driver.t_sync_hours.isna().any():
        raise ValueError("Missing synchronization horizon in a heuristic run.")
    if driver.duplicated(["instance_id", "t_sync_hours", "charging_policy"]).any():
        raise ValueError("Several heuristic configurations match the same route and horizon.")
    keys = ["instance_id"]
    reference = reference[reference.feasible_reported.eq(True) & reference.makespan_hours.gt(0)
                          & ~reference.schedule_valid_reported.eq(False)]
    reference = reference[keys + ["makespan_hours"]].rename(columns={"makespan_hours": "reference_hours"})
    driver = driver.merge(reference, on=keys, how="left", validate="many_to_one")
    driver["valid"] = driver.feasible_reported.eq(True) & driver.schedule_valid_reported.eq(True)
    if (driver.valid & ~driver.makespan_hours.gt(0)).any():
        raise ValueError("A validated schedule has no positive route duration.")
    valid = driver.valid & driver.reference_hours.gt(0)
    driver["gap"] = (100 * (driver.makespan_hours / driver.reference_hours - 1)).where(valid)
    driver.loc[driver.gap.abs().lt(1e-8), "gap"] = 0
    hours = sorted(driver.t_sync_hours.unique())
    if BASE_HOURS not in hours:
        raise ValueError("The manuscript's one-hour base case is unavailable.")
    # Only supplied policy/horizon combinations belong in the matrix. Creating
    # a full cross-product would invent missing full-charge horizon runs.
    columns = pd.MultiIndex.from_tuples(sorted(set(zip(driver.t_sync_hours, driver.charging_policy))),
                                       names=["t_sync_hours", "charging_policy"])
    wide = driver.pivot(index="instance_id", columns=["t_sync_hours", "charging_policy"], values="gap")
    wide = wide.reindex(index=members, columns=columns)
    base = driver.loc[driver.t_sync_hours.eq(BASE_HOURS) & valid]
    headline = base.pivot(index=keys, columns="charging_policy", values="gap")
    headline = headline.reindex(columns=POLICIES).dropna()
    sweep = wide.dropna()
    if headline.empty or len(sweep) < 2:
        raise ValueError("The box plot needs matched policies and the IQR bands need at least two matched routes.")
    if set(headline.index) != set(members):
        raise ValueError("Incomplete base-case heuristic pairs.")
    if driver.loc[valid, "gap"].lt(-1e-7).any():
        raise ValueError("Heuristic beats the partial-charging reference; investigate.")
    return headline, sweep, driver, members


def export(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    for extension in ("pdf", "png"):
        fig.savefig(FIG / f"{name}.{extension}", dpi=210, bbox_inches="tight", pad_inches=.055)
    plt.close(fig)


def draw_premiums(headline):
    low = min(0, headline.min().min())
    high = max(0, headline.max().max())
    margin = .035 * (high - low or 1)
    for policy in POLICIES:
        values = headline[policy]
        color = COLOR[policy]
        groups = [("All routes", values)]
        for key in CLASSES:
            groups.append((NAMES[key], values[values.index.str.startswith(key + "_")]))

        fig, ax = plt.subplots(figsize=(6.1, 2.8))
        fig.subplots_adjust(left=.15, right=.85, bottom=.20, top=.92)
        positions = [3.35, 2, 1, 0]
        labels = []
        for y, (name, group) in zip(positions, groups):
            labels.append(name)
            if group.empty:
                continue
            ax.boxplot(group, positions=[y], widths=.40, vert=False, patch_artist=True,
                       manage_ticks=False, whis=1.5,
                       boxprops=dict(facecolor=matplotlib.colors.to_rgba(color, .17), edgecolor=color),
                       whiskerprops=dict(color=color), capprops=dict(color=color),
                       medianprops=dict(color=INK, linewidth=1.1),
                       flierprops=dict(marker="o", markersize=3.6, markerfacecolor="white",
                                       markeredgecolor=color))
            mean = group.mean()
            ax.scatter(mean, y, s=30, marker="D", facecolor=color, edgecolor="white",
                       linewidth=.6, zorder=4)
            ax.text(1.025, y, f"{mean:.2f}%", transform=ax.get_yaxis_transform(),
                    ha="left", va="center", color=color,
                    fontweight="bold" if name == "All routes" else "normal")
        ax.text(1.025, 1.01, "Mean", transform=ax.transAxes, ha="left", color=INK)
        ax.axhline(2.67, color=GRID, linewidth=.7)
        ax.set_yticks(positions, labels)
        ax.get_yticklabels()[0].set_fontweight("bold")
        ax.set_ylim(-.60, 3.95)
        ax.set_xlim(low - margin, high + margin)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
        ax.grid(axis="x", color=GRID, linewidth=.6)
        ax.set_axisbelow(True)
        ax.spines[["left", "top", "right"]].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=5)
        ax.set_xlabel(f"Route-time premium for the {LABEL[policy].lower()} (%)")
        export(fig, f"{policy}_premium")


def sweep_policies(sweep):
    return [p for p in POLICIES if p in sweep.columns.get_level_values("charging_policy")
            and len(sweep.xs(p, axis=1, level="charging_policy").columns) > 1]


def draw_horizons(sweep):
    fig, ax = plt.subplots(figsize=(6.1, 3.2))
    fig.subplots_adjust(left=.12, right=.985, bottom=.23, top=.96)
    policies = [p for p in sweep_policies(sweep) if p == "overlap"]
    hours = np.array(sorted({h for h, p in sweep.columns if p in policies}))
    mins = hours * 60
    step = np.diff(mins).min() if len(mins) > 1 else 15
    for policy in policies:
        gaps = sweep.xs(policy, axis=1, level="charging_policy").sort_index(axis=1)
        policy_mins = gaps.columns.to_numpy() * 60
        means = gaps.mean().to_numpy()
        q25, q75 = gaps.quantile(.25).to_numpy(), gaps.quantile(.75).to_numpy()
        ax.fill_between(policy_mins, q25, q75, color=COLOR[policy], alpha=.16,
                        linewidth=.6, zorder=1)
        ax.plot(policy_mins, means, color=COLOR[policy], marker=MARKER[policy],
                linestyle="-" if policy == "full" else "--", linewidth=1.55,
                markersize=4.3, markeredgecolor="white", markeredgewidth=.45,
                label=LABEL[policy], zorder=3)
    ax.axhline(0, color="#89959B", linewidth=.7, zorder=2)
    ax.set_xticks(mins, [f"{m:g}" + ("*" if h == BASE_HOURS else "")
                          for m, h in zip(mins, hours)])
    for tick, hour in zip(ax.get_xticklabels(), hours):
        tick.set_fontweight("bold" if hour == BASE_HOURS else "normal")
    ax.set_xlim(mins[0] - .32 * step, mins[-1] + 1.25 * step)
    tick = ax.get_xticklabels()[-1]
    ax.text(ax.get_xlim()[1], 0, "min", transform=tick.get_transform(), ha="right",
            va=tick.get_va(), fontsize=tick.get_fontsize(), color=tick.get_color())
    ax.grid(axis="y", color=GRID, linewidth=.6)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylabel("Gap to partial-charging labeling (%)")
    ax.set_xlabel("Synchronization horizon")
    export(fig, "sync_horizon")


def package_figures(headline, sweep, driver, members):
    n = len(members)
    feasible = driver.groupby(["t_sync_hours", "charging_policy"]).valid.sum()
    policies = sweep_policies(sweep)
    coverage = ("Each supplied policy--horizon combination has a validated schedule for every instance."
                if len(sweep) == n and feasible.eq(n).all()
                else f"The plotted cohort contains {len(sweep)} of the {n} paper instances with "
                     "validated schedules for every supplied combination and a reference duration.")
    box_caption = (
        rf"Base-case route-time premiums of the driver-inspired heuristic at $t^{{\mathrm{{sync}}}}={BASE_HOURS:g}$~h. "
        r"Each premium is $100(T_{\mathrm{heuristic}}-T_{\mathrm{partial}})/T_{\mathrm{partial}}$, "
        r"where $T_{\mathrm{partial}}$ is the partial-charging labeling time for the same route. "
        "Diamonds and labels give the mean route-level premium. Boxes span the interquartile range, "
        "with a line at the median. Whiskers extend to the most extreme observation within "
        "1.5 interquartile ranges of the box. Open circles mark observations beyond the whiskers.")
    horizon_caption = (
        "Mean route-time premium of the driver-inspired heuristic across the same routes at each synchronization "
        "horizon, relative to partial-charging labeling for each route. Markers show tested horizons. "
        "Bold values marked with an asterisk denote the base setting. "
        "Shaded bands span the empirical interquartile range across instances, not confidence intervals. " + coverage)
    source = OUT / "simple_rules.tex"
    text = rf"""Figure~\ref{{fig:heuristic_premiums}} shows the route-time premium of the driver-inspired heuristic relative to partial-charging labeling, overall and by route class.

\begin{{figure}}[htbp]
    \centering
    \includegraphics[width=0.88\linewidth]{{figures/simple_rules/overlap_premium.pdf}}
    \caption{{{box_caption}}}
    \label{{fig:heuristic_premiums}}
    \label{{fig:overlap_premium}}
\end{{figure}}

\begin{{comment}}
\begin{{figure}}[htbp]
    \centering
    \includegraphics[width=0.88\linewidth]{{figures/simple_rules/full_premium.pdf}}
    \caption{{Base-case route-time premium of the full-charge heuristic, retained as a backup.}}
    \label{{fig:full_premium}}
\end{{figure}}
\end{{comment}}

Figure~\ref{{fig:sync_horizon}} shows how the mean premium and its variation across routes change with the synchronization horizon.

\begin{{figure}}[htbp]
    \centering
    \includegraphics[width=\linewidth]{{figures/simple_rules/sync_horizon.pdf}}
    \caption{{{horizon_caption}}}
    \label{{fig:sync_horizon}}
\end{{figure}}
"""
    has_sweep = bool(policies)
    if not has_sweep:
        text = text.split(r"Figure~\ref{fig:sync_horizon}")[0]
    source.write_text(text.rstrip() + "\n", encoding="utf-8")
    archive = OUT / "simple_rules.zip"
    staging = archive.with_suffix(".zip.tmp")
    with ZipFile(staging, "w", ZIP_DEFLATED) as bundle:
        bundle.write(source, source.name)
        for key in ["full_premium", "overlap_premium"] + (["sync_horizon"] if has_sweep else []):
            bundle.write(FIG / f"{key}.pdf", f"figures/simple_rules/{key}.pdf")
        bundle.write(OUT / "tables/summary.tex", "tables/simple_rules/summary.tex")
    staging.replace(archive)


def main():
    headline, sweep, driver, members = matched_results()
    with plt.rc_context({"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
                         "mathtext.fontset": "stix", "font.size": 9.5, "text.color": INK,
                         "axes.labelcolor": INK, "axes.edgecolor": "#8A979D", "axes.linewidth": .65,
                         "xtick.color": INK, "ytick.color": INK, "xtick.labelsize": 8.1,
                         "ytick.labelsize": 8.5, "pdf.fonttype": 42}):
        draw_premiums(headline)
        if sweep_policies(sweep):
            draw_horizons(sweep)
    table_dir = OUT / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    driver.to_csv(table_dir / "paired_routes.csv", index=False)
    horizon_summary = []
    for (policy, hours), group in driver.groupby(["charging_policy", "t_sync_hours"]):
        horizon_summary.append(dict(charging_policy=policy, t_sync_hours=hours, instances=len(group),
            validated_schedules=int(group.valid.sum()), mean_gap_pct=group.gap.mean(),
            q25_gap_pct=group.gap.quantile(.25), q75_gap_pct=group.gap.quantile(.75),
            p90_gap_pct=group.gap.quantile(.9),
            mean_gap_minutes=(60 * (group.makespan_hours-group.reference_hours)).mean()))
    pd.DataFrame(horizon_summary).to_csv(table_dir / "horizon_summary.csv", index=False)
    summary = []
    for policy in POLICIES:
        for route in [*CLASSES, "all"]:
            selected = driver[driver.charging_policy.eq(policy) & driver.t_sync_hours.eq(BASE_HOURS)]
            if route != "all":
                selected = selected[selected.route_class.eq(route)]
            gap = selected.gap
            summary.append(dict(policy=policy, route_class=route, n=len(selected),
                mean_gap_pct=gap.mean(), median_gap_pct=gap.median(), p90_gap_pct=gap.quantile(.9),
                mean_gap_minutes=(60 * (selected.makespan_hours - selected.reference_hours)).mean()))
    pd.DataFrame(summary).to_csv(table_dir / "summary.csv", index=False)
    lines = [r"\begin{table}[htbp]\centering", r"\caption{Base-case driver-inspired heuristic premiums relative to partial-charging labeling, at a one-hour synchronization horizon. Percentages use the partial-charging duration as denominator.}",
             r"\label{tab:heuristic_premiums}", r"\begin{tabular}{lrrrr}\toprule",
             r"Class & $n$ & Mean (min) & Mean (\%) & P90 (\%) \\", r"\midrule"]
    for row in summary:
        prefix = "% Backup full-charge heuristic: " if row["policy"] == "full" else ""
        lines.append(prefix + f"{NAMES[row['route_class']]} & {row['n']} & {row['mean_gap_minutes']:.1f} & {row['mean_gap_pct']:.2f} & {row['p90_gap_pct']:.2f}" + r" \\")
    lines += [r"\bottomrule\end{tabular}", r"\end{table}"]
    (table_dir / "summary.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    package_figures(headline, sweep, driver, members)
    (OUT / "audit.json").write_text(json.dumps(dict(input_audit(load_summary()),
        generated_figures=["full_premium", "overlap_premium"] + (["sync_horizon"] if sweep_policies(sweep) else []),
        sweep_policies=sweep_policies(sweep), sweep_instances=list(sweep.index),
        sweep_statistics="Equal-instance means; empirical interquartile range across instances.",
        paired_instances=list(headline.index)), indent=2) + "\n", encoding="utf-8")
    print("Saved heuristic comparisons and available horizon sweeps:", sweep_policies(sweep))


if __name__ == "__main__":
    main()
