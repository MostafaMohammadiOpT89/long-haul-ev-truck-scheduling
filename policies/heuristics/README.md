# Driver-inspired sequential heuristic

[driver.py](driver.py) follows the prescribed route in order. At each charging
station the driver decides whether to stop using the battery level, the next
charging opportunity and the time left before a mandatory break or daily rest.

## Run a comparison

Use the driver-inspired overlap rule and compare it with partial-charging labeling.

```sh
python main.py --instance short_cl1_cu2 --method heuristic_overlap --t-sync 1
python main.py --instance short_cl1_cu2 --method partial
```

The driver charges during the interruption, then extends charging only if
needed to reach the next opportunity or the destination.

The [shared settings](../../main_parameter_settings.py) specify speed, minimum
interruption lengths, driver limits and the base synchronization horizon.
`--t-sync` is measured in hours. The heuristic allows charging during daily
rests. To vary the horizon for the overlap policy, generate the horizon family.

```sh
python define_experiments.py --families horizon --output experiments/plans/horizon.json
python run_experiments.py experiments/plans/horizon.json
```

## Decisions along the route

1. Drive until reaching the next node or a driver limit. Take a break or daily
   rest on the road if a limit binds first.
2. At a station, check the energy needed to reach the next station or destination.
   If the battery falls short, stop to charge. If even a full battery cannot
   cover the distance, declare the route infeasible.
3. With sufficient energy, stop early if the time until a break or daily rest
   is strictly less than the synchronization horizon. Otherwise pass the station.
4. When stopping to charge, take a daily rest if it falls within the horizon.
   Otherwise take a break. Switch to a daily rest if the break and extra
   charging would exceed the daily elapsed limit.
5. Before serving a customer, check whether service fits within the remaining
   elapsed time. Take the required interruption first if necessary.

When a roadside break would exhaust the daily elapsed window, the driver takes
a daily rest. Service advances the elapsed clocks and leaves driving clocks
unchanged.

[Route preparation](../../common/route.py) supplies the same stops to the
heuristic and labeling. For example, with 60 km spacing and a customer at
km 90, the first two stations are at km 60 and km 120 if the route continues
past km 120. Service at km 90 does not restart the count.

## Trace a run

In a batch's [result files](../../output/README.md), read `decision_log` for
the reason behind each stop and `activity_timeline` for the resulting schedule.
Charge events overlap their associated interruption on the heuristic timeline.

| Counter | Decision |
|---|---|
| `num_cs_passed` | Passed a station |
| `num_rule2_sync_stops` | Stopped early to synchronize |
| `num_rule3_forced_charges` | Needed energy for the next leg |
| `num_rule4_road_interruptions` | Reached a limit while driving |
| `num_customer_interruptions` | Stopped before service |
| `num_guard_break_to_rest` | Replaced a break with a daily rest |

`validate_schedule()` replays the driver clocks and battery balance.
Check `schedule_valid` and `validation_errors` in the result. Run the
[heuristic tests](../../tests/test_driver_heuristic.py) with
`python -m pytest tests/test_driver_heuristic.py -q`.
