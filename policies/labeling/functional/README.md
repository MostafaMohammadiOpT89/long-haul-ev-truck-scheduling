# Functional labeling for truck-driver scheduling

The goal is to finish a prescribed route as early as possible. The customer order
is fixed. The algorithm decides when to drive, serve customers, take breaks or
daily rests, and how much energy to buy at each charging station.

## Run a scenario

From the repository root, choose a charging policy and whether the truck may charge
during a daily rest. These are independent settings.

| Charging policy | Daily-rest charging | Command |
|---|---|---|
| Partial | On (default) | `python main.py --method partial --rest-charge-sync` |
| Partial | Off | `python main.py --method partial --no-rest-charge-sync` |
| Full | On | `python main.py --method full --rest-charge-sync` |
| Full | Off | `python main.py --method full --no-rest-charge-sync` |

Both policies allow the truck to pass a station. Under full charging, a positive
charge must fill the battery. Partial charging also allows smaller purchases.
Both permit charging during breaks. Switching off daily-rest charging keeps the
daily rest itself and its clock resets. A daily rest cannot then be counted
as a break to obtain 45 minutes of charging.

For a single run in an editor, set `METHOD` in [main.py](../../../main.py) and use
`SCENARIO = Scenario(rest_charge_sync=False)` to switch off overnight charging.
`Scenario()` reads the defaults in [main_parameter_settings.py](../../../main_parameter_settings.py).
The default labeling algorithm is `functional`. The synchronization horizon
`t_sync_hours` applies only to the driver heuristic.

## What is a partial label?

A **label** describes one sequence of activities up to a particular position
in the network. It is partial because the driver still has a route to finish.
**Partial charging** is a separate concept. It means a charging stop can end
before the battery is full.

For example, the activity sequence might be

> Drive to A → take a break at A → charge during that break → drive to customer X.

One label can represent many schedules with this sequence. Charging amounts,
durations and the locations of interruptions can vary. Each energy value in the
label's interval gives **one consistent set of driver clocks and route time**.
A separate activity sequence has its own predecessor chain. Splitting an interval
can also create several labels for the same sequence.

The [Label definition](resources.py)
stores the following information.

| Fields | What they mean |
|---|---|
| `node`, `state` | Route index and activity state. On a leg the index identifies its starting node. |
| `time_to_next` | **timeToNext** in hours, measured from the common road position to the next route node. |
| `lower`, `upper` | Minimum and maximum available energy in kWh on this label. Equal bounds represent one energy. |
| `resources` | Five functions giving route time and the driver clocks at the chosen energy. |
| `suffix` | Uninterrupted driving available for placing a break or rest earlier along the leg. |
| `sync_kind` | A preceding break or rest that might overlap charging if it occurred at this station. |
| `parent`, `action` | Previous label and the activity used to reach this one, including the information needed for traceback. |
| `dead` | A better label has superseded this queued label. |

## The parameter-free activity network

[Route preparation](../../../common/route.py) places stations at fixed distances
from the origin before any policy runs. At a customer on a station, the station
comes first and the drive to service takes zero time.
[network.py](network.py) converts these stops into a route and builds
`activity_network(route)`. Every leg has two intermediate nodes, **fit** and
**dull**. A fit driver may drive. A dull driver must take a break or rest
before driving again, but can visit the next node if already there.

```mermaid
flowchart LR
    O["Origin or customer"] -->|Start| F((Fit))
    S["Charging station"] -->|Charge then start| F
    F -->|Drive| D((Dull))
    D -->|Break| F
    D -->|Daily rest| F
    F -->|Visit| V["Next route node"]
    D -->|Visit| V
```

The two incoming arrows to fit show alternative starting node types. A specific
leg has only one of them. Both visit arcs require zero remaining driving time.
The destination has no outgoing arcs.

The network is **parameter-free** because a single activity arc covers all
admissible durations or charging amounts. The resource extension determines
which choices are feasible for a given label. The search follows these same
arcs. Inspect `route.activity_arcs` for readable triples or `algorithm.network`
for the outgoing arcs at each position.

**A break immediately after service is still possible.** The path is
customer → start → fit → drive for zero minutes → dull → break → fit.
The direct start from the customer to dull was redundant. A zero-minute drive
uses no time or energy and does not appear in the final activity timeline.

## Resources and limits

[main_parameter_settings.py](../../../main_parameter_settings.py) sets travel speed,
minimum break and daily rest durations, and the five time limits. The
[resource definitions](resources.py) describe
how each label stores the seven resources. The table shows the default settings.

| Resource | Code | Feasibility window |
|---|---|---|
| Total time since departure | `TIME` | 0 to 168 h |
| Driving since the last daily rest | `DRIVE_R` | 0 to 9 h |
| Driving since the last break or daily rest | `DRIVE_B` | 0 to 4.5 h |
| Elapsed time since the last daily rest | `ELAPSED_R` | 0 to 13 h |
| Elapsed time since the last break or daily rest | `ELAPSED_B` | 0 to 6 h |
| Driving left on the current leg (timeToNext) | `time_to_next` | 0 to the leg's driving time |
| Available battery energy | `lower` to `upper` | 0 to battery capacity |

**Why only five indices for seven resources?** Every label uses a short tuple
of five clock functions. The indices 0 through 4 let the algorithm pair each
function with its limit in the same position, without storing resource names
on every label. For example, `DRIVE_B = 2` selects the third entry.
`label.resources[DRIVE_B]` is the function and `LIMITS[DRIVE_B]` is 4.5 hours.

The other two resources have different roles. SOC is the energy interval
over which the five functions are evaluated. All schedules in a label share
one road position and therefore one `time_to_next`. Starting a three-hour
leg sets it to 3. Driving for two hours reduces it to 1. Taking a break
leaves it at 1. Driving the final hour brings it to 0 and permits a visit.

A **feasibility window** gives the permitted range. A **label interval** gives
the energies represented by that particular partial schedule. A 500 kWh battery
permits 0 to 500 kWh while one label at a station might represent 120 to 180 kWh.

Each `ResourceFunction` is constant, increases linearly with energy, or changes
from constant to increasing at a **breakpoint**. The slope of the increasing part
is `rho`, the hours needed to charge one kWh at the given power.
`interval_boundaries` returns the endpoints and the internal breakpoints.
On each resulting interval every function has a constant slope.

## Resource extension functions

A resource extension function (REF) takes a partial label and updates the
resources for an activity. The [REFs](resource_extensions.py)
work together with `LabelingAlgorithm.extend`, which selects the appropriate
function for an arc.

| Activity | Function | Effect |
|---|---|---|
| Start | `start` | Reserve energy for the entire next leg, set remaining driving time and enter fit. |
| Drive | `drive` | Advance all five clocks and reduce remaining driving time. Start already accounted for energy. |
| Break | `interruption` with `"break"` | Add at least 45 minutes, reset the two break clocks and keep the daily driving total. The break counts toward daily elapsed time. |
| Daily rest | `interruption` with `"rest"` | Add at least 11 hours and reset all four driver clocks. |
| Visit | `visit` | Require arrival and add uninterrupted service to route time and both elapsed clocks. |
| Charge | `charge_interval` | Produce departure-energy intervals, account for overlap and save the arrival-energy rule. The station arc then applies start. |

### Why one drive can represent different interruption locations

Suppose two schedules in a label can drive another 40 and 35 minutes respectively.
The algorithm advances both to a common position 40 minutes ahead. The second
schedule must take its interruption five minutes earlier. Those five minutes
are **residual driving** after the interruption. The modified interruption REF
resets the appropriate clocks at the actual stop, then adds the five minutes
back. The available uninterrupted driving prevents moving a stop back across
a service, charge or earlier interruption.

This explains why clocks on an intermediate leg can temporarily exceed a limit.
The search checks the actual stopping point and enforces all clock limits before
accepting the next route node.

### Charging and synchronization

The driver can take a break or rest at the end of the incoming leg, just before
visiting the station. The charging REF credits only the overlap available there.
A positive drive after the stop prevents overlap, and customer service clears
the option. Charging for longer than the minimum interruption extends that stop.
An ordinary short charge without an interruption adds elapsed time and leaves
both driving clocks unchanged.

Different arrival energies can support the same departure energy. On a compatible
interval the algorithm records a rule selecting an arrival that minimizes time
and all driver clocks together for each departure. It evaluates the full battery
and interval boundaries separately because the overlap available at a boundary
may differ. It does not sample the interval.

## Search and traceback

1. [`LabelingAlgorithm.solve`](labeling_algorithm.py)
   starts with a full battery and zero clocks.
2. The queue prioritizes the earliest possible finish, using time already spent
   plus mandatory driving and service still ahead.
3. `expand` follows the outgoing arcs. `admit` checks resource windows and
   compares labels at the same position with the same overlap option.
4. A label dominates another if it covers every represented energy with at
   least as much energy, no larger time or driver clocks, and enough available
   driving to place the same interruptions. Linear comparisons between
   breakpoints let the test cover whole intervals.
5. The first destination label removed from the queue gives the best finish
   among the schedules retained by the search.
6. [`reconstruct`](schedule.py) chooses that
   label's lower energy endpoint, which minimizes time. It follows the parent
   chain backwards, undoes each reservation and recovers each arrival energy.
   Departure minus arrival gives the actual charge. It then replays the route
   forward and places interruptions at their physical locations.

The forward pass already rules out some choices. Traceback resolves the choices
that survive, including any leftover energy at the destination.

### A worked example

A 500 kWh truck drives for three hours at 60 km/h and uses 1.49 kWh/km.
It arrives at a station with 231.8 kWh. Another three hours of driving follow.
A 45-minute break at the station can supply 262.5 kWh at 350 kW.

| Policy | Departure energy | Time at station | Route time |
|---|---:|---:|---:|
| Partial | 494.3 kWh | 45 min | 6 h 45 min |
| Full | 500 kWh | about 46 min | about 6 h 46 min |

Under partial charging, the 45 minutes are available anyway. At the same
departure time, leaving with 494.3 kWh is at least as good as leaving with
less energy. Charging the final 5.7 kWh would take another 59 seconds.

Follow the energy interval on the winning path.

1. The station label after charging represents **494.3 to 500 kWh**. Both
   departure times and energy levels are still variable. For example, leaving
   with 497 kWh costs about 28 seconds beyond the break.
2. Starting the last leg reserves 268.2 kWh. The destination label therefore
   represents **226.1 to 231.8 kWh**.
3. The earliest finish occurs at 226.1 kWh. Traceback adds the reservation
   back to recover 494.3 kWh at departure. Subtracting the arrival energy
   of 231.8 kWh gives the **262.5 kWh** actually charged.

Under full charging the positive charge has only one possible departure
energy, 500 kWh.

```python
from policies.labeling.functional import LabelingAlgorithm
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.schedule import reconstruct

route = Route((Node("O"), Node("A", station=True), Node("D")), (3.0, 3.0))
print(route.activity_arcs)
for policy in ("partial", "full"):
    algorithm = LabelingAlgorithm(route, capacity=500, power=350, consumption=1.49,
                                  policy=policy, rest_sync=True)
    best, completed, seconds = algorithm.solve()
    if completed and best is not None:
        timeline, _ = reconstruct(best, algorithm)
        print(policy, timeline[-1]["end_time"], "hours")
```

## Conditional exactness and result fields

For partial charging with daily-rest charging enabled, the algorithm first
checks every section between consecutive charging opportunities, including
stations the truck may pass. Each section must require at most **4.5 hours of
driving** and **6 hours of driving plus service**. The model uses a prescribed
route, constant speed and charging power, zero station service and no customer
time windows.

When two clocks favour different arrival energies, `handle_conflict` checks
the resource slopes and activity history. Under the section bounds, a driver
who rested and then took an earlier break can instead take that break at the
station. Ordinary extensions represent this alternative, with at least as much
energy and no worse clocks. The search can discard the conflicting interval.
A failed station check stops this policy before the search. An unrecognized
conflict is reported explicitly.

The [scenario runner](single_scenario_runner.py)
records the outcome. The [experiment worker](../../../experiments/worker.py) can
restart full-charging or overnight-disabled comparisons with the separate
continuous algorithm if an interval is unsupported. It uses the remaining
time budget. Calling the functional runner directly does not trigger a restart.

| Field | Interpretation |
|---|---|
| `charging_fallback` | Job setting. `structural` uses the station-break argument. `exact` permits a restart if needed. |
| `charging_fallback_used` | Whether the worker actually restarted the search. A discarded interval does not set this flag. |
| `discarded_charging_intervals` | Count of conflicting arrival intervals covered by the alternative break placement. This is separate from the number of dominated labels. |
| `solution_class` | `conditional_exact` identifies the checked policy. `functional` identifies other functional runs. A restart reports the separate algorithm's classification. |
| `optimality_proven` | Check this flag and the termination status before treating a run as complete. A time limit cannot certify optimality. |
| `solver_used` | Algorithm that produced a worker result. The job's `labeling_algorithm` records the requested algorithm. |

The [coverage argument](../../../docs/proofs/ordinary_extension_exactness.md) explains how the
alternative is preserved throughout an interval. The [independent continuous
algorithm](../exact/README.md) retains joint sets of resource values.
