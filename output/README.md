# Results and saved runs

| Location | What to use it for |
|---|---|
| [runs](runs/README.md) | The 946 fixed-spacing runs in `fixed_from_origin/details.jsonl` for [figure regeneration](../analysis/README.md). |
| `executions/<batch>/` | Results from a new run of the [experiment plan](../define_experiments.py). Each execution gets a distinct batch name. |
| `paper-figures/` | Reference figures and illustration sources. |

## Batch layout

A run combines one instance, scenario, method and, where applicable, labeling
algorithm. Repeating a configuration in a new batch creates a separate attempt.
Use a fresh batch name each time. Back up local results separately because Git
ignores execution folders.

```text
output/executions/<batch>/
    manifest.json
    results.json
    results.csv
    runs/<run_id>/
        job.json
        result.json
        result.csv
    validation.json / validation.csv     # if requested
    analysis/                           # if requested
    figures/                            # if requested
```

## Result fields

`results.json` is an array of complete records. An individual `result.json` uses
the same format with a single element. CSV has one row per record and the same
fields. Lists and objects are JSON text inside properly quoted cells. Read a
timeline cell with `json.loads(cell)`. Units are explicit in field names.

CSV columns and JSON keys follow the same order.

1. Run identifiers, instance, method, labeling algorithm and fixed scenario parameters.
2. Execution details including `machine_id`, start time and time limit.
3. Status, feasibility, route duration, computation time and elapsed time.
4. Time components, charging energy, stop counts,
   synchronization and final battery energy.
5. Solver diagnostics, errors, input hashes and execution provenance.
6. `solver_details`, then `activity_timeline` and `decision_log` at the end.

Each quantity has one standard public column. Original solver aliases (such as
`battery_capacity`, `battery_capacity_kWh`, `total_time` and `num_breaks`) are
preserved with their original values in `solver_details`, together with raw
solver-specific fields. They are available as JSON in both formats. Analysis
adapters expand those fields internally.

`machine_id` is the hostname of the computer executing the run. It stays attached
to the record when copying or merging results. For old files, export can recover
it from saved provenance or a matching batch manifest. Unknown machines remain
blank.

## Provenance and validation

Input hashes and the instance catalog use SHA-256 after normalizing CRLF to LF.
This keeps run identifiers stable across Windows and Linux checkouts.

Records include `run_id`, `batch_id`, physical settings, `method`, family names,
`status`, feasibility, schedule validity, route duration, solver metrics,
`activity_timeline`, `decision_log`, input hashes, and execution provenance.
Non-finite numbers become JSON null rather than non-standard NaN/Infinity tokens.
`status` distinguishes `ok`, `infeasible`, `timeout`, and `error`. A timeout may
retain an incumbent schedule but never claims a completed search.

The manifest records selected jobs, source-file hashes, Git state, Python version,
host, worker count, time limit and batch completion. Run records carry a compact
code fingerprint and provenance too, so copied individual results remain identifiable.
New batches store speed, minimum break and rest durations and time limits in
`manifest.json` under `model_assumptions`. Individual results keep a copy in
`provenance.model_assumptions`. Keep the manifest for the full list of hashes.

## Export and merge

Run `python -m experiments.export output/executions/BATCH` to refresh the
combined files and completed individual run files without running any solvers.

The executor uses independent subprocesses and per-run files on Windows and Linux.
It writes aggregate files after workers finish. If interrupted, completed individual
files remain available for merging. No cross-machine shared append lock is needed.

`merge_results.py SOURCE [SOURCE ...] --output NEW_FOLDER` accepts batch directories,
combined JSON files and individual `result.json` files. It preserves distinct
batch/run attempts, deduplicates identical copies, and rejects conflicting copies.
To extend a merged dataset, include its existing file among the sources and select
a new destination. Paper analysis requires one attempt per configuration.
Select the intended attempt explicitly before assembling the analysis dataset.

The analysis adapter creates derived files in the batch's `analysis/inputs/`
folder. The original reference observations stay in `runs/details.jsonl`.

## Labeling and termination

The `labeling_algorithm` field identifies the requested method, either
`functional` (default) or `exact`. The `solver_used` field identifies the solver
that produced the result. Archived results retain their original identifiers.
Regenerate old plans that use retired settings before running them.

For functional labeling, partial charging with overnight charging enabled records
`charging_fallback="structural"`. The [functional algorithm](../policies/labeling/functional/README.md)
checks the conditions between consecutive charging stations. See `discarded_charging_intervals`
and `solver_details.station_section_conditions`. Completed searches within
these conditions report `solution_class="conditional_exact"`.

Functional runs with full charging or overnight charging disabled record
`charging_fallback="exact"`. If an unsupported interval requires a restart,
`charging_fallback_used` is true and `solver_used` is `exact`. The result keeps
the original conflict diagnostic and functional search time in `solver_details`.
The diesel reference skips charging.

Results from [exact labeling](../policies/labeling/exact/README.md) include `optimality_proven`, `best_bound_hours`,
`optimality_gap_hours`, and `optimality_tolerance_hours`. A completed search has
`termination_status="optimal"` and `solution_class="exact"`. A time-limited search
retains any validated incumbent and reports its remaining gap, with
`optimality_proven=false`.
The functional solver may supply the initial incumbent, recorded in
`solver_details.incumbent_source`. Its objective is certified only by the exact
search. Search time, warm-start time and polytope sizes remain in `solver_details`.

A functional result with `termination_status="unsupported_methodology"`
leaves feasibility unresolved. See `solver_details.methodology_diagnostic`.

## Charging and synchronization

The physical charging duration in minutes is 60 times the energy charged in
kWh divided by the charging power in kW. The two scheduling approaches record
overlap differently.

- **Labeling** records a synchronized charge as a zero-duration event at the
  end of the break or daily rest. The interruption already includes any
  extension required for charging. Check `sync_window_type` for the type
  of interruption. `solver_details.charging_beyond_minimum_interruption_minutes`
  records the extension beyond the minimum duration.
- **The [driver heuristic](../policies/heuristics/README.md)** records a
  charging interval that overlaps its interruption. Adding the full duration
  of both events would count the overlap twice.

`number_of_synchronized_events` counts charging stops with overlap.
`percentage_of_charging_events_synchronized` divides this count by the number
of charging stops and reports zero if there were none. A count of synchronized
stops alone cannot tell you how much time charging added to the route.
`total_idle_charging_time_minutes` measures charging outside interruptions.

Use [reconstruct_charges](../analysis/common/schedules.py) to calculate the
physical charging time, overlap and time outside interruptions for each event.
