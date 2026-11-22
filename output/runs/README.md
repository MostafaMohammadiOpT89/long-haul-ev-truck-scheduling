# Current experiment export

The active summary files are `results.csv` and `results.json`, consolidated from
the November 2026 original and supplemental exports. Both hold the same **989
unique configurations**. The JSON uses a top-level `rows` array and is a checked
mirror of the CSV. `details.jsonl` supplies matching activity timelines and raw
results for every row, linked by `summary_row_index` and verified source/job metadata.
This wrapper differs from the historical observation archive described below.

The supplement included all 645 original jobs, 43 runs with daily-rest charging
disabled, and 344 overlap-only heuristic runs at eight horizons. We kept one run
per configuration: the 645 repeated jobs and 43 equivalent one-hour reruns were
excluded. Their source files are preserved exactly in the ZIP under `source_exports/`
named by `merge_provenance.json`. That manifest records hashes, counts and rerun
selection. Imports named `results_extra.csv` and `details_extra.jsonl` are no longer
active files; their exact bytes are in the archive.

The base is **500 kWh, 350 kW, 60 km, 1.49 kWh/km**. There are 43 instances
per base policy (diesel, partial, full, heuristic full, heuristic overlap) and
per each of ten additional partial-charging settings. The disabled-rest comparison
covers all 43 partial-charging instances. The overlap-only heuristic has horizons
of 0, 15, 30, 45, 60, 75, 90 and 120 minutes; the full-charge heuristic still has
only the 60-minute setting. See `analysis/README.md`
for levels, schema mapping, missing inputs and regeneration commands.

`python -m analysis.regenerate` reads these three active files and writes to
the three analysis section folders and synchronizes the manuscript assets.
The former consolidated inputs are in `old_backup/`.

## Historical consolidated format

The description below applies to the files in `old_backup/`, not the current
export. The historical consolidation command does not regenerate the new export.

- `summary.csv`: the 43 paper instances at the base and one-at-a-time electric
  settings, plus diesel references. Other policies at these settings are retained.
  Filter `record_status` before analyzing outcomes; missing records are not infeasible.
- `summary_all.csv`: the complete unfiltered summary, including historical settings
  outside the paper scope and the two excluded instances.
- `one_at_a_time_coverage.csv`: available and missing partial-charging counts for
  each of the ten required electric configurations.
- `missing_partial_runs.csv`: the exact missing instance/configuration pairs.
- `details.jsonl`: the full observation archive, linked by `model_run_id` from
  either summary. Placeholder rows have empty observation lists.
- `catalog.json`: source hashes, counts and export provenance.

Paper instance set: 43 tests in `instances/PAPER_INSTANCE_SET_43.txt`. The stored generator pool has 45 folders.

Confirmed base: **750 kWh, 350 kW, 60 km, 1.49 kWh/km**. Vary only one parameter:
battery 350/500/1000 kWh; charging power 1000 kW; spacing 40/80/100 km; consumption
1.12/2.08 kWh/km. No factorial crossings are included in `summary.csv`.

The old run folders are in `legacy/results/raw_runs/`. New experiment batches
go to `output/executions/`. Rebuild these files with
`python -m experiments.consolidate`; this does not execute optimization.

Analysis source selections are in `analysis/configs/paper_inputs.json`. They
read source cohorts from `details.jsonl`, not the archived input files, so
historical comparisons retain their original settings and observations.

Rebuilding preserves this scope; it does not restore factorial combinations to
`summary.csv`. Complete source observations remain in `details.jsonl`, so pinned
historical analyses continue to work.

See `docs/result_files.md` for the schema and `docs/benchmark_membership.md`
for the confirmed 43-instance selection.
