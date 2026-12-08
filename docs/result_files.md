# Result files

A run is one instance + scenario + method/policy + labeling algorithm (if applicable). A batch is one invocation of
the executor. Repeating a configuration in another batch creates a new attempt.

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

`results.json` is an array of complete records. An individual `result.json` uses
the same format with a single element. CSV has one row per record and the same
fields; lists and objects are JSON text inside properly quoted cells. Read a
timeline cell with `json.loads(cell)`. Units are explicit in field names.

CSV columns and JSON keys follow the same order:

1. Run identifiers, instance, method, labeling algorithm and fixed scenario parameters.
2. Execution context: `machine_id`, start time and time limit.
3. Main results: status, feasibility, route duration and computation/elapsed time.
4. Operational summaries: time components, charging energy, stop counts,
   synchronization and final battery energy.
5. Solver diagnostics, errors, input hashes and execution provenance.
6. `solver_details`, then `activity_timeline` and `decision_log` at the end.

Each quantity has one standard public column. Original solver aliases (such as
`battery_capacity`, `battery_capacity_kWh`, `total_time` and `num_breaks`) are
preserved with their original values in `solver_details`, together with raw
solver-specific fields. They are available as JSON in both formats. Analysis
adapters expand those fields internally; no result information is discarded.

`machine_id` is the hostname of the computer executing the run. It stays attached
to the record when copying or merging results. For old files, export can recover
it from saved provenance or a matching batch manifest. Unknown machines remain
null/blank; exporting a file does not assign the exporting computer's hostname.

Run `python -m experiments.export output/executions/BATCH` to refresh both the
combined files and completed individual run files without running any solvers.

Input hashes and the instance catalog use SHA-256 after normalizing CRLF to LF;
Windows/Linux Git line endings do not change run identity, but data edits do.

Records include `run_id`, `batch_id`, physical settings, `method`, family names,
`status`, feasibility, schedule validity, route duration, solver metrics,
`activity_timeline`, `decision_log`, input hashes, and execution provenance.
Non-finite numbers become JSON null rather than non-standard NaN/Infinity tokens.
`status` distinguishes `ok`, `infeasible`, `timeout`, and `error`. A timeout may
retain an incumbent schedule but never claims a completed search.

The manifest records selected jobs, source-file hashes, Git state, Python version,
host, worker count, time limit and batch completion. Run records carry a compact
code fingerprint and provenance too, so copied individual results remain identifiable.
Keep the manifest for the complete code hash inventory.

The executor uses independent subprocesses and per-run files on Windows and Linux.
It writes aggregate files after workers finish. If interrupted, completed individual
files remain available for merging. No cross-machine shared append lock is needed.

`merge_results.py SOURCE [SOURCE ...] --output NEW_FOLDER` accepts batch directories,
combined JSON files and individual `result.json` files. It preserves distinct
batch/run attempts, deduplicates identical copies, and rejects conflicting copies.
To extend a merged dataset, include its existing file among the sources and select
a new destination. Paper analysis rejects multiple attempts of one configuration;
select the intended attempt explicitly before assembling the analysis dataset.

The historical `output/runs/details.jsonl` is the unchanged 989-record reference.
New runs never overwrite it. Internal adapters under a batch's `analysis/inputs/`
support existing analysis code; they are derived files, not a second result authority.

`labeling_algorithm` distinguishes `legacy`, `functional` and `exact`. Old schema-2 plans
without that field still mean `legacy` and keep their existing run identifiers.
New functional jobs have distinct identifiers. Heuristic jobs are unaffected.
Paper analysis requires a single labeling implementation throughout the dataset.

For functional jobs, `charging_fallback` is `sample` or `stop`. Old plans without
the field retain `stop`. Sampled jobs have distinct run identifiers. Outputs
include `charging_fallback_used`, `unsupported_charging_intervals` and
`solution_class` (`pdf_rules` or `heuristic`); `pdf_rules` describes the rules
used, not a general optimality certificate. The first unsupported interval is
retained in `solver_details.methodology_diagnostic` even when sampling succeeds.
Paper analysis also requires a single configured fallback setting.

Exact-solver results include `optimality_proven`, `best_bound_hours`,
`optimality_gap_hours`, and `optimality_tolerance_hours`. A completed search has
`termination_status="optimal"` and `solution_class="exact"`. A time-limited search
retains any validated incumbent and reports its remaining gap, with
`optimality_proven=false`; it does not turn an unproved incumbent into an optimum.
The sampled functional solver may supply the initial incumbent, recorded in
`solver_details.incumbent_source`. Its objective is certified only by the exact
search. Search time, warm-start time and polytope sizes remain in `solver_details`.

For the functional solver, `termination_status="unsupported_methodology"` and
`status="error"` in `stop` mode mean the PDF's charging slope condition failed. This is not an
infeasibility result: `feasible` is null and no optimality claim is made. The
station, incoming resource functions, SOC interval and recent activity sequence
are saved in `solver_details.methodology_diagnostic` for investigation.
If a sampled search finds no schedule, `termination_status="heuristic_no_solution"`,
`status="error"` and `feasible=null` avoid claiming infeasibility from an incomplete search.

The new charging REF keeps the reset clocks at zero throughout synchronized
charging (Table 4). When charging exceeds the minimum break/rest, its extra time
therefore extends that interruption. The timeline records the actual extended
break/rest and a zero-duration charging bookkeeping event at its end. Physical
charging time and energy remain explicit. Time beyond the minimum interruption
is also saved as `solver_details.charging_beyond_minimum_interruption_minutes`.
