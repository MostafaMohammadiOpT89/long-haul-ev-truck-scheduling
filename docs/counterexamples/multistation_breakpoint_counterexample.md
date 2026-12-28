# Charging before the next daily rest

> This example tests an experimental selection rule in
> [the research code](../../analysis/methodology/archived_selection.py).
> The [current functional algorithm](../../policies/labeling/functional/README.md)
> checks the station-section conditions before applying its charging rule.

The experimental rule that combines charging at successive stations recovers the [3 kWh example](direct_breakpoint_counterexample.md). On the following route it takes **56 h 33 min**. An optimal schedule takes **56 h 24 min**. Its arrival energy at B must be in **[920, 930] kWh**.

## Route

Positions are cumulative driving hours from the origin. The truck starts full with a 2,500 kWh battery, uses 100 kWh per driving hour, and can charge partially at 100 kW. Daily-rest charging is enabled. The driving and elapsed limits are 4.5 and 6 h between breaks, and 9 and 13 h between daily rests. Breaks take 0.75 h and daily rests take 11 h. Customer service is uninterrupted.

| Node | Position (driving h) | Activity |
|---|---:|---|
| O | 0.00 | Origin |
| P | 2.00 | 2.50 h service |
| A | 7.95 | Charger |
| U | 10.00 | 0.65 h service |
| X | 12.90 | 1.60 h service |
| B | 16.90 | Charger |
| C | 17.00 | Charger |
| D | 26.20 | Destination |

## An attainable lower bound

The route entails 26.20 h of driving and 4.75 h of service. At least two daily rests are necessary. With three, driving, service and rests alone require 63.95 h. In any two-rest schedule the rest positions satisfy

$$
8.20\le r_1\le9.00,\qquad 17.20\le r_2\le18.00.
$$

This follows from the nine-hour driving limit on each of the three days. Both rests occur on the road. Three further breaks must occur away from chargers:

1. Before A, since the driver has already driven 7.95 h on arrival there.
2. Between the first rest and the start of service at X. Even from position 9.00, driving and completing service at U and X would take $3.90+0.65+1.60=6.15$ h.
3. After the second rest, since at least 8.20 driving hours remain, without a charger.

The truck must buy at least $2620-2500=120$ kWh. This takes 1.20 h and cannot overlap the two rests or these three breaks. Thus every schedule takes at least

$$ 26.20+4.75+22+3(0.75)+1.20=\mathbf{56.40\ h}. $$

One schedule attains the bound. Serve P, take a break at position 3.50, and take a charging break of 1.10 h at A, buying 110 kWh. Rest at 8.55, serve U, and break immediately before serving X. Arrive at B with 920 kWh, buy 10 kWh there, pass C and rest at 17.20. Drive the last 9 h with a break halfway. The final energy is zero.

## Why every optimum needs an interior arrival level

A first day with a single break would require that break between positions $r_1-4.5\ge3.70$ and 4.50. Reaching it after serving P requires at least $3.70+2.50=6.20$ h. The first day therefore needs a second break. At the lower bound this additional break must overlap charging at A, the only first-day charger. This uses at least 0.75 of the 1.20 charging hours. The remaining 0.45 h cannot cover another whole break.

Hence the break before service at X is the last clock reset before the second daily rest. From the start of service at X until that rest, the driver spends at least 1.60 h serving X, 4.00 h driving to B and 0.30 h driving beyond B. The two stations B and C share at most $6-1.60-4.00-0.30=0.10$ h of charging, or 10 kWh.

Yet B to D uses 930 kWh. If $x$ is arrival energy at B, energy balance gives $x\ge930-10=920$. Attaining the time bound requires buying exactly 120 kWh on the route and finishing empty, hence $x\le930$. Every value in the interval is attainable. In the schedule above, move any amount from 0 to 10 kWh of the purchase at B back to A. The first day still lasts at most $8.55+2.50+0.75+1.20=13$ h before its rest.

## What the forward rule sees

At B, the relevant incoming piece spans [885, 945] kWh. The next station C is reachable before a clock reset and takes only 10 kWh to reach. Even the lower endpoint has enough for that stretch. D cannot be reached before a reset. The local calculation therefore adds no interior boundary beyond the existing midpoint. Its choices on that piece are 885, 915 and 945 kWh. The 920 kWh threshold comes from combining the time **before the rest** with energy needed **through to D**. Allowing charging at any number of stations on the current stretch still leaves out that dependency.

| Search | Arrival at B (kWh) | Duration (h) |
|---|---:|---:|
| Functional, combined station breakpoints | 945 | 56.55 |
| Same rule, add 920 kWh on the [885, 945] piece at B | 920 | 56.40 |
| Continuous exact search from the origin | 920 | 56.40 |

The exact search also returned a lower bound of 56.40 h. The [reproduction script](../../analysis/methodology/multistation_counterexample.py) solves all three versions and validates each schedule. From the repository root run `python -m analysis.methodology.multistation_counterexample`.
