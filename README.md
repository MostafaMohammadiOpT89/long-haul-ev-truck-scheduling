# Scheduling long-haul battery-electric trucks

Code, benchmark instances and results for *Scheduling long-haul battery-electric
trucks: conditions for efficient operation*.

The experiment covers 43 prescribed routes (13 short, 15 medium and 15 long).
The base case uses a 500 kWh battery, 350 kW charging, consumption of
1.49 kWh/km and charging stations every 60 km from the origin. A station
coinciding with a customer is visited before service.

## Reproduce the analysis

Run these commands from the repository root in a Python 3.11 environment.

```sh
python -m pip install -e .
python -m analysis.regenerate
```

This checks coverage and regenerates all numerical comparisons and 15 figure
panels from the saved schedules. Tables appear under `output/paper/analysis/`
and figures under `output/paper/figures/`. Use `--tables-only` to skip plotting.

The [individual results](results/results.json) contain one record per run,
including settings, input hashes, route duration in hours, computation time
in seconds and the activity timeline. The public data omit computer names
and private Git metadata. Each run appears once, including the one-hour
heuristic used in both comparisons.

| Experiment | Runs | Results |
| --- | ---: | --- |
| Diesel reference | 43 | [Base comparison](results/conditions/base_case.csv) |
| Partial charging with daily-rest charging, base and 10 one-at-a-time changes | 473 | [Sensitivities](results/conditions/sensitivity.csv) |
| Partial charging without daily-rest charging | 43 | [Daily rests](results/conditions/overnight_summary.csv) |
| Full charging | 43 | [Charging policies](results/charging_policy/summary.csv) |
| Driver heuristic at eight synchronization horizons | 344 | [Horizon comparison](results/simple_rules/horizon_summary.csv) |
| **Total** | **946** | |

Section 5.1 measures time penalties relative to diesel. Section 5.2 measures
the savings from partial charging relative to full charging. Section 5.3
measures the heuristic premium relative to partial charging. Each percentage
is calculated per route before averaging. [Charging shares](results/conditions/charge_split.csv)
pool energy and charging stops within each route class.

## Run the algorithms

Use the [stored benchmark](instances/benchmark_v1/) and the
[43-route list](instances/PAPER_INSTANCE_SET_43.txt) to reproduce the paper.
The optional [generator](instances/generator/) creates new routes. Its seeded
output can differ from the frozen benchmark.

```sh
python main.py --instance short_cl1_cu2 --method partial --batch example
python validate_results.py output/executions/example
```

Choose `partial`, `full`, `diesel` or `heuristic_overlap` with `--method`.
Use `--no-rest-charge-sync` to disable charging during daily rests for the
electric labeling policies. The heuristic accepts `--t-sync` in hours.

[Functional labeling](policies/labeling/functional/labeling_algorithm.py)
is the default. It represents resource values as functions of battery
energy and is exact for all 473 partial-charging runs with daily-rest
charging enabled in this study.

[Polyhedral labeling](policies/labeling/polyhedral/solver.py) keeps feasible
combinations of the resources together in a polytope. Five of the 43 runs
with daily-rest charging disabled switched to this representation. To
select it directly, use `--labeling-algorithm polyhedral`.

In the results, `labeling_algorithm` records the requested algorithm,
`solver_used` records which one produced the schedule, and
`optimality_proven` records whether the search certified optimality.

See [shared settings](main_parameter_settings.py), [station placement](common/route.py)
and [the driver heuristic](policies/heuristics/driver.py).

To rerun the entire experiment, choose a fresh batch name.

```sh
python define_experiments.py
python run_experiments.py experiments/plans/paper.json --batch replication --workers 4 --analyse
python validate_results.py output/executions/replication
```

Each batch has a separate directory under `output/executions/`. Validation
checks the schedules and compares route durations to the saved results.
Runtime depends on the machine. New batches record the local hostname and
Git revision in their provenance.

## Checks

```sh
python -m analysis.check_conditions
python -m pip install -e ".[test]"
python -m pytest -q
```

The first command checks the station-section bounds for the 473 partial
charging runs with daily-rest charging enabled. The tests check input hashes,
schedules, both labeling algorithms, the heuristic, the numerical summaries
and figure generation.
