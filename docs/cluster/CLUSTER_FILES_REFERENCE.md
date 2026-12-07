# Cluster entry points

Local and cluster execution share one format and implementation:

| Entry point | Purpose |
|---|---|
| `define_experiments.py` | Generate explicit paper jobs without solving |
| `run_experiments.py` | Execute a plan, shard or selected run IDs |
| `merge_results.py` | Merge batches / individual results into a new dataset |
| `cluster/run_all.sh` | Optional explicit-node SSH launcher |

The cluster uses the top-level runner and merger directly; no separate Python
cluster runners or job generators are needed. See [cluster instructions](README_CLUSTER.md).
