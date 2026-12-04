# Long-haul electric truck scheduling

Scheduling along prescribed routes, coordinating charging, driver breaks and daily rests. The repository contains full- and partial-recharge labeling algorithms, a driver-inspired heuristic, and the experiments and analyses used in the manuscript.

## Repository layout

| Directory | Contents |
|---|---|
| `manuscript/` | Supporting documents |
| `instances/benchmark_v1/` | Generated instance folders (45). Paper set is 43; see `instances/PAPER_INSTANCE_SET_43.txt` |
| `instances/generator/` | Main clustered-route generator |
| `policies/labeling/` | Separate full- and partial-recharge implementations |
| `policies/heuristics/` | Driver-inspired heuristic |
| `common/` | Shared input loading, paths, and analysis metrics |
| `experiments/` | Local execution, explicit JSON configurations, exports, provenance, and cluster execution |
| `analysis/` | Figure generators and checked-in numeric tables |
| `output/runs/` | Activity timelines and results for the 989 paper runs |
| `output/executions/` | Raw records, metadata and jobs for new experiment batches |
| `tests/` | Dataset integrity, orchestration, policy tests, and pre-migration fixtures |
| `docs/` | Methods, migration record, and research decisions still to resolve |

Run commands from the repository root, using Python 3.10 or newer. Install with:

```sh
python -m pip install -e .
```

This project is intended for an editable source checkout: inputs and output directories live alongside the Python packages.

## Run an experiment

Start with one short instance across the paper methods (Full, Partial, Driver_FC, Driver_OO):

```sh
python -m experiments.run --preset paper_base --instances short_cl1_cu2 --no_diesel
```

New batches go to `output/executions/paper_base_<timestamp>/`. Each contains `manifest.json`, raw `results.jsonl` with complete timelines/decisions, and `exports/results.csv`. Run `python -m experiments.consolidate` to collect new batches in `output/execution_catalog/`.

```sh
python -m experiments.run --preset paper_base --algorithms driver_heuristic
python -m experiments.run --preset parameter_sweep --algorithms partial_labeling,full_labeling
python -m experiments.run --preset driver_sync_sweep --algorithms driver_heuristic --no_diesel
python -m experiments.run --preset station_spacing --algorithms full_labeling --no_diesel
```

`--preset` is required. `paper_base` uses the confirmed 750 kWh / 60 km / 350 kW / 1.49 kWh/km settings. `legacy_base` preserves the old default experiment; `base` is its compatibility alias. `full` aliases `parameter_sweep`.

The diesel reference uses existing methods with the inherited large-battery configuration. Algorithm identity and the driver's `full`/`overlap` charging policy remain distinct result fields.

## Generate the paper figures

Run `python -m analysis.regenerate` with Tectonic on your PATH. Find the 18 PDFs under [output/paper-figures](output/paper-figures). See [figure build instructions](analysis/README.md).

## Datasets and generation

The catalog records paths and checksums for the 45 benchmark instances. The paper uses the 43 routes in `instances/PAPER_INSTANCE_SET_43.txt`.

```sh
python -m instances.materialize benchmark_v1 output/benchmark_copy
python -m instances.generator grid --seed 42 --add-unbalanced-variant --out output/generated_instances
```

## Cluster execution

```sh
python -m experiments.cluster.create_jobs --preset paper_base --algorithms driver_heuristic --runid my_run
bash experiments/cluster/run_all.sh -j my_run -r 4 -n 1,2,3,4
python -m experiments.cluster.merge_results --runid my_run
```

Or use `python -m experiments.cluster.run_pipeline --preset paper_base`. Cluster execution requires the existing Solstorm SSH/shared-filesystem setup. Jobs are stored under the same run directory as the results. Creating jobs refuses an existing run ID.

## Verification

```sh
python -m unittest tests.test_repository
python -m tests.test_driver_heuristic
python -m tests.verify_run output/executions/paper_base_<timestamp>
```

The last command checks a short-instance paper-base run against pre-migration results, excluding execution-time/profiling fields. The driver tests replay both policies on the stored instances.
