# Long-haul electric truck scheduling

One run combines **an instance, scenario settings and a method/charging policy**.
The paper experiments use 43 stored instances. Parameters are defined in
[main_parameter_settings.py](main_parameter_settings.py); experiment families and
their paper order are defined in [define_experiments.py](define_experiments.py).

## Setup

Use Python 3.10 or newer. From the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

In VS Code, select `.venv\Scripts\python.exe` as the Python interpreter.

## Run one instance and scenario

Open [main.py](main.py), set `INSTANCE`, `METHOD` and `SCENARIO`, then select
**Run Python File**. Alternatively:

```powershell
.\.venv\Scripts\python.exe main.py --instance short_cl1_cu2 --method partial
```

Methods: `partial`, `full`, `heuristic_full`, `heuristic_overlap`, `diesel`.
For labeling methods, choose `legacy` (default), `functional`, or `exact` with
`LABELING_ALGORITHM` in [main_parameter_settings.py](main_parameter_settings.py)
or `--labeling-algorithm exact`. The exact solver retains continuous charging
choices and reports its optimality bound. `functional` uses the December 2026
methodology. For the manuscript's partial-charging method with overnight charging,
use `--labeling-algorithm functional --charging-fallback structural`; this checks
the station-section conditions and uses the proved charging selection without sampling.
Other functional modes retain their earlier behavior. See the [exact](docs/exact_labeling.md) and
[functional](docs/functional_labeling.md) algorithm notes.
Use `--help` for scenario overrides and execution options.

## Generate and run experiments

Generate the paper plan, then execute it with the batch runner:

```powershell
.\.venv\Scripts\python.exe define_experiments.py
.\.venv\Scripts\python.exe run_experiments.py experiments/plans/paper.json --batch paper_01
```

The first command saves **989 unique jobs** to `experiments/plans/paper.json`
without running them. The second executes those jobs. Use `--families` and
`--instances` when generating a smaller plan, and `--output` to name its JSON file.
The runner supports `--workers`, `--time-limit` and `--shard`; see `--help` and
[cluster instructions](docs/cluster/README_CLUSTER.md).
`define_experiments.py` also accepts `--labeling-algorithm`; the saved plan fixes
that choice for local and cluster execution.

## Results

Each execution creates a new batch in `output/executions/`. Choose a new batch
name for each execution; existing batches are not overwritten.

- **`results.csv`**: one row per run, convenient for Excel and tabular analysis.
- **`results.json`**: the same information, with structured lists and objects for code.

Both contain parameters, machine identification, summary results and operational
details. CSV stores nested timelines and logs as JSON text inside cells.
Individual run files are retained for recovery and merging across machines:

```powershell
.\.venv\Scripts\python.exe merge_results.py output/executions/machine_a output/executions/machine_b --output output/executions/combined
```

To generate paper tables and figures from a complete paper batch:

```powershell
.\.venv\Scripts\python.exe -m analysis.regenerate --results output/executions/paper_01 --plots-only
```

See [instances and generator](instances/README.md), [output folders](output/README.md),
[result format](docs/result_files.md) and [analysis instructions](analysis/README.md).
