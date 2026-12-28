# Exactness using ordinary extensions

> **Historical station layout.** The numerical checks and examples below use
> per-leg placement. For fixed spacing from the origin, consecutive stations
> are exactly one spacing apart. Add the service times of **all** customers
> between them when checking the elapsed-time limit. Repeat the checks on
> the new routes before using the numerical conclusions.

This follow-up closes the coverage question left open in
[the initial exactness investigation](functional_exactness_audit.md).
Under the same station-section condition, the algorithm can discard charging
intervals that fail the slope condition. It does not need to construct a label
by relocating a recorded break.

The guarantee is pointwise over the complete incoming energy interval. Several
ordinary labels may together cover its alternatives; the original interval need
not reappear as a single label.

## Scope and condition

Use the fixed-route, constant-speed and constant-power model, partial charging,
charging during daily rests, no customer time windows, and zero station service.
The four limits are 9, 4.5, 13 and 6 hours, with a 0.75-hour break and an 11-hour
daily rest. The charging selection is applied at every station, including the
zero-charge alternative.

For each section between consecutive charging stations, let D be driving and V
customer service. Require D <= 4.5 and D + V <= 6. These are the same sufficient
conditions as before. No new condition on the experiments is introduced.

## Coverage argument

1. **Locate the last daily rest.** The outgoing driving-resource functions at
   the preceding station are constant. The slope ordering implies that a
   conflicting interval has daily-driving slope rho, elapsed-since-break slope
   zero, and no usable charging overlap. Only a modified daily rest can create
   the first slope; a subsequent break must separate the two slopes. The last
   such rest and at least one subsequent break occur within this station
   section.

2. **Use a feasible ordinary continuation from that rest.** Fix any energy in
   the conflicting interval. From its last daily rest to the station, total
   driving and service cannot exceed D and V. Continuing without another
   interruption therefore respects both break-related limits and, with the
   stated model limits, both daily limits. Take one break at the station.
   If the original continuation had m >= 1 breaks after this rest, the new
   continuation uses m - 1 fewer breaks. Its route time and daily elapsed time
   are lower by (m - 1) * 0.75 hours, daily driving and energy are unchanged,
   and both break-related resources are zero. The final break fits because
   daily elapsed time including it is no larger than in the original feasible
   arrival. Earlier customer service is permitted by the model.

3. **Show that the functional extensions generate this continuation.** Start
   from the existing label immediately after the last daily rest. For the
   energy being compared, its resource values at the common position are
   feasible, including any residual driving after that rest. On each ensuing
   leg it can drive to the route node without interruption. The common
   increment is the maximum feasible direct drive over the label, capped at
   the leg endpoint; it therefore reaches that endpoint. Visits and starts to
   fit repeat this construction through the customer nodes. The selected
   energy remains feasible at every clipping step. At the station, the
   ordinary break arc has zero residual driving, followed by the visit.
   A zero-length drive supplies the fit-to-dull connection when necessary.
   No additional station-to-dull arc is required.

4. **Keep the argument valid under dominance.** All comparison states on this
   direct continuation are physically feasible. A dominating label supplies a
   schedule at the same node, activity state and common position with no larger
   resource values and at least as much energy. That schedule can perform the
   same direct drives, services and final station break. The common increment
   reaches the same next route node for it as well. After the final break,
   a dominator must also preserve its overlap option. Equivalently, its zero
   break-related resources and the feasible-prefix invariant force its
   available driving suffix to be zero. Thus dominance preserves a suitable
   continuation even when it discards the literal branch first described.

5. **Apply the ordinary charging selection.** The alternative has break overlap.
   Only daily elapsed time is non-reset, so the slope ordering guarantees the
   charging selection condition. For any original departure energy, it can
   leave with that energy or more while using no more uncovered charging time.
   The analytic joint minimum preserves this improvement. The argument holds
   for every incoming energy, including separately retained overlap boundaries.

Induction over stations completes the guarantee: the alternative starts from
a prefix before the current station and reaches a compatible charging branch.
It does not depend on extending the conflicting interval itself. Ordinary
extensions add nonnegative time, so the existing queue lower bound remains
valid. The positive interruption durations and finite horizon still give
termination.

The earlier construction that moved only the last break preserved the already
paid prefix time. That property was useful for that construction. Here all
branches are generated forward from their actual prefixes, so the proof can
compare a continuation with fewer optional breaks without changing any queued
label's past cost.

## Validation

The original study wrote its local results to
`output/executions/ordinary_extension_coverage_20261209/`.

- The version that discards conflicting intervals completed all 43 base
  instances and reproduced their archived objectives exactly as floats. All
  reconstructed full schedules passed validation. It encountered 17 conflicting
  intervals.
- All 200 generated cases, including zero-length legs and sections at the
  regulatory bounds, matched the independent exact solver. There were 46
  conflicting intervals across these cases.
- A separate check re-ran ordinary non-charging searches from the actual
  last-rest ancestors for all 17 benchmark intervals. Production dominance was
  enabled. Joint inequalities were intersected on all affine subintervals;
  their union covered each full incoming interval. These searches included 515
  dominance events and 697 expansions. All 35 selected endpoint/breakpoint
  prefix schedules reconstructed and replayed successfully.
- Ten targeted tests passed, including the continuous coverage check and cases
  with two or four post-rest breaks. Only one station break is needed in the
  comparison continuation.

These are numerical implementation checks. The proof above and the shortened
manuscript proof establish the exact-arithmetic result.

The updated manuscript is
manuscript/functional-results/chapter-4-functional-exactness/main.tex.
The proposition on sufficiency of the charging selection establishes coverage through ordinary extensions, and the
pseudocode extends only arrival intervals satisfying the slope condition.
The earlier methodology chapter is preserved.

## Reproducing the checks

The [coverage tests](../../tests/test_functional_ordinary_extensions.py)
and [audit tests](../../tests/test_functional_exactness_audit.py) run from the
repository root using the stored benchmark.

```sh
python -m pytest tests/test_functional_ordinary_extensions.py tests/test_functional_exactness_audit.py -q
```

The full historical replay below also needs the original local comparison
file at `output/executions/partial_overnight_serial_comparison_20261207/results.json`.
The [audit script](../../analysis/methodology/functional_exactness_audit.py)
reads that file by default.

~~~powershell
.\.venv\Scripts\python.exe -m analysis.methodology.functional_exactness_audit --trace --mode structural --check-invariants --output output/executions/ordinary_extension_coverage_20261209
.\.venv\Scripts\python.exe -m analysis.methodology.ordinary_extension_coverage
~~~

The generated cases use the existing stress harness with mode structural,
100 cases with seed 20261209, and 100 boundary cases with seed 20261210.
The per-case solver limit is 15 seconds. Its destination was set to the separate
directory above; the earlier research outputs were retained.
