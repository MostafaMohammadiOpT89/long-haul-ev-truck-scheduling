# Paper runs

The current fixed-spacing results are in [fixed_from_origin/details.jsonl](fixed_from_origin/details.jsonl). The 946 records cover all 43 routes, including 344 runs of the overlap heuristic.

The 989 archived records in `details.jsonl` use the earlier per-leg placement and are kept for historical comparisons. See [figure and table regeneration](../../analysis/README.md).

## Comparing new runs to the archive

The original solver source for the archive was unavailable. An initial
comparison checked `short_cl1_cu2` and `short_cl2_cu3_Balanced` across six
configurations per route. All 12 durations matched. The later
[validation study](../../docs/archive/exact_labeling_validation.md) covers
the larger comparison. Matching durations alone cannot establish which
code version produced an archived schedule.
