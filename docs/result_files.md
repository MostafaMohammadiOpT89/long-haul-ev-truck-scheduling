# Paper results

`output/runs/details.jsonl` contains the saved configuration, metrics, activity timeline, decision log and solver result for each paper run. The matched rows and summaries behind the figures are in `analysis/conditions/tables/`, `analysis/charging_policy/tables/` and `analysis/simple_rules/tables/`.

[Build the figures](../analysis/README.md). New experiment batches write to `output/executions/`. Run `python -m experiments.consolidate` to summarize them in `output/execution_catalog/`.
