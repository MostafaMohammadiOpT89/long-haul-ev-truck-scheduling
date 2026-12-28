# Long-haul electric truck scheduling

One run combines **an instance, scenario settings and a method/charging policy**.
The experiments use 43 stored instances. Edit the model and experiment settings
in [main_parameter_settings.py](main_parameter_settings.py).

| Setting | What it controls |
|---|---|
| `SPEED_KMH` | Travel speed used by the generator and both scheduling approaches. The stored matrices use 60 km/h. |
| `MIN_BREAK_HOURS`, `MIN_REST_HOURS` | Minimum interruption durations shared by scheduling and validation. |
| `TIME_LIMITS` | The four driver clock limits and the labeling horizon, in hours. |
| `BASE_SCENARIO` | Battery capacity, charging power, station spacing, consumption, daily-rest charging and heuristic horizon. |
| `SENSITIVITY_VALUES`, `SYNCHRONIZATION_HORIZONS_HOURS` | Values to vary across runs. |

[define_experiments.py](define_experiments.py) combines these settings into jobs.
New batches record the shared model assumptions in the manifest and result
provenance. Changing speed requires matching travel-time and distance matrices.
Changing driver rules also calls for rechecking the conditions used by the
labeling algorithm.

See the [documentation index](docs/README.md) for the algorithms, proofs,
counterexamples and earlier validation studies.

## Station placement

[common/route.py](common/route.py) places stations at multiples of the spacing
measured from the origin, strictly before the destination. With 60 km spacing,
a 185 km route has stations at km 60, 120 and 180, regardless of customer
locations. A station at a customer is visited before service. The experiment
runner prepares the stops once per job. Direct policy calls use the same code.

Regenerate plans with `define_experiments.py` and use a fresh batch directory.
New jobs record `station_placement = fixed_from_origin` in their configuration
and run ID. Older batches used per-leg placement and should be kept separate.
For the optional exactness checks, the default input is the new batch
`output/executions/grid_base/results.json`. The base rows can also be read
from a full experiment batch by passing its results file to
`python -m analysis.methodology.functional_exactness_audit --source`.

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

The default is partial charging with charging during daily rests enabled.
Use `--method full` to require a full battery whenever the truck charges.
Use `--no-rest-charge-sync` to disable overnight charging with either policy.
Charging during breaks stays available. Other methods include `diesel` and `heuristic_overlap`.

The [functional labeling guide](policies/labeling/functional/README.md) explains partial
labels, the activity network, resource extensions, traceback and result fields.
The [driver heuristic guide](policies/heuristics/README.md) describes full
and overlap-only charging and how to read a decision log.

Choose `--labeling-algorithm exact` for the independent
[continuous labeling algorithm](policies/labeling/exact/README.md). Regenerate plans that used
the retired labeling implementations with `define_experiments.py`.
Use `--help` for scenario overrides and execution options.

## Generate and run experiments

Generate the paper plan, then execute it with the batch runner:

```powershell
.\.venv\Scripts\python.exe define_experiments.py
.\.venv\Scripts\python.exe run_experiments.py experiments/plans/paper.json --batch paper_01
```

The first command saves **946 unique jobs** to `experiments/plans/paper.json`
without running them. Shared jobs, including the one-hour overlap heuristic,
run once per batch and keep all their family names. The second command executes the plan. Use `--families` and
`--instances` when generating a smaller plan, and `--output` to name its JSON file.
The runner supports `--workers`, `--time-limit` and `--shard`; see `--help` and
[cluster instructions](cluster/README.md).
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
[result format](output/README.md#result-fields) and [analysis instructions](analysis/README.md).
