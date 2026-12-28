# Can we split the label at B?

> This is a [research experiment](../../analysis/methodology/reactive_split.py).
> The [current functional algorithm](../../policies/labeling/functional/README.md)
> handles covered intervals through ordinary extensions.

The [original route](three_point_charging_counterexample.md) can be solved by
reopening the arrival label at B when the six-hour limit interrupts the drive
to C. The existing label fields suffice for that retry. A finite split decided
at B using only the prefix cannot guarantee an optimum for every continuation.

## What the label retains

On the branch with a break immediately before service at X, the solver carries
the entire 300 to 475 kWh interval into B. The resource breakpoints give three
pieces. On the middle piece, from 370 to 405 kWh, every extra kWh on arrival at B
costs 0.6 minutes at A. The daily rest then starts 0.6 driving minutes earlier
along the road, so that much more driving has occurred since the rest. The
break before service at X keeps the elapsed time since that break fixed at
123 minutes on arrival at B.

Consider just the departures with 385 kWh. Charging more at A means charging
less at B. Each of these departures occurs at 31 h 06 min.

| Arrival at B (kWh) | Charging at B (min) | Daily driving remaining (min) | Time to six-hour limit (min) |
|---:|---:|---:|---:|
| 370 | 9 | 282 | 228 |
| 375 | 6 | 279 | 231 |
| 380 | 3 | 276 | 234 |
| 385 | 0 | 273 | 237 |

Reaching C takes 231 driving minutes. Finishing via C takes 279 driving
minutes. Only the 375 kWh arrival satisfies both requirements without an
additional interruption. This comparison explains the optimum in hindsight.

Every point between the rows is attainable. In a single outgoing label, the
energy 385 kWh indexes one vector of clocks. Splitting at 375 leaves the same
opposing slopes on both sides, even though retaining the boundary itself
solves this instance. Splitting the departure interval also leaves only
finitely many vectors at 385 kWh for any finite number of ordinary labels.

## Why no finite choice made solely at B covers every continuation

Keep everything through B fixed. Add a customer Y one driving hour after B,
on the way to C. Give Y any service duration from zero to three minutes,
denoted by *s*. Shorten the drive from C to D by exactly *s* minutes.
The total drive from B to C stays at 231 minutes. Power is 100 kW.

The following bounds hold for the entire family, in minutes.

* Driving takes 1,077 − *s*, service takes 222 + *s*, and the required charge
  takes at least 144 − *s*. Driving and service alone with two daily rests
  would take 2,619 minutes. One daily rest is unavoidable.
* With one daily rest, its position must be between 537 − *s* and 540
  cumulative driving minutes. No charger lies there. One break is needed
  before A. A further break is required by the start of service at X because
  even from the latest rest, reaching and serving X takes 249 + 114 minutes.
  Neither break can overlap charging. Including the rest and these two breaks
  gives the lower bound of 2,193 − *s* minutes.
* The first day allows at most 780 − (537 − *s*) − 108 − 45 = 90 + *s*
  minutes at A. This bounds arrival energy at B from above by
  375 + 100 × *s* / 60 kWh.
* After the rest, three breaks would require at least
  (537 − *s*) + (114 + *s*) + 135 = 786 minutes, exceeding the 780-minute
  day. The second break after the rest is necessary because more than 270
  driving minutes remain from X. To attain the lower bound it must overlap
  charging. B is too early, with 279 − *s* driving minutes left, so it must
  occur at C.
* The six-hour clock then permits at most 360 − 114 − 9 − 231 − *s* =
  6 − *s* minutes of charging at B. Reaching C requires 385 kWh. This gives
  the same bound on arrival energy at B from below, and forces departure
  with exactly 385 kWh.

The bound is attainable. In the original optimum, move *s* minutes of
charging from B to A, take the daily rest *s* driving minutes earlier, serve
Y, and shorten both charging at C and the final drive by *s*. The charge at
C still covers the 45-minute break. Hence the necessary arrival energy ranges
continuously from 375 to 380 kWh for a fixed departure energy. The driver
clocks, too, are forced by equality in the two bounds. No finite set of
ordinary forward labels chosen solely from this prefix can cover them all.
This argument permits algorithms that revisit earlier labels.

## A retry during the search

The [experiment](../../analysis/methodology/reactive_split.py) uses the existing
parent links. When the six-hour limit stops a drive short, it checks the last
unsynchronized charging extension. For the original route the 370 kWh branch
stops three minutes short of C. The retry uses that observed shortfall to
identify a new arrival energy within the original piece. It extends 375 kWh
as a singleton through the usual charging and driving rules, retaining all
previously generated alternatives. It reads no later route legs for this
decision. The experiment leaves the solver's normal queue priorities and
feasibility checks in place.

Run `python -m analysis.methodology.reactive_split` from the repository root.
The script validates the reconstructed schedules and compares against the
continuous exact solver with its lower bound. The original route and six
variations all match. The last two checks show why this particular retry
does not establish general exactness.

| Route | Retry (h) | Exact (h) |
|---|---:|---:|
| Original | 36.55 | 36.55 |
| [Another station before the binding limit](direct_breakpoint_counterexample.md) | 46.505 | 36.95 |
| [Energy needed beyond a daily rest](multistation_breakpoint_counterexample.md) | 56.55 | 56.40 |

The original A to B section has 5 h 21 min of driving and 7 h 15 min including
service. It exceeds both station-section bounds in Section 3.3.5. This test
concerns what happens when those assumptions are relaxed.
