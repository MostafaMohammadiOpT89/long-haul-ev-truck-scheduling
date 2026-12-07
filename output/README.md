# Output folders

Generated experiment plans live in [experiments/plans](../experiments/plans/).
Run them with `python run_experiments.py experiments/plans/paper.json`.

| Folder | Contents | Retention |
|---|---|---|
| `runs/` | Historical paper results used for validation and figure/table regeneration | Keep as the reference archive |
| `executions/` | New, separately named batches from the current runner | Keep batches you want to compare or reproduce |
| `paper-figures/` | Paper figures and illustration sources | Keep the published/reference artifacts |
| `backups/` | Safety copies made before changing existing result files | Removable after the corresponding migration has been verified |

## A new batch

```text
executions/<batch>/
    manifest.json           # Batch, code, input and environment information
    results.csv             # All run records, including operational details
    results.json            # The same records with nested data
    runs/<run_id>/
        job.json            # Exact requested run
        result.csv          # Individual result, including operational details
        result.json         # The same individual result with nested data
    validation.csv/json     # Created when validation is requested
    analysis/               # Created when full-paper analysis is requested
```

Merged batches contain the combined result pair and need not have the original
per-run folders. Individual results allow recovery after an interrupted batch
and merging results produced on different machines. Keep `job.json` and the
manifest with the original batch if you want its execution record. See
[result file documentation](../docs/result_files.md).

## Historical files inside runs

`details.jsonl` contains the 989 reference configurations. `results.csv` and
`results.json` are historical summary exports; this older archive predates the
combined summary-and-operations format used by new batches.
`merge_provenance.json` records how the reference dataset was assembled.

`old_backup/` is an older collection of results, including a catalog that used
750 kWh as its base. It is not the current paper reference dataset and is not
read by the current default analysis. Do not assume it is an exact duplicate of
the current archive. `source_exports/` holds a ZIP of source files from before
the historical merge. Both are candidates for a separate historical archive,
rather than routine deletion of generated files.

The current `backups/result_layout_*` folder is different: it contains copies
from before the recent output-format migration, not additional solver runs.

Some local results and backup files are ignored by Git. Being present in this
folder does not mean they are backed up in the repository.
