"""Public entry point for the separately selectable SOC-functional algorithm."""
import time
from .network import load_route
from .solver import Solver
from .schedule import reconstruct, summarize
from .resources import TIME, EPS, UnsupportedChargingInterval
from main_parameter_settings import FUNCTIONAL_CHARGING_FALLBACK


def run_labeling_one(instance_name, instance_path, consumption, distance_per_cs,
                     battery_cap, charging_power, charging_policy="partial",
                     rest_charge_sync=True, time_limit_seconds=None,
                     charging_fallback=FUNCTIONAL_CHARGING_FALLBACK):
    route = load_route(instance_path, distance_per_cs)
    solver = Solver(route, battery_cap, charging_power, consumption,
                    policy=charging_policy, rest_sync=rest_charge_sync, charging_fallback=charging_fallback)
    started = time.perf_counter()
    issue = None
    try:
        best, completed, seconds = solver.solve(time_limit_seconds)
    except UnsupportedChargingInterval as exc:
        best, completed, seconds, issue = None, False, time.perf_counter() - started, exc
    result = dict(instance_id=instance_name, labeling_algorithm="functional", charging_policy=charging_policy,
                  battery_capacity_kWh=battery_cap, charging_power_kW=charging_power,
                  charging_station_interval_km=distance_per_cs, energy_consumption_rate_kWh_per_km=consumption,
                  rest_charge_sync=rest_charge_sync, cs_service_time_h=0.0, synchronization_enabled=True,
                  feasible=best is not None, timed_out=not completed,
                  termination_status="completed" if completed else "time_limit",
                  computation_time_seconds=seconds, number_of_labels_generated=solver.generated,
                  number_of_labels_dominated=solver.dominated,
                  number_of_customer_locations=sum(not n.station for n in route.nodes),
                  number_of_cs_on_route=sum(n.station for n in route.nodes),
                  activity_timeline=[], decision_log=[])
    result.update(charging_fallback=charging_fallback, charging_fallback_used=solver.fallback_count > 0,
                  unsupported_charging_intervals=solver.fallback_count,
                  solution_class="heuristic" if solver.fallback_count else "pdf_rules")
    if charging_fallback == "structural":
        result.update(solution_class="conditional_exact", optimality_proven=completed,
                      discarded_charging_intervals=solver.discarded_charging_intervals,
                      solver_details=dict(station_section_conditions=solver.station_conditions,
                                          arithmetic="floating_point", resource_tolerance=EPS))
    if issue is not None:
        result.update(feasible=None, timed_out=False, termination_status="unsupported_methodology",
                      error=str(issue))
        result.setdefault("solver_details", {})["methodology_diagnostic"] = issue.diagnostic
        return result
    if best is None:
        result.update(total_route_time_hours=None, reason_if_infeasible="time_limit" if not completed else "no_feasible_path")
        if solver.first_fallback_diagnostic is not None:
            result["solver_details"] = {"methodology_diagnostic": solver.first_fallback_diagnostic}
        if completed and solver.fallback_count:
            result.update(feasible=None, termination_status="heuristic_no_solution",
                          reason_if_infeasible=None, error="Sampling found no feasible schedule; infeasibility is not proved.")
        return result
    timeline, beyond_minimum = reconstruct(best, solver)
    # Independent scalar replay is also called by the batch runner. Perform it
    # here too so direct Python callers receive the same feasibility guarantees.
    from experiments.results import validate_result
    summary = summarize(timeline, beyond_minimum)
    result.setdefault("solver_details", {}).update(summary.pop("solver_details", {}))
    result.update(summary)
    if solver.first_fallback_diagnostic is not None:
        result["solver_details"]["methodology_diagnostic"] = solver.first_fallback_diagnostic
    result.update(activity_timeline=timeline, total_route_time_hours=best.resources[TIME].value(best.lower, solver.rho),
                  final_battery_energy_min_kWh=best.lower, final_battery_energy_max_kWh=best.lower)
    result["schedule_valid"] = validate_result(result, dict(method=charging_policy, rest_charge_sync=rest_charge_sync,
                                                          battery_kwh=battery_cap))
    return result
