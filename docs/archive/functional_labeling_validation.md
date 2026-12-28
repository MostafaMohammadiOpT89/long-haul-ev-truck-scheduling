# Development validation: revised labeling methodology

> Historical measurements. The referenced execution folders were local to the
> original study. See the [current guides](../README.md) for supported commands.

This is a development record, not part of the paper experiment definition.
It records the initial strict-PDF runs (`charging_fallback=stop`). The subsequent
partial/overnight-enabled fallback results are recorded in
[partial_overnight_validation.md](partial_overnight_validation.md).
The implementation follows *Labeling_charge_sync.pdf*, preliminary version
7 December 2026, 19:36. The original solver has since been retired.

## What the gap means in plain language

The PDF's charging shortcut assumes it can choose one incoming battery value
which is at least as good for every driver clock after charging. That is not
always possible after customer service and a break. One choice can leave more
daily driving allowance, while another leaves more elapsed-time allowance before
a break. Neither choice is uniformly better.

Stopping at this case does **not** mean that the instance is infeasible or that
its best schedule is worse than the previous implementation. The run is stopped
because the supplied rule is insufficient to finish the search with a justified
optimality claim. No approximate answer or legacy fallback is substituted.

## A numerical example for the methodology author

Instance: `short_cl3_cu5_Balanced`, base scenario (500 kWh, 350 kW, 60 km station
spacing, 1.49 kWh/km). The same case occurs with overnight charging on or off.
At station `CS_5_6_0`, consider leaving with **300 kWh**:

| Quantity | Incoming choice A | Incoming choice B |
| --- | ---: | ---: |
| Incoming battery (kWh) | 244.059038 | 263.337120 |
| Outgoing battery (kWh) | 300 | 300 |
| Departure time (hours from origin) | 24.584809387 | 24.584809387 |
| Remaining daily driving allowance (minutes) | 459.422173 | 456.117359 |
| Remaining elapsed-time allowance before a break (minutes) | 290.410121 | 293.714935 |

Choice A preserves **3.304814 minutes more daily driving allowance**; choice B
preserves **3.304814 minutes more elapsed-time allowance before a break**. Other
limits still apply, so these allowances are not predictions of the actual next
stop time. Both choices have the same battery and departure time. Choosing the
best individual value of each clock would combine two different histories into
a resource vector that neither choice actually attains.

The relevant recent activities are: charge at `CS_4_5_0`, drive, take a daily rest,
finish driving to node 5 (`Cust4`), serve that customer for 0.3103 hours, take a break,
then drive one hour to `CS_5_6_0`. The break resets the break-related clocks but
does not reset the daily driving clock. It occurs at the customer, so it cannot
be synchronized with charging at the subsequent station.

On the incoming SOC interval `[244.05903796797594, 263.3371201823984]`, the resource
functions are as follows, with `rho = 1/350` and hours as the time unit:

```text
time(S)      = 23.727666529781764 + rho*S
drive_R(S)   =  0.645652244067479 + rho*S
drive_B(S)   =  1
elapsed_R(S) =  1.705952244067479 + rho*S
elapsed_B(S) =  1
```

There is no charging overlap at this station. For a fixed outgoing SOC `Y`, the
charging time is `rho*(Y-S)`. Thus `drive_R` increases with incoming `S`, whereas
the outgoing `elapsed_B = 1 + rho*(Y-S)` decreases with `S`. The slope condition
(36)/(49) fails: `beta_drive_R = rho > 0 = beta_elapsed_B`. The proposition's
premises are not satisfied; this is not a counterexample to its conditional
conclusion. It is a case in the paper's instances outside that conclusion's scope.

The full machine-readable example, including the recent state sequence, is in
[`tests/fixtures/functional_charging_gap.json`](../../tests/fixtures/functional_charging_gap.json).
The focused test checks both resource vectors against the scalar charging REF
and verifies that neither dominates the other.
Both incoming choices were also reconstructed as physical schedules from the
origin to this station and independently checked against all driver clocks,
battery balance, route positions and customer services. Those feasible prefix
schedules are saved in
`output/executions/functional_methodology_diagnostics_v1/counterexample_witnesses.json`
and its CSV mirror.

The current functional solver handles this route with the station-section
rule. See [the implementation notes](../../policies/labeling/functional/README.md).

A second affected instance is `short_cl3_cu10_Balanced`, at station `CS_6_7_0`.
Its failing interval is `[294.0546392135522, 385.53960232955365]` kWh, with the same
slope pattern. Both overnight settings reach this issue.

## Short-instance results

All **13** paper instances whose names begin with `short_` were tested with:
partial charging, partial charging without overnight synchronization, full
charging, and the diesel reference: **52 runs** in total.

Results are saved under `output/executions/functional_short_v2/`. Of the 52 runs,
48 completed with valid physical schedules and four stopped at the methodology
gap described above. The diagnostics were rerun with structured error export in
`output/executions/functional_methodology_diagnostics_v1/`.

Against the unchanged paper archive:

| Scenario | Same duration | Shorter duration | Unsupported |
| --- | ---: | ---: | ---: |
| Diesel reference | 13 | 0 | 0 |
| Full charging | 13 | 0 | 0 |
| Partial, overnight enabled | 9 | 2 | 2 |
| Partial, overnight disabled | 0 | 11 | 2 |
| **Total** | **35** | **13** | **4** |

No completed schedule has a longer duration. The reductions are 1.054814 and
2.793744 minutes for the two differing overnight-enabled cases, and range from
0.077671 to 42.501270 minutes with overnight synchronization disabled. These are
observed feasible improvements, not a proof that either implementation is globally
exact. The functional model also treats charging beyond a synchronized minimum
break as an extended break, so the formulations' charging-clock updates differ.

Each completed schedule passed independent replay of all four driver clocks,
charging energy and battery balance, total-duration accounting, prescribed route
distance, customer services, charging-station positions, overnight restrictions,
and the full-charge restriction where applicable.

The original solver was rerun on the same **52 configurations locally**. All 52
completed with valid schedules and reproduced the archive within `1e-7` hours.
Consequently the table above also describes the direct local comparison.
The first 17 records are retained in `legacy_short_comparison_v1`; the remaining
35 used four workers in `legacy_short_comparison_v2`.

The consolidated output is `output/executions/labeling_short_comparison/`:

- `comparison.csv` / `comparison.json`: 52 paired comparisons, including durations,
  validity, timings and source run identifiers.
- `results.csv` / `results.json`: all 104 selected run records, including complete
  operational details. For the four unsupported functional runs, the latest
  structured diagnostic attempt is selected; earlier files are retained.
- `manifest.json`: source batches, attempt-selection rule and comparison counts.

The 48 completed functional solves took 0.027-1.167 seconds each (10.020 seconds
in total, excluding worker startup and validation). Runtime figures are not a
controlled benchmark: worker counts differ, and the legacy solver uses cProfile
while the functional solver uses an ordinary elapsed-time timer.

All **79 automated tests** pass. Focused cases cover scalar-versus-functional
charging, full-battery saturation, the graph restriction, residual-driving guards,
physical reconstruction of a break 18 minutes before a common driving endpoint,
overnight disabling, old plan compatibility, algorithm identity, mixed-analysis
rejection and explicit export of unsupported methodology cases.

## Exact extension: possible direction, not yet implemented

The unresolved charging step needs a continuous family of resource vectors for
each outgoing battery level. Retaining just choice A and choice B is not generally
sufficient: a later constraint can require an intermediate trade-off.

An extension could keep the incoming SOC as an additional label parameter and
propagate the resulting piecewise-linear feasible regions. That changes the
label representation, charging extensions, feasibility checks and dominance
rules. The number of retained parameters may grow at later charging stations
unless a valid reduction is established.

Before claiming exactness for the complete problem, the methodology needs proofs
that the graph and extensions cover every necessary schedule, that the label
representation retains all relevant trade-offs, that pruning is safe, and that
the search terminates with a globally optimal result. Independent exact solutions
on small cases should also be used for validation. The current implementation
does not supply those missing proofs and deliberately reports unsupported cases.
