# Functional labeling implementation

`policies/labeling/functional/` implements *Labeling_charge_sync.pdf*, preliminary
version 7 December 2026, 19:36. Source SHA-256:
`d3e4006d587b643ba80f632816f5672036b9becfec81ca7b199722e2ad1b80bf`.
The existing implementation in `partial_recharge/` remains unchanged and is the
default. Full charging is a policy within either labeling implementation.

## Select the algorithm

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
The PDF-based `functional` solver remains unchanged and selectable.
