# Instances

Use [benchmark_v1](benchmark_v1/) to reproduce the paper experiments. These are
the stored, generated inputs for the 43 routes listed in
[PAPER_INSTANCE_SET_43.txt](PAPER_INSTANCE_SET_43.txt). The experiment scripts
select these inputs directly and verify membership and input hashes.

| Class | Routes | Generator distance range |
|---|---:|---:|
| Short | 13 | 800–1,200 km |
| Medium | 15 | 1,500–2,500 km |
| Long | 15 | 3,000–4,000 km |

The benchmark excludes the two short, two-cluster routes with two customers.
The 217 files in the catalog include both master matrices. The
[reference schedules](../output/runs/README.md) cover the same 43 routes.

## Files in each instance folder

| File | Purpose |
|---|---|
| `<instance>.txt` | Instance definition read by the solver |
| `<instance>_DistanceMatrix.csv` | Travel distances read by the solver |
| `<instance>_TimeMatrix.csv` | Travel times read by the solver |
| `<instance>_Diagnostics.csv` | Generator diagnostics, also used by the instance visualization code |
| `<instance>_DiagnosticsSummary.csv` | Generator summary; not required by the experiment runner |

The two `Master_*Matrix.csv` files at the dataset root are fallback matrices.
The current benchmark has both local matrices for every instance, so its normal
runs do not use the fallback. CSV files are plain text tables, not Excel workbooks.

[catalog.csv](catalog.csv) records paths and content checksums for all 217 stored
files. It supports integrity tests and [materialize.py](materialize.py), which
copies the stored dataset to a new directory after checking its contents. It is
not the experiment plan, and the normal runner does not read it. Checksums
normalize Windows and Unix line endings.

## Copy the frozen benchmark

To reproduce the original inputs exactly, use the checked catalog.

```sh
python -m instances.materialize benchmark_v1 output/benchmark_copy
```

## Generate a new dataset

Run the [clustered-route generator](generator/main.py) from the repository root.

```sh
python -m instances.generator grid --seed 42 --add-unbalanced-variant --out output/generated_instances
```

To change the design, edit `grid_specs` in `run_grid()`. Each entry gives the
route class, cluster count, customer group and alternative customer totals.
For example, `("med", 2, "Medium", [5, 4])` creates balanced routes with five
and four customers. The optional unbalanced variant uses the last total.
Single-cluster routes use only the first total. The generator also writes
the two master matrices. Speed is set in the
[shared model settings](../main_parameter_settings.py).

### Why seed 42 cannot recreate the frozen inputs

The earlier generator drew some customer spacings from the global random
state. Its original seed-42 comparison matched 187 of 227 files, including
all 45 route definitions and both master matrices. The remaining differences
were diagnostic files and matrices for ten routes. The current generator
uses the seeded random stream for spacing and omits the two excluded routes.
Both changes affect later draws. New seeded runs are reproducible.

## Inspect route features

The [feature analyzer](generator/analysis/Test_Analyzer.py) reads the benchmark
and summarizes distances, service times, cluster membership and customer spacing.
Run it from the repository root.

```sh
python -m instances.generator.analysis.Test_Analyzer
```

Find `test_instance_features.csv` and the full and compact LaTeX tables in
`output/analyses/instance_features/`. For the stored benchmark, the CSV
contains 43 route rows and 21 columns.
