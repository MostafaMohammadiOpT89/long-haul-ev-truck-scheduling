# Charging decisions through local bound updates

[Appendix text](../../manuscript/functional-results/chapter-4-functional-exactness/conditional-bounds.tex)
 · [Label extensions](../../analysis/methodology/bound_selection.py)
 · [Bound operations](../../analysis/methodology/interval_bounds.py)
 · [Tests](../../tests/test_bound_selection.py)

Each ordinary label associates a battery energy with one vector of clocks.
At a conflicting station there can be multiple incomparable clock vectors for
the same departure energy. The extension below keeps an interval conditional
on the current resources. It still follows one activity sequence at a time.

## Three examples you can do by hand

1. **[The 375 kWh example](three_point_charging_counterexample.md).** Let
   x and y be the arrival and departure energies at B. Driving to C requires
   y ≥ 385. Reaching C before the break deadline permits charging at most
   10 kWh, so x ≥ y − 10. Completing the route that day requires x ≤ 375.
   Comparing that lower bound and upper bound gives y ≤ 385. Hence y = 385
   and x = 375. At an earlier step, recording only x in [375, 405] and y
   in [385, 415] would also admit the impossible pair (375, 415).
2. **[Two successive stations](direct_breakpoint_counterexample.md).**
   Write q and r for the purchases at B and C. The elapsed clock implies
   q + r ≤ 430 kWh. Reaching E requires x + q + r ≥ 433 kWh.
   Comparing r ≥ 433 − x − q with r ≤ 430 − q cancels q and gives x ≥ 3.
   The earlier daily limit imposes x ≤ 3. With slightly less service it
   imposes x ≤ 4. No extra rule about two successive stations is needed.
3. **[Energy needed after another daily rest](multistation_breakpoint_counterexample.md).**
   At an optimal duration the second rest must start at or after driving
   position 17.20. The break clock therefore permits at most 10 kWh combined
   at B and C, and there is no further charger. The 930 kWh energy
   requirement gives x ≥ 920. Ending empty implies x ≤ 930. All intermediate
   levels are possible. A clock reset must preserve its restrictions on
   the other resources. Deleting the old clock before comparing its bounds
   would lose that information.

These are deductions on the relevant activity sequences. The search itself
branches over eligible sequences and never prespecifies the needed level.

## The single rule

For a value u that disappears in an extension, separate its lower bounds
from its upper bounds. They can depend on the remaining resources.

    u ≥ L1, u ≥ L2, u ≤ U1, u ≤ U2
           ↓
    L1 ≤ U1, L1 ≤ U2, L2 ≤ U1, L2 ≤ U2

Copy restrictions that do not involve u unchanged. This is Fourier–Motzkin
elimination. The four comparisons say exactly that a common u exists.
During traceback choose any point of [max(L1,L2), min(U1,U2)] using the
now-known current resources. Reverse multiple eliminations in reverse order.
For an equality, direct substitution suffices. Opposite slopes by themselves
do not require splitting. A split is required when the update changes, for
example where charging starts extending the break.

The implementation uses hours for each clock and stores battery energy
divided by charging power, also in hours. The current coordinates are time,
the four driver clocks and energy. During charging one temporary coordinate
is the charging duration. For an interruption it is the residual driving
from the stop to the leg end. It becomes the new elapsed time since break.
All earlier decisions live only in predecessor records. There is no list
of past charging variables in the current label.

On an exceptional branch the position is the common end of the leg.
Driver clocks there can be provisional until the visit. For a stop with
residual driving u, the actual driver clocks are the provisional clocks
minus u. After the stop, the reset clocks equal u at the common end.
This also forces any subsequent stop on the leg to have residual ≤ u.
A station overlap is available only when the interruption is at that
station. The two charging branches meet at the duration of the overlap.
The normal functional search is unchanged on other branches.

To read the time bound, make a copy and remove the four clocks and energy.
The smallest remaining time is a lower bound, and at the destination it is
the optimal time for that sequence. Keep the full original bounds while
extending partial labels. The usual incumbent and remaining-work bounds
allow branches that cannot improve the incumbent to be discarded.

## Scope and validation

The exactness argument assumes the paper's prescribed route, linear partial
charging with constant power, uninterrupted service, no customer time windows,
zero station service, fixed limits and a finite horizon. It allows daily-rest
charging to be disabled by also preserving an immediate interruption after a
charge. The proof assumes exact arithmetic. The implementation uses integer
coefficients for inequalities and floating-point right-hand sides.

Only exceptional intervals use the enlarged representation. A label has six
continuous resource coordinates, but the number of inequalities can grow.
The code substitutes equalities, retains the strongest parallel bounds and
removes restrictions already implied by individual bounds. There is no
a priori guarantee of a small number of inequalities or a faster search.

| Check | Result |
|---|---:|
| 19 constructed + 300 generated cases, seed 1106 | 319 / 319 matched |
| Same 19 + 300 more generated cases, seed 2718, postponement disabled | 319 / 319 matched |
| Current 43 benchmark routes, daily-rest overlap on and off | 86 / 86 matched saved results |

Counting the 19 common examples once gives 619 cases. Of these, 483 fail a
station-section bound and 103 are infeasible. The independent comparison
uses a separate continuous solver without an incumbent, checks its lower bound
and replays both feasible plans. Its tolerance is 0.000001 hours. The largest
simplified label observed in either batch contained 29 inequalities, counting
both signs of each equality. The benchmark comparison uses archived times
instead. All 38 conflicting benchmark intervals were covered locally.

Run from the repository root.

    python -m analysis.methodology.check_bound_selection --random 300
    python -m analysis.methodology.check_bound_selection --random 300 --seed 2718 --no-postpone
    python -m analysis.methodology.check_bound_selection --benchmark
    python -m pytest tests/test_bound_selection.py -q

The checker needs the reference solver. The bound extension itself uses
standard Python only. A regression test runs the 375 kWh example without
site packages. Results are written under output/executions/bound_selection.
