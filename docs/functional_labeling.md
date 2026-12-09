# Functional labeling implementation

`policies/labeling/functional/` implements *Labeling_charge_sync.pdf*, preliminary
version 7 December 2026, 19:36. Source SHA-256:
`d3e4006d587b643ba80f632816f5672036b9becfec81ca7b199722e2ad1b80bf`.
The existing implementation in `partial_recharge/` remains unchanged and is the
default. Full charging is a policy within either labeling implementation.

## Select the algorithm

For the current manuscript's conditional exactness method, run:

```powershell
.\.venv\Scripts\python.exe main.py --instance short_cl1_cu2 --method partial --labeling-algorithm functional --charging-fallback structural
```

`structural` requires partial charging, daily-rest charging enabled, and the
manuscript's driving/service bounds between every consecutive pair of stations.
It checks those conditions before solving, discards incompatible charging
intervals using the proved coverage by ordinary extensions, and applies the
charging REF even at stations passed without charging. It does not sample arrival
energies. Results record `solution_class="conditional_exact"`, completion status,
the checked conditions, and the number of discarded intervals. The implementation
uses floating-point arithmetic and independently replays each returned schedule.
The existing default settings and saved plans retain their previous solver choice.

The earlier functional modes remain selectable:

```powershell
.\.venv\Scripts\python.exe main.py --instance short_cl1_cu2 --method partial --labeling-algorithm functional
.\.venv\Scripts\python.exe define_experiments.py --labeling-algorithm functional --output experiments/plans/paper_functional.json
.\.venv\Scripts\python.exe run_experiments.py experiments/plans/paper_functional.json --batch functional_01
```

Alternatively, edit `LABELING_ALGORITHM` in `main_parameter_settings.py`. Saved
plans retain their own choice. Old plans without the field still select legacy.
Do not mix implementations in a paper-analysis dataset.

New functional jobs default to `charging_fallback="sample"`, configured in
`main_parameter_settings.py`. On an unsupported incoming interval, this evaluates
its lower end, midpoint and upper end with the scalar charging REF. Outgoing SOC
remains continuous for each retained choice. The returned schedule is physically
validated, but the search is heuristic if this fallback was used.
`--charging-fallback stop` retains strict PDF behavior. Plans generated before
this setting was introduced still mean `stop`; regenerate them to enable sampling.
The setting is part of the run identity. Initial development validation focused
on partial charging with overnight synchronization enabled.

Use `--charging-fallback breakpoints` to also retain incoming levels calculated
from downstream driver limits. The three-point setting remains available to
reproduce the paper experiments.

The option `--charging-fallback multistation` also considers purchases at any
intervening stations up to a target route node reached before the next break
or daily rest. For partial charging at equal power, let $Q$ be total energy
needed to reach the target, $B$ the capacity, $x$ incoming energy and $h$
eligible overlap at the current station. Provided every gap between charging
opportunities fits one battery, choose a current departure target of
$\min(B,Q)$. Purchases further along the stretch then require
$\rho\max(0,Q-B)$ hours. The least total uncovered charging time is

$$
\max(0,\rho(\min(B,Q)-x)-h)+\rho\max(0,Q-B).
$$

Buying at the current station up to that target exploits any overlap and
minimizes later purchases. All subsequent purchases advance both elapsed
clocks. At the current station the reset clocks follow the usual synchronized
charging rule. Applying the driver windows to this continuation yields the
new incoming candidates. For full refills, the later energy purchased up
through the last refill equals consumption from the current station to that
refill. The earliest reachable last refill within one battery of the target
minimizes this quantity.

This rule [derives the 3 kWh arrival](direct_breakpoint_counterexample.md).
A [second route](multistation_breakpoint_counterexample.md) shows why energy
needed after the next daily rest can still determine the optimal arrival at
a station before it. Both breakpoint settings are heuristic when invoked.

### Breakpoints from an uninterrupted continuation

At a station, consider a downstream route node reached before the next break,
rest or charge. Account for every intervening drive and customer service,
including service at the target. Let `Y` be the energy needed for these drives,
or the battery capacity when applying the full-charge extension. For incoming
energy `s`, charging rate `1/rho` and available overlap `h`, the least
additional elapsed charging time is `max(0, rho*(Y-s)-h)`.

Substitute this expression into the time and driver windows. Driving clocks
increase by driving alone. Elapsed clocks also include service and, for clocks
that are still running during charging, the additional charging time. On an
affine incoming piece these windows reduce to linear inequalities in `s` by
checking both terms of the maximum. Keep the ends of the feasible interval
and the point `Y-h/rho` if it lies inside. They include an earliest arrival
for this particular direct trip with the least required charge. The search
then extends each candidate over its full feasible outgoing energy range.

This calculation covers each downstream node reachable in one uninterrupted
stretch. The [two-station counterexample](direct_breakpoint_counterexample.md)
shows that this rule can lose the global optimum. Two purchases share the
same elapsed-time budget before a break, and the break station lies beyond
one battery's range. Their combined energy requirement defines a breakpoint
at the earlier station.
For a fixed complete sequence of activities, fixing the charging and
synchronization regimes gives a linear program in the driving increments
and charging quantities. A bounded feasible program has an optimal vertex.
Its incoming energy at a station can depend on constraints several activities
later. This gives a finite characterization in principle. A forward rule
that keeps selected energy levels also needs to show that it generates such
a witness and that its other extensions and dominance tests preserve it.
The [worked example](three_point_charging_counterexample.md) compares the
three-point, breakpoint and exact searches on the same routes.

## Mapping to the methodology

| PDF | Implementation |
| --- | --- |
| Figure 1 | `network.Route.activity_arcs`; only `s -> fit`, no `s -> dull` |
| Table 3 | `Solver.start`, `drive`, `regulate`, `visit` |
| Tables 4-5 | `charge_interval` and `Solver.regulate` |
| Equations (14)-(24) | `Curve`, `window`, `residual` in `resources.py` |
| Equations (38)-(44), repeated as (50)-(53) | `charge_interval` |
| Physical rewind guard, page 7 | `restrict_leq`, uninterrupted driving suffix and schedule replay |
| Fixed synchronization regime, page 10 | split at resource knots and inspect the actual preceding stop |

The resource functions are analytic: `max(a, b + rho*S)`. Supported extensions
are continuous; the optional fallback samples only unsupported incoming choices.
Charging partitions at every actual resource knot; it does not assume the
three-interval bound extends to routes with intervening customer service.
Energy for an entire route leg is reserved on its start arc. Regulatory
limits are temporarily relaxed at intermediate nodes and enforced on route-node
visits. A modified break/rest rewinds only within uninterrupted driving; the
export reconstructs its physical position. Customer service has its stated
duration; charging stations add no service time. The one-week horizon is 168 h,
as specified in the main paper.

For partial charging, zero charging is represented by the charging REF and its
non-dominated selections; no bypass arc is added. For full charging, the choices
are passing without charging or charging to full. Overnight-disabled scenarios
set the rest overlap to zero and do not reclassify a rest as a break.

Table 4 keeps reset elapsed clocks at zero even when charging exceeds the minimum
break/rest duration. Consequently that charging extends the interruption. This
differs from the legacy implementation's treatment of the uncovered charging
time. Output conventions are explained in [result_files.md](result_files.md).

There is also a separate legacy restriction: in its unsynchronized charging
branch, both departing SOC endpoints are set to full capacity even for the
partial policy. The PDF-based and exact solvers allow partial charging without
an overlapping break/rest. Consequently improvements over the legacy archive
cannot be attributed solely to the exact search or to the extended-break clocks.

The PDF does not give an explicit dominance rule. The implementation uses a
conservative comparison at the same graph state and remaining distance: for
every represented SOC, a dominating label must offer at least that SOC, no larger
temporal/regulatory resources, at least as much available driving suffix, and the
same synchronization availability. The search lower bound adds unavoidable
remaining driving and service time. Suffix and synchronization checks deliberately
retain alternatives which a resource-only comparison could remove unsafely.

## Current limitation: an uncovered charging trade-off

The derivation on pages 10-15 assumes a restricted activity pattern between
charging stations and requires the slope condition (36)/(49). In words, it needs
one incoming battery choice that is no worse for *every* resource after charging.
Customer service followed by a break can violate that condition. One incoming
choice then preserves more driving time before daily rest, while another
preserves more working time before the next break. Both choices may matter.

The solver checks this condition. In `stop` mode, failure stops the run with
`termination_status="unsupported_methodology"`, `status="error"`, and
`feasible=null`. It records the exact incoming functions and recent activities
in `solver_details.methodology_diagnostic`. In `sample` mode it continues with
three incoming choices, retaining the first diagnostic and counting affected
intervals. `charging_fallback_used=true` and `solution_class="heuristic"` apply
to the whole run if any frontier was sampled, even if its winning path later
avoids that particular branch. Failure to find a schedule after sampling is
reported as `heuristic_no_solution`, not proved infeasibility.
The breakpoint mode uses the same reporting conventions.

The short-instance tests reach this case in `short_cl3_cu5_Balanced` and
`short_cl3_cu10_Balanced`, with partial charging and either setting of overnight
availability. Full charging does not create the same continuous incoming SOC
families in these tests. See the separate [development validation report](functional_labeling_validation.md)
for a numerical example and comparison results.

## The separate exact extension

At the uncovered station, fixing the outgoing battery level does not determine
a single resource vector: a whole interval of incoming battery choices can be
mutually non-dominated. Keeping just its endpoints is not generally sufficient;
later limits may require an interior choice.

`--labeling-algorithm exact` now selects a separate implementation which keeps
the complete joint resource set, including these interior charging choices.
It projects onto seven current resources with predecessor witnesses, so its
dimension does not grow with every station. It uses pointwise maximal physical
driving and immediate interruptions, without the PDF's rewind representation.
See [the exact algorithm](exact_labeling.md) for its scope, completeness,
dominance and lower-bound arguments, numerical tolerances and independent tests.
