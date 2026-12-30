"""Run and validate the functional labeling algorithm."""
import time
from .network import load_route, route_from_stops
from .labeling_algorithm import LabelingAlgorithm
from .schedule import reconstruct, summarize
from .resources import TIME, EPS
from .resource_extensions import UnsupportedChargingInterval


def run_labeling_one(instance_name, instance_path, consumption, distance_per_cs,
                     battery_cap, charging_power, charging_policy="partial",
                     rest_charge_sync=True, time_limit_seconds=None, *, stops=None):
    """Find a schedule for one route and independently replay the selected activities.

    charging_policy selects partial, full or diesel. rest_charge_sync controls
    charging during a daily rest. Break charging stays available for both EV policies.
    """
    route = route_from_stops(stops) if stops is not None else load_route(instance_path, distance_per_cs)
    algorithm = LabelingAlgorithm(route, battery_cap, charging_power, consumption,
                                  policy=charging_policy, rest_sync=rest_charge_sync)
    started = time.perf_counter()
    issue = None
    try:
        best, completed, seconds = algorithm.solve(time_limit_seconds)
    except UnsupportedChargingInterval as exc:
        best, completed, seconds, issue = None, False, time.perf_counter() - started, exc
    # These fields describe the search. Only the experiment worker can
    # restart a comparison with another algorithm and set the flag to True.
    conditions = algorithm.station_conditions
    result = dict(instance_id=instance_name, labeling_algorithm="functional", charging_policy=charging_policy,
                  battery_capacity_kWh=battery_cap, charging_power_kW=charging_power,
                  charging_station_interval_km=distance_per_cs, energy_consumption_rate_kWh_per_km=consumption,
                  rest_charge_sync=rest_charge_sync, cs_service_time_h=0.0, synchronization_enabled=True,
                  feasible=best is not None, timed_out=not completed,
                  termination_status="completed" if completed else "time_limit",
                  computation_time_seconds=seconds, number_of_labels_generated=algorithm.generated,
                  number_of_labels_dominated=algorithm.dominated,
                  number_of_customer_locations=sum(not n.station for n in route.nodes),
                  number_of_cs_on_route=sum(n.station for n in route.nodes),
                  charging_fallback_used=False,
                  solution_class="conditional_exact" if conditions is not None else "functional",
                  discarded_charging_intervals=algorithm.discarded_charging_intervals,
                  activity_timeline=[], decision_log=[])
    if conditions is not None:
        result.update(optimality_proven=completed,
                      solver_details=dict(station_section_conditions=conditions,
                                          arithmetic="floating_point", resource_tolerance=EPS))
    if issue is not None:
        result.update(feasible=None, timed_out=False, termination_status="unsupported_methodology",
                      error=str(issue))
        result.setdefault("solver_details", {})["methodology_diagnostic"] = issue.diagnostic
        return result
    if best is None:
        result.update(total_route_time_hours=None, reason_if_infeasible="time_limit" if not completed else "no_feasible_path")
        return result
    timeline, beyond_minimum = reconstruct(best, algorithm)
    # Independent scalar replay is also called by the batch runner. Perform it
    # here too so direct Python callers receive the same feasibility guarantees.
    from experiments.results import validate_result
    summary = summarize(timeline, beyond_minimum)
    result.setdefault("solver_details", {}).update(summary.pop("solver_details", {}))
    result.update(summary)
    result.update(activity_timeline=timeline, total_route_time_hours=best.resources[TIME].value(best.lower, algorithm.rho),
                  final_battery_energy_min_kWh=best.lower, final_battery_energy_max_kWh=best.lower)
    result["schedule_valid"] = validate_result(result, dict(method=charging_policy, rest_charge_sync=rest_charge_sync,
                                                          battery_kwh=battery_cap))
    return result
