# Partial charging with overnight synchronization: validation

> Historical measurements. The referenced execution folders were local to the
> original study. See the [current guides](../README.md) for supported commands.

The updated functional and exact solvers produce independently validated feasible schedules on all 43 base instances. Their objectives match on every instance. Compared with the reference archive, 32 match and 11 are shorter; none is worse.

The final serial comparison below uses total elapsed seconds, including startup, imports, solving, validation and export. One worker ran after the paper batch finished, without other concurrent benchmark jobs. Legacy retains its built-in cProfile overhead; this is a comparison of the shipped runners, not a profiling-free algorithm speedup measurement.

| Small instance | Legacy (s) | Updated functional (s) | Exact (s) | Improvement over archive (min) |
| --- | ---: | ---: | ---: | ---: |
| short_cl1_cu2 | 9.64 | 1.52 | 2.55 | 0.000 |
| short_cl1_cu4 | 23.00 | 1.20 | 3.09 | 2.794 |
| short_cl2_cu3_Balanced | 3.25 | 1.31 | 1.72 | 0.000 |
| short_cl2_cu4_Balanced | 28.75 | 1.50 | 1.84 | 0.000 |
| short_cl2_cu4_Unbalanced | 3.05 | 1.05 | 1.50 | 0.000 |
| short_cl2_cu5_Balanced | 15.69 | 1.25 | 2.09 | 0.000 |
| short_cl3_cu10_Balanced | 115.73 | 1.44 | 2.77 | 0.000 |
| short_cl3_cu12_Balanced | 103.36 | 1.66 | 2.95 | 0.000 |
| short_cl3_cu12_Unbalanced | 109.81 | 1.22 | 1.61 | 0.000 |
| short_cl3_cu3_Balanced | 3.16 | 1.16 | 1.84 | 1.055 |
| short_cl3_cu4_Balanced | 5.86 | 1.14 | 1.89 | 0.000 |
| short_cl3_cu4_Unbalanced | 4.61 | 1.02 | 1.61 | 0.000 |
| short_cl3_cu5_Balanced | 14.27 | 1.24 | 1.78 | 0.000 |

Total elapsed time across the 13 small instances: **440.17 seconds legacy**, **16.69 seconds updated functional**, and **27.25 seconds exact**. Eleven small-instance objectives match the archive and two improve it.

The two formerly unsupported cases now finish and match the legacy objective. The functional fallback samples lower, middle and upper incoming SOC while keeping outgoing SOC continuous. It does not establish optimality itself; the separate exact search certifies these answers without that sampling assumption. These figures describe a historical run. The current [functional solver](../../policies/labeling/functional/README.md) uses analytical selection.

The local report `output/executions/partial_overnight_serial_comparison_20261207/README.md` recorded medium and large timings, per-instance results, solver timers and the full operational records. See [exact-solver validation](exact_labeling_validation.md) for method checks and the complete paper regeneration. Earlier development batches are retained, but their concurrent timings are superseded by this serial comparison.
