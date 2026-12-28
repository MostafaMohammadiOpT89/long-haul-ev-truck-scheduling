# Keeping charging choices when the driver limits disagree

The [appendix text](../../manuscript/functional-results/chapter-4-functional-exactness/deferred-selection.tex)
and [research implementation](../../analysis/methodology/deferred_selection.py)
use the functional algorithm up to an unresolved charging decision.
The production policies and saved experiment results are unchanged.

## What happens at B

A functional label represents one sequence of activities. At B it still
represents every arrival energy in the interval. The difficulty occurs when
extending it past B. For the same departure energy, two arrivals can have
different driver clocks, with neither better on both clocks.

On the [original route](three_point_charging_counterexample.md), let x denote
arrival energy at B and y departure energy, in kWh. The middle interval gives
370 ≤ x ≤ 405 and x ≤ y ≤ 1,555. There is no overlap at B.
For this sequence the two relevant resources after charging, in minutes, are

- Remaining daily driving = 282 − 0.6(x − 370).
- Remaining elapsed time until a break = 237 − 0.6(y − x).

Fixing y = 385 would leave a continuum of trade-offs. The algorithm keeps
**both x and y variable**. The following steps describe a single successful
sequence. The search explores other sequences too.

| Activity or constraint | Consequence | Remaining x (kWh) |
|---|---|---:|
| Arrive at B | The original functions are affine on this interval. | [370, 405] |
| Leave with enough energy to reach C | y ≥ 385, and y may exceed 385. | [370, 405] |
| Take the next break at C and synchronize charging | The drive takes 231 min, so y − x ≤ 10. | [375, 405] |
| Reach D without a further daily rest | The drive from B to D takes 279 min, so x ≤ 375. | {375} |

Thus y = 385 and the truck buys 10 kWh at B. These are projections of the
joint constraints. **Keeping the projected interval alone would lose the
relation y − x ≤ 10.** Traceback uses the chosen x to recover the earlier
charge at A and the location of the first daily rest.

The [varying-service family](reactive_split.md) keeps the route through B
identical and changes only later data. It forces an optimal x anywhere from
375 to 380 kWh, all for the same y. A predetermined finite list of x values
at B cannot handle every continuation. A split based on later constraints
can do so.

## The local cut

Let m be the number of breaks since the last daily rest. The shortcut applies
when m is positive and there has been no intervening charging decision. Let
D(x) and E(x) be the two daily clocks. Removing those breaks gives D(x) hours
driving and E(x) − 0.75m hours elapsed since the rest. Test both against 4.5
and 6 hours respectively, using the shared parameters in the implementation.
Where both tests hold, ordinary labels can reach this station and take one
break here with no worse resources. This argument uses uninterrupted customer
service, constant travel times, and no customer time windows.

The two tests are nondecreasing in x. On each affine interval their
intersection is empty, the entire interval or a lower portion. The latter
case requires one cut. An equality can be retained in both parts. The
[test suite](../../tests/test_deferred_selection.py) includes a genuine
interior cut, checked against the same search with postponement disabled.
In generated case new-31, the conflicting arrival interval is
[471.09, 513.59] kWh. The driver can delay the break for arrivals up to
476.09 kWh. Only [476.09, 513.59] kWh needs further consideration.

## How the remaining choices are represented

For each unresolved arrival interval, store the ordinary predecessor and
the entire interval. Finish the ordinary search to obtain an upper bound
if possible. Its first destination alone does not settle the postponed work.
The lower bounds on the remaining ordinary queue still apply. Even if the
ordinary search fails to reach the destination, process the retained intervals.

A continuation fixes one sequence of activities. Each extension appends
linear constraints. The choices are the original arrival energy, subsequent
charges, uncovered charging times when applicable and driving durations
before interruptions. A break or rest can occur anywhere on a leg, including
at either end. Choosing to overlap requires the last eligible interruption
to be at that station. Its reset elapsed clock must still be zero.

In the code all decisions are in hours. The first variable is the time to
charge from the interval's lower endpoint to x. A charge taking p hours
increases the scaled energy by p. The additional time u satisfies u ≥ 0 and
u ≥ p − h for overlap h. Reducing u to its minimum cannot violate an upper
limit or reduce the battery. With no overlap we simply use u = p.

Intermediate linear programs test feasibility and give lower bounds.
Children inherit all constraints, never the optimizing point. Route time
plus remaining driving and service is a lower bound. For each clock, divide
a lower bound on its current usage plus remaining applicable work by its
limit, round up and subtract one. Clamp at zero. If the daily clocks require
at least R rests and the two break clocks require at least K interruptions,
the additional interruption time is at least 11R + 0.75 max(0, K − R)
hours. Any extra rest costs at least as much as the break it replaces.
The implementation also checks range to the next charging opportunity,
ignoring any intervening service stops.

Only the destination optimizer chooses the physical charge amounts. The
optimal arrival range reported by the checker is the minimum and maximum x
at the optimal time **for the selected activity sequence**. Other optimal
sequences need not have the same range. The search is designed to preserve
at least one optimum, not to enumerate all tied schedules.

## Numerical checks

The [checker](../../analysis/methodology/check_deferred_selection.py)
compared the search against the separate continuous labeling solver started
from the origin without a supplied incumbent. It checked the lower bound and
replayed both schedules when feasible. The saved paper results were used
only in the separate benchmark check.

| Case | Ordinary search alone (h) | With deferred selection (h) | Optimal x at B (kWh) |
|---|---:|---:|---:|
| Original | 45.150 | 36.550 | 375 |
| Roadside break, daily-rest charging disabled | 46.200 | 36.550 | 375 |
| [Charging at B and C](direct_breakpoint_counterexample.md) | 46.505 | 36.950 | 3 |
| Same route, 3.6 seconds less service | 46.504 | 36.949 | [3, 4] |
| [Energy needed beyond a rest](multistation_breakpoint_counterexample.md) | 56.550 | 56.400 | [920, 930] |
| Two copies joined at a charger | 92.650 | 88.650 | 375 at both visits |

The ordinary column is a diagnostic incumbent obtained by leaving the
unresolved intervals aside while retaining their endpoints. The production
algorithm checks its scope before solving. The numbers in this column are
not production results for out-of-scope instances.

- The 19 constructed cases and 300 generated cases (seed 1106) all agreed
  within 0.000001 hours. Of the 319 cases, 249 exceeded at least one section
  bound, 138 encountered conflicts and 50 were infeasible. Partial cuts
  occurred in 43 cases. The deferred search solved at least one linear
  program in 80 cases and improved the ordinary incumbent in 20.
- Repeating all 319 cases with postponement disabled gave the same
  objective or infeasibility on every case. The local cut reduced the
  number of linear programs from 6,770 to 6,730 and the number of cases
  needing them from 86 to 80. Most of the work was in the two repeated
  examples. The cut alone cannot resolve those conflicts.
- On the current 43 benchmark routes at 60 km spacing, 500 kWh, 350 kW and
  1.49 kWh/km, both daily-rest settings reproduced the saved route times.
  The local test covered all 30 conflicting intervals with daily-rest
  charging enabled and all 8 with it disabled. None of the 86 runs needed
  a continuation linear program.
- The constructed repeated route with 1.37 minutes of additional service
  on the second copy required 375 and 377.283333 kWh at the two arrivals.
  There were 2,542 feasibility or bound solves, with up to 21 variables,
  compared with 10 solves and up to 5 variables on the original route.
  The repeated example took about 2.9 seconds versus 0.7 seconds for the
  separate continuous solver in this run. The extension has no general
  speed guarantee. An early conflict can leave exponentially many activity
  sequences. The finite horizon bounds the number of interruptions.

The proposition is an exact-arithmetic result under the stated model.
The implementation uses floating point and SciPy HiGHS. A timeout leaves
the search incomplete. The numerical comparisons are regression checks.

## Reproduction

Run from the repository root with the project dependencies installed.

    python -m analysis.methodology.check_deferred_selection --random 300 --seed 1106 --output output/executions/deferred_selection/verified
    python -m analysis.methodology.check_deferred_selection --benchmark
    python -m pytest tests/test_deferred_selection.py -q

Use --no-postpone to send every incompatible interval directly to the
continuous continuation. The comparison CSVs are local experiment outputs.
