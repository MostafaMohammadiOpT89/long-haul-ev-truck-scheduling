# A route that requires an interior arrival energy

> This example tests an experimental selection rule in
> [the research code](../../analysis/methodology/archived_selection.py).
> The [current functional algorithm](../../policies/labeling/functional/README.md)
> checks the station-section conditions before applying its charging rule.

Every optimal schedule on this constructed route arrives at station B with **375 kWh**. The three-point functional rule retains **370, 387.5 and 405 kWh** on the relevant incoming interval. It finishes in 45.15 h. Adding 375 kWh on that interval alone recovers the optimum of 36.55 h. The experimental `breakpoints` rule derives this choice from the route.

## Route and settings

The truck starts fully charged with 1,555 kWh, travels at 60 km/h, consumes 100 kWh per driving hour (5/3 kWh/km), and charges at 100 kW at every station. Partial charging and charging during daily rest are allowed. Station locations are prescribed explicitly. The ordinary model limits apply, including 4.5 h driving and 6 h elapsed between breaks, 9 h driving and 13 h elapsed between daily rests, a 0.75 h minimum break, and an 11 h minimum rest.

| From | To | Driving (h) | Activity available or required on arrival |
|---|---|---:|---|
| O | P | 2.00 | Customer service, 1.80 h |
| P | A | 5.95 | Charging station |
| A | X | 5.20 | Customer service, 1.90 h |
| X | B | 0.15 | Charging station |
| B | C | 3.85 | Charging station |
| C | D | 0.80 | Destination |

## An optimal schedule

Drive to P, serve P, drive another 2.20 h, and take a 0.75 h break. Drive the remaining 3.75 h to A. At A take a break while charging from 760 to 910 kWh over 1.50 h. Drive 1.00 h, take an 11 h daily rest, and drive 4.20 h to X. Take a 0.75 h break immediately before serving X.

After service, drive 0.15 h to B. Arrive with 375 kWh and charge for 0.10 h to depart with 385 kWh. Drive 3.85 h to C, arriving empty. Take a break while charging 80 kWh over 0.80 h, then drive 0.80 h to D. Total duration is **36.55 h**, or **36 h 33 min**.

## Why 36.55 h is optimal

The route requires 17.95 h of driving, 3.70 h of service and at least 2.40 h of charging, since the truck needs 1,795 kWh and starts with 1,555 kWh. Two daily rests would already give 43.65 h from driving, service and rests alone. A schedule matching or improving 36.55 h must therefore take exactly one rest.

The daily driving limit places this rest between 8.95 and 9.00 cumulative driving hours from O. There is no station in that interval. Two further breaks must also be taken away from a station:

1. The 7.95 h drive from O to the first station A requires a break before A.
2. Even from the latest possible rest position, reaching X and completing its service would take at least 4.15 + 1.90 = 6.05 h. Service is uninterrupted, so a break is required by the start of service at X. The stretch from the daily rest to X contains no station.

These interruptions cannot overlap charging. Adding their minimum durations gives the lower bound

$$
17.95 + 3.70 + 2.40 + 11 + 2(0.75) = 36.55.
$$

The schedule above attains it.

## Why every optimum arrives at B with exactly 375 kWh

**At most 375 kWh.** The rest must follow at least 8.95 h of driving. Before that rest, the driver also spends 1.80 h serving P and at least 0.75 h on the break before A. The 13 h elapsed limit therefore permits at most 13 − 8.95 − 1.80 − 0.75 = 1.50 h of charging at A, even when that charge overlaps a break. A is the only charger before B. The drive to B consumes 1,330 kWh, so the arrival energy is at most 1,555 + 150 − 1,330 = **375 kWh**.

**At least 375 kWh.** After the rest the driver still has at least 8.95 h of driving and 1.90 h of service. Three breaks would push elapsed time to at least 8.95 + 1.90 + 3(0.75) = 13.10 h. Thus at most two breaks fit after the rest. The first is required by the start of service at X. Another is necessary because 4.80 driving hours remain from X to D. An optimal schedule attains the lower bound, so this second break must overlap charging. B is too early for the last break because 4.65 driving hours remain from B to D. The break must therefore be at C.

From the first break to C, the driver must fit at least 1.90 h of service at X and 4.00 h of driving into the 6 h elapsed limit. That leaves at most 0.10 h for charging at B. The B–C leg requires 385 kWh and 0.10 h supplies only 10 kWh. The truck must arrive at B with at least **375 kWh**.

## What the implementation returns

| Method | Duration | Daily rests |
|---|---:|---:|
| Functional, two endpoints and midpoint | 45.15 h | 2 |
| Functional, compute driver-constraint breakpoints | 36.55 h | 1 |
| Continuous exact search from the origin, without a warm start | 36.55 h | 1 |

The same gap persists if service at X is reduced to 1.88 h. The optimal arrival energy can then range from **373 to 375 kWh**. For any energy in that interval, vary the charge at A by the corresponding amount, keep the rest one driving hour after A, depart B with 385 kWh, and use the same downstream break at C. The 13 h limit before the rest and the 6 h limit before C both hold. The original three choices still give 45.13 h, while adding 375 kWh gives the certified 36.53 h.

On the first route, the breakpoint calculation gives 385 − 100(6 − 2.05 − 3.85) = **375 kWh**. Here 2.05 h have elapsed since the break at X by arrival at B, and driving to C takes another 3.85 h. On the shortened-service route the incoming clock reads 2.03 h. The same calculation gives **373 kWh**, which the solver selects and which also achieves 36.53 h.

Moving B 6 km towards C while keeping the original service times gives a third check. The available charging time stays at 0.10 h. The next leg now requires 375 kWh, so arrival with **365 kWh** is necessary and sufficient for an optimum. Both the breakpoint and exact searches return that arrival energy and finish in 36.55 h.

The [reproduction script](../../analysis/methodology/three_point_counterexample.py) runs all three searches on each of these routes. It checks each reconstructed schedule against the route, battery balance, driver clocks and total duration. From the repository root, run:

```sh
python -m analysis.methodology.three_point_counterexample
```
