"""Regenerate the Section 5.3 result tables: python -m analysis.simple_rules.run"""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analysis.conditions.data import CLASSES, MEMBERS, NAMES, at_base
from analysis.common.paper_results import OUTPUT, load_summary
from main_parameter_settings import BASE_SCENARIO


OUT = OUTPUT / "simple_rules"
FIG = OUT / "figures"
BASE_HOURS = BASE_SCENARIO["t_sync_hours"]
POLICIES = ["full", "overlap"]
LABEL = {"full": "Full-charge heuristic", "overlap": "Driver-inspired heuristic"}
COLOR = {"full": "#B06C32", "overlap": "#007A78"}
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


def sweep_policies(sweep):
    return [p for p in POLICIES if p in sweep.columns.get_level_values("charging_policy")
            and len(sweep.xs(p, axis=1, level="charging_policy").columns) > 1]


def draw_horizons(sweep, destination):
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
    fig.savefig(destination, bbox_inches="tight", pad_inches=.055)
    plt.close(fig)


def main():
    _, _, driver, _ = matched_results()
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


if __name__ == "__main__":
    main()
