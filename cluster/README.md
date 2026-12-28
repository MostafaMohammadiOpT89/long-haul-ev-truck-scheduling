# Solstorm / distributed execution

| Task | Entry point |
|---|---|
| Generate jobs | [define_experiments.py](../define_experiments.py) |
| Execute a plan, shard or selected run IDs | [run_experiments.py](../run_experiments.py) |
| Combine batches or individual results | [merge_results.py](../merge_results.py) |
| Launch jobs on allocated nodes over SSH | [run_all.sh](run_all.sh) |

## Run separate shards

Generate the plan with `python define_experiments.py`. Copy the checkout and plan
to the shared filesystem and install the project in a cluster Python environment.
Relative paths and input hashes make the plan portable from Windows to Linux.
Keep the exact same plan on all nodes until execution and merging are complete.
Plans are reusable definitions, not a queue whose entries are consumed.

On nodes allocated to you, run disjoint shards with unique batch names:

```sh
python run_experiments.py experiments/plans/paper.json --shard 1/2 --batch validation_node1 --workers 1
python run_experiments.py experiments/plans/paper.json --shard 2/2 --batch validation_node2 --workers 1
```

Both commands use the same job executor as the local machine. Each worker writes
separate files. Choose worker count according to allocated CPU and memory; labeling
can be memory intensive. `--time-limit SECONDS` is optional, per run.

## Optional SSH launcher

From the shared checkout on the login node, run the launcher once to distribute
the same plan across allocated nodes.

```sh
PYTHON=/path/to/venv/bin/python WORKERS=1 bash cluster/run_all.sh experiments/plans/paper.json validation compute-4-1.local compute-4-2.local
```

This does not allocate cluster resources or discover free nodes. It assumes
already allocated nodes, SSH access, a shared checkout and a shared Python
environment. It merges successful worker batches into `validation_merged`.
The SSH launcher has not been tested against a live Solstorm connection.

## Merge independent batches

Use this command for separately executed shards or results copied from
different machines.

```sh
python merge_results.py output/executions/validation_node1 output/executions/validation_node2 --output output/executions/validation_merged
```

Every invocation reruns its selected jobs in a new batch. Repeated attempts remain
separate. Use `--run-id` to retry selected failed runs, then explicitly select the
intended results when assembling a complete paper dataset.
