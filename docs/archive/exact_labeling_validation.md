# Exact-solver validation: 8 December 2026

> Historical measurements. The referenced execution folders were local to the
> original study. See the [current guides](../README.md) for supported commands.

All 43 paper instances were tested with partial charging, overnight synchronization enabled and base parameters. Every exact run completed with an independently validated physical schedule and an optimality certificate within the nominal tolerance of 1e-6 hours. The updated functional solver obtains the same objective on all 43 instances. This certifies these particular answers, not its sampling rule in general.

## Final serial timing comparison

These are total elapsed times, including process startup, imports, solving, validation and export. The exact solver includes its functional warm start. Runs used one worker with no competing solver jobs launched by this chat; OpenBLAS and OpenMP were each limited to one thread. This is one timing pass, not a statistical performance study.

| Size | Instances | Updated functional total (s) | Exact total (s) | Slowest exact run (s) |
| --- | ---: | ---: | ---: | ---: |
| small | 13 | 16.69 | 27.25 | 3.09 |
| medium | 15 | 33.61 | 79.39 | 9.62 |
| large | 15 | 130.42 | 335.91 | 42.70 |

The unchanged legacy runner took 440.17 seconds across the 13 small instances. It always enables cProfile internally, so its timing includes profiling overhead. Legacy was not rerun on medium or large instances.

The local report `output/executions/partial_overnight_serial_comparison_20261207/README.md` included all 43 per-instance comparisons, the 13-instance legacy table, reported solver times and complete run records. This final measurement supersedes the earlier indicative timings taken during development.

Compared with the saved legacy objectives, 32 base schedules are equal and 11 are shorter; none is worse. The largest improvement is 17.72 minutes. The new implementation uses the supplied Table-4 interpretation in which excess synchronized charging extends its break/rest. The old archive is unchanged.

## Complete paper regeneration

All 989 paper jobs completed with validated physical schedules. All 602 labeling jobs (516 partial, 43 full and 43 diesel reference) have exact-search certificates; the other 387 jobs retain the original driver-heuristic definitions. The complete comparison has 675 equal objectives, 314 shorter objectives and none longer. All shorter objectives are in the partial-charging experiments, including sensitivities.

The local report `output/executions/paper_exact_20261207/README.md` linked the merged CSV/JSON, original attempts, archive comparison, regenerated tables and 18 figures. Every figure was rendered and visually inspected; the final renderings match those inspected.

## What explains the improvements?

The 314 shorter results compare different implementations and charging choices;
they are not a controlled measurement of the benefit of exact search alone.
Of these 314 winning schedules, 302 were supplied by the updated functional
warm start and certified by exact search. The other 12 came from exact search;
the warm start had a time limit, so this is not a comparison with an unrestricted
functional solve on those cases.

The legacy partial policy forces a full battery when charging without a break
or rest. The new implementations allow partial charging in that situation.
Separately, Table 4 treats charging past a minimum break/rest as extending that
interruption, instead of advancing its reset elapsed clock.

A diagnostic on 8 December held the exact search fixed and varied these two
choices separately, without a warm start. On `short_cl1_cu4`, allowing partial
unsynchronized charging saves 2.793744 minutes; on `short_cl3_cu3_Balanced` it
saves 1.054814 minutes. These savings remain with the old elapsed-clock treatment.
Forcing unsynchronized charging to full reproduces the archived objective in
both cases, with either clock treatment. All eight diagnostic searches completed
and their reconstructed physical schedules passed validation. Thus these two
improvements do not require the extended-interruption clock change. The diagnostic
does not reproduce every other detail of the legacy algorithm.

A complete separation of charging-rule effects from search effects across all
314 improvements has not been performed.

## Method checks

- Continuous incoming-SOC trade-offs include an interior feasible interval missed by the three-point fallback.
- Convex predecessor witnesses reconstruct one physical schedule, which is independently replayed.
- An independent exhaustive whole-route LP oracle agrees on four small charging/service cases. It uses no production labeling, hull, dominance or bound logic.
- Known driving/break/rest optima, joint dominance, time-limit reporting and preservation of a real sub-tolerance gap are checked.
- The capacity-aware charging lower bound and pointwise maximal-driving refinement preserve the previously certified objectives on all 43 base instances. Nine additional toy scenarios, covering partial/full charging and overnight on/off, also match the unrestricted continuous-driving extension.
- Two actual Qhull precision failures are captured as regression fixtures. Independent LP membership checks verify coverage after conditioning. The conservative fallback retains every input point and all possible clipping edges; forced-failure tests also check clipping and predecessor witnesses.

The full suite passed 115 tests after the final solver refinement. Subsequent PDF-export and result-format changes passed eight focused tests, including a new combined-PDF regression. The corrected operations annotation was checked in the rendered final PDF.

The [method and proof notes](../../policies/labeling/exact/README.md) give the model scope, completeness argument, dominance and lower-bound justification. Certificates are numerical: the implementation uses double-precision geometry and LP, not rational or interval arithmetic.

Completed paper runs were preserved across valid search refinements. The selection manifest records every source batch and its code/input fingerprints; early timeouts and geometry failures remain in those source batches and were subsequently resolved. The final spacing-80 retry used the conservative hull fallback once on 40 points.
