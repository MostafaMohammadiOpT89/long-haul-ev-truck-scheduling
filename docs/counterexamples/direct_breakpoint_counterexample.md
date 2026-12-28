# A counterexample to the direct charging breakpoint rule

> This example tests an experimental selection rule in
> [the research code](../../analysis/methodology/archived_selection.py).
> The [current functional algorithm](../../policies/labeling/functional/README.md)
> checks the station-section conditions before applying its charging rule.

Every schedule with one daily rest on this route must arrive at B with **3 kWh**. The experimental `breakpoints` rule retains 0, 2.5 and 5 kWh on the relevant interval. It takes two daily rests and finishes in 46.505 h. Adding just 3 kWh on the relevant piece at B gives 36.95 h. A continuous exact search from the origin and the lower bound below both certify this duration.

## The route

The truck starts full with a 420 kWh battery. It drives at 60 km/h, consumes 100 kWh per driving hour and charges at 1,000 kW at every station. Partial charging and synchronization with breaks and overnight rests are available. There are no customer time windows. Positions below are cumulative driving hours from the origin.

| Node | Position (h) | Activity |
|---|---:|---|
| O | 0.00 | Origin |
| P | 1.00 | Customer, 2.35 h service |
| F | 3.30 | Charger |
| G | 6.90 | Charger |
| A | 8.92 | Charger |
| U | 9.95 | Customer, 0.80 h service |
| X | 13.05 | Customer, 1.22 h service |
| B | 13.07 | Charger |
| C | 13.30 | Charger |
| E | 17.40 | Charger |
| D | 17.95 | Destination |

The model permits 4.5 h of driving and 6 h elapsed between breaks, and 9 h of driving and 13 h elapsed between daily rests. A break takes at least 0.75 h and a daily rest at least 11 h. Customer service is uninterrupted.

## Why B misses the breakpoint

Consider the label obtained by taking a break immediately before service at X. By arrival at B, 1.24 h have elapsed since the break. To take the next break at E, the driver still has 4.33 h to drive. The six-hour limit leaves **0.43 h of charging in total at B and C**.

Let *x* denote arrival energy at B in kWh and let *q* denote combined charging time at B and C in hours. Reaching E requires

$$
x+1000q \ge 433, \qquad q \le 0.43.
$$

Hence *x* ≥ 3 kWh. This is the point at which the two route constraints bind together. The direct rule at B considers C, which is only 23 kWh away. It ends its lookahead before E because B–E requires 433 kWh and a full battery holds 420 kWh. Reaching E is physically possible by charging at C. By the time the search processes C it has already selected the incoming energy at B.

## Why no other schedule can avoid this choice

**The daily rest.** The route requires 17.95 h of driving and 4.37 h of service. Zero daily rests is infeasible. Two daily rests cost at least 44.32 h including just driving and service. For a schedule with one rest, the nine-hour driving limit on each side places it between positions 8.95 and 9.00, between A and U.

**At most 3 kWh can reach B.** At least two breaks must occur strictly before A. A single break on the 8.92 h drive to A would have to occur between positions 4.42 and 4.50. Even its earliest position would require 4.42 h driving plus 2.35 h serving P before the break, exceeding 6 h. Before the daily rest, the driver spends at least 8.95 h driving, 2.35 h serving P and 1.50 h on those two breaks. The 13 h limit leaves at most **0.20 h** for charging at A. The truck can arrive there with at most 218 kWh, since G–A uses 202 kWh. A–B then uses 415 kWh. Thus *x* ≤ 218 + 200 − 415 = **3 kWh**.

**The two breaks after the rest.** By the start of service at X a first break is necessary. Even from the latest possible rest, driving to X and completing both services would take 4.05 + 0.80 + 1.22 = 6.07 h. There is no charger between the daily rest and service at X. A second break is necessary because 4.90 driving hours remain at X. At most two fit after the rest, since 8.95 h of driving, 2.02 h of service and three minimum breaks would total 13.22 h. The last break must occur strictly after C, since C–D takes 4.65 driving hours. Consequently charging at B and C consumes working time.

**The last break must cover charging at E.** Suppose it does not. Charging at A, B, C and E then takes time in addition to the four necessary breaks identified above. This remains true if an extra break is taken at A while charging, since the two necessary earlier breaks are strictly before A. To reach D from G requires 1,105 kWh, of which at most 420 kWh can be aboard when leaving G. Hence at least 0.685 h must be spent charging after G. Driving, service, the four breaks and this charging require at least 17.95 + 4.37 + 3.00 + 0.685 = **26.005 h outside the daily rest**. The two driver days together allow only 26 h. Thus every one-rest schedule must use its last break at E. The joint charging bound now applies from service at X to E and gives *x* ≥ 3. Together with the earlier upper bound, *x* = **3 kWh**.

## An attainable lower bound

From G to E the truck needs 1,050 kWh. Even a full departure from G leaves at least 630 kWh to buy at A, B and C. This takes at least 0.63 h in addition to the four necessary breaks. Every one-rest schedule therefore needs at least **17.95 + 4.37 + 3.00 + 0.63 + 11 = 36.95 h**.

The following schedule attains the bound. Serve P and take 0.75 h charging breaks at F and G, leaving each full. At A arrive with 218 kWh and charge to 418 kWh in 0.20 h. Drive 0.03 h, take the 11 h daily rest at position 8.95, serve U, and take a 0.75 h break immediately before serving X. Arrive at B with 3 kWh and charge to 420 kWh. Arrive at C with 397 kWh and charge to 410 kWh. These two purchases take 0.417 + 0.013 = 0.43 h. Arrive empty at E exactly 6 h after the break at X, charge during the final 0.75 h break, and drive the remaining 0.55 h to D.

## Numerical checks

| Search | Arrival at B (kWh) | Daily rests | Duration (h) |
|---|---:|---:|---:|
| Functional, direct breakpoints | 5 | 2 | 46.505 |
| Same search, add 3 kWh on the incoming piece at B after the break before service at X | 3 | 1 | 36.950 |
| Functional, combined station breakpoints | 3 | 1 | 36.950 |
| Continuous exact search, no warm start | 3 | 1 | 36.950 |

As a perturbation, reduce service at P to 2.349 h. This expands the one-rest arrival range to **[3, 4] kWh**. Every energy in this range is attainable by varying the charge at A and the charge at B by opposite amounts while keeping the rest at position 8.95. The feasible range still excludes all three choices at B. The direct search gives 46.504 h, while the extra level and the exact search both give 36.949 h.

The combined station rule generates 3 kWh automatically from the shared clock constraint. Its limitation on a different route is documented in [Charging before the next daily rest](multistation_breakpoint_counterexample.md). The [reproduction script](../../analysis/methodology/direct_breakpoint_counterexample.py) checks both service settings, reconstructs the schedules and validates their route, clocks, battery balances and durations. Run it from the repository root.

```sh
python -m analysis.methodology.direct_breakpoint_counterexample
```
