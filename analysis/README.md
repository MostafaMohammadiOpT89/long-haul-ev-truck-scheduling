# Paper analysis

Run from the repository root:

```sh
python -m analysis.regenerate
```

This validates the November 2026 export and generates the comparisons supported
by it. Outputs go to `analysis/conditions/`, `analysis/charging_policy/` and
`analysis/simple_rules/`. `analysis/paper_results.zip` contains the publication PDFs,
LaTeX figure snippets, five summary tables, an input audit and a `preview.tex`
document. Numeric tables and matched source rows are in each section's `tables/`
directory. The command also copies the current figures, tables and snippets to
`manuscript/synch_paper_latex/figures/`, `tables/` and `results/`. Combined condition
figures retain the `base_case.pdf` and `sensitivities.pdf` names used by `main.tex`.
`analysis/manuscript_assets.json` records source paths and hashes for every copy.
Set `EV_TRUCK_ANALYSIS_OUTPUT` for an isolated build that does not update the manuscript.

## Figure and table style

Use `[htbp]` for all figure and table floats, including generated LaTeX snippets.
In the manuscript, motivate each analysis, introduce its figure or table in the
text, place the float, and interpret the findings afterward.
Use compact caption spacing (4 pt for figures and 2 pt for subfigures), and trim
unused canvas margins when saving individual panels.

The paper presents only the **driver-inspired heuristic**. The raw data key
`overlap` and existing `overlap_premium` filename remain for reproducibility;
the full-charge heuristic is retained only as commented backup material.
The horizon figure has no legend. The main full/partial charging comparison
shows percentages; its absolute-time version is retained in a comment
environment. The combined backup puts percentages before minutes.

Use normal LaTeX `table`/`tabular` environments with booktabs rules; do not use
`threeparttable`. Keep captions focused on interpretation without repeating all
base-configuration values. Omit sample-size labels from figures; cohort counts
remain in the tables and audit. Sensitivity base ticks are bold and starred,
with the convention explained in the caption.

The time-penalty figures label class means beside the diamonds. `base_case.tex`
is the single backup table name (the old `base_summary.tex` alias is removed),
and its maximum column is omitted. The primary preview includes the penalty-source
table, while the base-case table and `penalty_parts` figure are retained in
`backup_preview.tex`. Both remain generated and packaged on every run.

`conditions/figures/operations.pdf` combines the three schedule examples with
one shared time axis, short titles and a common legend. The individual
`rest_overlap`, `early_charge` and `extra_breaks` panels remain available.
Charging-share plots show only the three route classes; the pooled totals are
retained in the underlying CSV.

Individual commands remain available:

```sh
python -m analysis.conditions.audit
python -m analysis.conditions.run
python -m analysis.charging_policy.run
python -m analysis.simple_rules.run
python -m pytest tests/test_conditions.py
```

Run the generator before the tests that check the exported bundle.

## Current inputs and settings

`analysis/common/paper_results.py` reads `output/runs/results.csv` and verifies
it against `output/runs/results.json`. The JSON has a `rows` array of summary
records; it does **not** contain event-level schedules. The current detailed
export is `output/runs/details.jsonl`, containing all 989 timelines. It is joined
by summary row index and independently checked against source/job identifiers,
configuration and outcome fields. No data from `old_backup` is used.

There are 989 records: the original 645 (five base-case policies and ten additional
partial-charging settings, each with 43 instances), 43 partial-charging runs with
overnight charging disabled, and 301 overlap-only heuristic runs at seven additional
horizons. The paper cohort is 13 short, 15 medium and 15 long routes.

The supplemental export repeated all 645 original jobs and included 43 equivalent
one-hour overlap reruns. These are deduplicated: source jobs must agree exactly;
reruns must have identical timelines and decisions and matching scientific fields
within floating-point export precision. The original one-hour records are retained.
`output/runs/merge_provenance.json` records hashes, counts and retained/duplicate
job identifiers. Exact pre-merge files are in the referenced `source_exports/` ZIP.
Only `results.csv`, its checked JSON mirror, and `details.jsonl` are active inputs.

For another compatible supplement, place `results_extra.csv` and `details_extra.jsonl`
in `output/runs/`, then run `python -m analysis.common.merge_results --apply`.
Without `--apply`, the command only stages and validates a proposed merge under `.tmp`.
It validates every incoming timeline, rejects conflicting duplicates, rebases detail
row indices, verifies the merged export, and archives imports before installation.

| Parameter | Base | Plotted levels |
| --- | --- | --- |
| Battery capacity (kWh) | 500 | 300, 500, 750, 1000 |
| Charging power (kW) | 350 | 350, 500, 1000 |
| Station spacing (km) | 60 | 40, 60, 80, 100 |
| Consumption (kWh/km) | 1.49 | 1.12, 1.49, 2.08 |

All comparisons use matched routes. The four sensitivities vary one parameter
at a time and use all 43 instances at every level. Mean percentage penalties
are averages of route-level percentages, not ratios of mean route times.
Sensitivity bars show class means with empirical IQR, on a common vertical scale.
Base-plot limits follow the data so the new, larger penalties are visible.

Policy selection uses `policy_label`. The full-charging implementation is now
`full_from_partial_labeling`; that identifier is preserved as `solver_algorithm`.
Both exact charging policies report zero station service time. Diesel references
use the `diesel_lb` label and a 1e8 kWh battery. The overlap-only heuristic has
horizons of 0, 15, 30, 45, 60, 75, 90 and 120 minutes; the full-charge heuristic
has only 60 minutes. `t_sync_hours` is authoritative; requested `job_t_sync_hours`
is populated in the supplement and empty in the original base runs. Export labels
such as `partial_rest_sync_off` and `heuristic_overlap_tsync_15min` are preserved,
with their policy meaning normalized and checked against the corresponding flags.

The new base differs from the historical 750 kWh base in `experiments/paper_scope.py`.
The current analysis defines its own scope and does not change old experiment
definitions or historical input selectors in `configs/paper_inputs.json`.

## Generated and pending figures

Generated: electric/diesel percentages and minutes; battery, charging power,
spacing and consumption sensitivities; full/partial charging comparison;
driver-inspired heuristic premiums (with the full-charge heuristic as backup); charging-energy and stop shares;
route-time decompositions; three electric/diesel schedule examples; and full/partial
battery profiles with a paired time breakdown; overnight charging enabled/disabled;
and the driver-inspired heuristic horizon sensitivity. There are 21 figure PDFs, plus
combined previews of the conditions figures. LaTeX tables cover the base
comparison, penalty sources, charging-policy savings, heuristic premiums and
overnight charging (the latter table is included in the backup preview).
Sensitivity values and per-route decompositions are also exported as CSV.

The overnight figure compares class mean EV-minus-diesel penalties for enabled
and disabled daily-rest charging, with empirical IQR whiskers. Its CSV also reports
the paired disabled-minus-enabled effect. Break charging remains allowed.
The horizon figure shows driver-inspired heuristic means and empirical IQR across the same
43 routes, with all other settings fixed at base. It does not interpolate missing
full-charge results or mix historical 750 kWh runs into the current experiment.

Optional backup data, no longer required for the paper's single heuristic:

- Full-charge heuristic horizon sensitivity: 43 runs at each of 0, 15, 30, 45,
  75, 90 and 120 minutes are still missing (301 runs). The overlap-only sweep is complete.
- The interaction figure in the older LaTeX draft: there are no crossed
  battery/power/consumption settings in this export.

`common/schedules.py` reconciles elapsed time for all 989 records and battery
energy, physical charging duration and interruption overlap for all 946 electric
schedules. Heuristic charge events run concurrently with breaks/rests, so only
their uncovered minutes contribute to elapsed route time. Exact-policy charge
events instead record uncovered duration; physical duration comes from energy
divided by power. Minimum-time fields are used consistently. Diesel proxy charging
actions are bookkeeping and are omitted from physical charging displays.

Energy shares allocate charging extensions beyond a break/rest to the outside
category, while stop counts classify each stop by its concurrent interruption.
Schedule charging bars are right-aligned to their interruption/extension window;
exact timing within a daily rest is not uniquely recorded. Example selection is
checked against its illustrated mechanism. The full/partial example uses the
route with the largest observed saving. These examples do not establish how
frequent a mechanism is, or prove that any particular interruption is inevitable.

Superseded result figures and their obsolete snippets/tables have been removed.
The three analysis sections and the manuscript figure folders now hold current
outputs. The temporary `regenerated/` staging folder is no longer used.

All rows report `job_status=ok` and `feasible=true`. The 602 labeling/diesel
records report `timed_out=false`; the 387 heuristic records have no timeout flag
and report `schedule_valid=true`. These fields do not supply input/code hashes
or a separate certificate that label search finished. Changing station spacing
can change station locations; the station sets need not be nested.

## Illustrative figures independent of solver results

`python -m analysis.driver_schedule` creates the problem-definition illustration.
`python -m analysis.instance_visualization --paper` creates the benchmark route
overview and representative routes from the instance matrices and a 60 km grid.
Those commands write to the manuscript figure directory and are separate from
the result regeneration workflow.
