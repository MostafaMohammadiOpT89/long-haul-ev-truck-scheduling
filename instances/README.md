# Instances

Use [benchmark_v1](benchmark_v1/) to reproduce the paper experiments. These are
the stored, generated inputs for the 43 routes listed in
[PAPER_INSTANCE_SET_43.txt](PAPER_INSTANCE_SET_43.txt). The experiment scripts
already select these inputs; you do not need to generate or copy them first.

Each instance folder contains:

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

## Generator

[generator/main.py](generator/main.py) contains the clustered-route generator.
From the repository root, generate a new dataset with:

```sh
python -m instances.generator grid --seed 42 --add-unbalanced-variant --out output/generated_instances
```

The stored benchmark originated from an earlier version of this generator. An
old random-seeding bug means that the current generator cannot exactly recreate
those historical inputs from seed 42. Keep the frozen benchmark for paper
reproduction; use the generator for new datasets. See the
[provenance explanation](../docs/generator_provenance.md) for details.

To copy the exact stored inputs instead:

```sh
python -m instances.materialize benchmark_v1 output/benchmark_copy
```
