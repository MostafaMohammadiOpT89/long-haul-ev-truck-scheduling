"""Matched partial-charging comparison with and without daily-rest charging."""
import json

import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

from analysis.common.paper_results import BASE, PARAMETERS, MEMBERS, load_summary, require
from analysis.common.schedules import load_details
from analysis.conditions.data import CLASSES, NAMES, load_pairs
from analysis.conditions.plot_helpers import COLORS, INK, clean


def paired_results(base=None):
    if base is None:
        _, base = load_pairs()
    raw = load_summary()
    mask = raw.policy.eq('partial_labeling') & raw.vehicle_type.eq('electric') & raw.rest_charge_sync.eq(False)
    for parameter, value in zip(PARAMETERS, BASE):
        mask &= raw[parameter].eq(value)
    disabled = raw[mask]
    if disabled.empty:
        return None
    require(set(disabled.instance_id) == set(MEMBERS.read_text().splitlines()), 'Incomplete overnight-disabled cohort')
    require(disabled.instance_id.is_unique, 'Duplicate overnight-disabled configuration')
    columns = ['instance_id', 'makespan_hours', 'model_run_id', 'solver_algorithm', 'job_cs_service_time_h']
    pairs = base[[*columns, 'route_class', 'diesel_hours']].merge(
        disabled[columns], on='instance_id', suffixes=('_enabled', '_disabled'), validate='one_to_one')
    require(pairs.solver_algorithm_enabled.eq(pairs.solver_algorithm_disabled).all(), 'Overnight comparison uses different algorithms')
    require(pairs.job_cs_service_time_h_enabled.eq(pairs.job_cs_service_time_h_disabled).all(), 'Station-service settings differ')
    for mode in ['enabled', 'disabled']:
        pairs['penalty_minutes_' + mode] = 60 * (pairs['makespan_hours_' + mode] - pairs.diesel_hours)
        pairs['penalty_pct_' + mode] = 100 * (pairs['makespan_hours_' + mode] / pairs.diesel_hours - 1)
    pairs['additional_minutes_without_overnight'] = 60 * (pairs.makespan_hours_disabled - pairs.makespan_hours_enabled)
    pairs['increase_pct_of_enabled'] = 100 * (pairs.makespan_hours_disabled / pairs.makespan_hours_enabled - 1)
    require(pairs.additional_minutes_without_overnight.ge(-1e-6).all(), 'Disabling overnight charging improves the exact-policy result')
    return pairs


def summary_table(pairs):
    rows = []
    for route in [*CLASSES, 'all']:
        group = pairs if route == 'all' else pairs[pairs.route_class.eq(route)]
        row = dict(route_class=route, n=len(group),
            mean_additional_minutes_without_overnight=group.additional_minutes_without_overnight.mean(),
            mean_increase_pct_of_enabled=group.increase_pct_of_enabled.mean())
        for mode in ['enabled', 'disabled']:
            for unit in ['pct', 'minutes']:
                values = group[f'penalty_{unit}_{mode}']
                for statistic, value in [('mean', values.mean()), ('q25', values.quantile(.25)), ('q75', values.quantile(.75))]:
                    row[f'{statistic}_penalty_{unit}_{mode}'] = value
        rows.append(row)
    return pd.DataFrame(rows)


def plot_comparison(stats, folder):
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.35))
    classes = stats.set_index('route_class').loc[CLASSES]
    for ax, unit, ylabel in zip(axes, ['pct', 'minutes'],
            ['Electric minus diesel (%)', 'Electric minus diesel (minutes)']):
        tops = []
        for offset, mode, color in [(-.19, 'enabled', COLORS[0]), (.19, 'disabled', COLORS[1])]:
            x = np.arange(3) + offset
            means = classes[f'mean_penalty_{unit}_{mode}'].to_numpy()
            low = classes[f'q25_penalty_{unit}_{mode}'].to_numpy()
            high = classes[f'q75_penalty_{unit}_{mode}'].to_numpy()
            ax.bar(x, means, width=.32, color=color, alpha=.86, zorder=3)
            ax.vlines(x, low, high, color=INK, linewidth=1, zorder=4)
            ax.hlines(low, x-.045, x+.045, color=INK, linewidth=1, zorder=4)
            ax.hlines(high, x-.045, x+.045, color=INK, linewidth=1, zorder=4)
            tops.extend(np.maximum(means, high))
            for xx, mean, q75 in zip(x, means, high):
                ax.annotate(f'{mean:.2f}' if unit == 'pct' else f'{mean:.1f}',
                    (xx, max(mean, q75)), xytext=(0, 5), textcoords='offset points',
                    ha='center', va='bottom', fontsize=8.5, color=color)
        ax.set_xticks(range(3), [NAMES[c] for c in CLASSES])
        ax.set_xlim(-.65, 2.65)
        ax.set_ylim(0, max(tops) * 1.22)
        ax.set_ylabel(ylabel)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        clean(ax)
    fig.legend(handles=[Patch(facecolor=COLORS[0], alpha=.86, label='Overnight charging enabled'),
                        Patch(facecolor=COLORS[1], alpha=.86, label='Overnight charging disabled')],
               loc='upper center', ncol=2, frameon=False, fontsize=10)
    fig.subplots_adjust(left=.08, right=.985, bottom=.13, top=.84, wspace=.35)
    for extension in ['pdf','png']:
        fig.savefig(folder / f'overnight_charging.{extension}', facecolor='white', dpi=220)
    plt.close(fig)


def generate(base, out):
    pairs = paired_results(base)
    if pairs is None:
        return False
    stats = summary_table(pairs)
    details = load_details()
    no_rest_charging = (all(not any(c['context'] == 'rest' for c in details[key]['validated_charges'])
                           for key in pairs.model_run_id_disabled) if details else None)
    require(no_rest_charging is not False, 'An overnight-disabled schedule contains charging during rest')
    pairs.to_csv(out / 'tables/overnight_pairs.csv', index=False)
    stats.to_csv(out / 'tables/overnight_summary.csv', index=False)
    plot_comparison(stats, out / 'figures')
    caption = ('Effect of allowing charging during daily rests on base-case partial-charging schedules. '
        'Bars and labels show mean route-time penalties relative to the same diesel reference; '
        'whiskers span the empirical interquartile range across instances, not confidence intervals. '
        'Each enabled--disabled comparison uses the same routes and settings. '
        'Charging during breaks is permitted in both cases, and mandatory daily rests are retained.')
    (out / 'latex/overnight_charging.tex').write_text('\n'.join([
        r'\begin{figure}[htbp]\centering',
        r'\includegraphics[width=\linewidth]{figures/conditions/overnight_charging.pdf}',
        r'\caption{' + caption + '}', r'\label{fig:overnight_charging}', r'\end{figure}', '']), encoding='utf-8')
    lines = [r'\begin{table}[htbp]\centering',
        r'\caption{Effect of disabling charging during daily rests. Penalties are relative to diesel; added time is disabled minus enabled.}',
        r'\label{tab:overnight_charging}', r'\small', r'\begin{tabular}{@{}lrrrr@{}}\toprule',
        r'Route class & $n$ & \multicolumn{2}{c}{Mean penalty (\%)} & Mean added time \\',
        r'\cmidrule(lr){3-4}', r' & & Enabled & Disabled & (min) \\', r'\midrule']
    for row in stats.itertuples():
        if row.route_class == 'all':
            lines.append(r'\midrule')
        lines.append(f'{NAMES[row.route_class]} & {row.n} & {row.mean_penalty_pct_enabled:.2f} & '
            f'{row.mean_penalty_pct_disabled:.2f} & {row.mean_additional_minutes_without_overnight:.1f}' + r' \\')
    lines += [r'\bottomrule\end{tabular}', r'\end{table}', '']
    (out / 'tables/overnight_summary.tex').write_text('\n'.join(lines), encoding='utf-8')
    (out / 'overnight_audit.json').write_text(json.dumps(dict(paired_instances=pairs.instance_id.tolist(),
        enabled_runs=pairs.model_run_id_enabled.tolist(), disabled_runs=pairs.model_run_id_disabled.tolist(),
        all_disabled_schedules_have_no_rest_charging=no_rest_charging,
        mean_additional_minutes_without_overnight=pairs.additional_minutes_without_overnight.mean(),
        percentage_denominator='Diesel duration for plotted penalties; enabled EV duration for increase_pct_of_enabled.',
        statistics='Equal-instance class means and empirical IQR.'), indent=2) + '\n', encoding='utf-8')
    return True
