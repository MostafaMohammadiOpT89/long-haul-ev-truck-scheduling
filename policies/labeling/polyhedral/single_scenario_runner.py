"""Run polyhedral labeling with an optional warm start from functional labeling."""
import time

from common.route import load_stops
from ..functional.network import route_from_stops, station_section_conditions
from main_parameter_settings import SPEED_KMH
from ..functional.schedule import summarize, validate_route_events
from .solver import Solver, T, SOC, OPT_TOL
from .schedule import reconstruct


def run_labeling_one(instance_name, instance_path, consumption, distance_per_cs,
                     battery_cap, charging_power, charging_policy="partial",
                     rest_charge_sync=True, time_limit_seconds=None, *, warm_start=True, stops=None):
    from experiments.results import validate_result
    started = time.perf_counter()
    if stops is None:
        stops = load_stops(instance_path, distance_per_cs)
    route = route_from_stops(stops)
    config = dict(method=charging_policy, rest_charge_sync=rest_charge_sync, battery_kwh=battery_cap)
    incumbent = None
    warm_seconds = 0.
    needs_charge = battery_cap < sum(route.driving) * SPEED_KMH * consumption
    if warm_start and needs_charge and (charging_policy != "partial" or not rest_charge_sync
                                       or station_section_conditions(route)["satisfied"]):
        from ..functional.single_scenario_runner import run_labeling_one as functional
        warm_limit = 30. if time_limit_seconds is None else min(30., time_limit_seconds / 3)
        candidate = functional(instance_name, instance_path, consumption, distance_per_cs,
                               battery_cap, charging_power, charging_policy, rest_charge_sync,
                               warm_limit, stops=stops)
        warm_seconds = time.perf_counter() - started
        if candidate.get("feasible") and validate_result(candidate, config):
            validate_route_events(candidate["activity_timeline"], route)
            incumbent = candidate
    solver = Solver(route, battery_cap, charging_power, consumption, policy=charging_policy, rest_sync=rest_charge_sync)
    remaining = None if time_limit_seconds is None else max(0., time_limit_seconds - (time.perf_counter() - started))
    best, vertex, completed, lower, search_seconds = solver.solve(remaining,
                             incumbent["total_route_time_hours"] if incumbent else None)
    result = dict(instance_id=instance_name, labeling_algorithm="polyhedral", charging_policy=charging_policy,
                  battery_capacity_kWh=battery_cap, charging_power_kW=charging_power,
                  charging_station_interval_km=distance_per_cs, energy_consumption_rate_kWh_per_km=consumption,
                  rest_charge_sync=rest_charge_sync, cs_service_time_h=0., synchronization_enabled=True,
                  feasible=best is not None or incumbent is not None, timed_out=not completed,
                  termination_status="optimal" if completed else "time_limit",
                  computation_time_seconds=time.perf_counter() - started,
                  number_of_labels_generated=solver.generated, number_of_labels_dominated=solver.dominated,
                  number_of_customer_locations=sum(not n.station for n in route.nodes),
                  number_of_cs_on_route=sum(n.station for n in route.nodes),
                  activity_timeline=[], decision_log=[], best_bound_hours=lower,
                  optimality_proven=completed, optimality_tolerance_hours=OPT_TOL,
                  solution_class="exact" if completed else "incumbent")
    if best is not None:
        timeline, beyond_minimum, final = reconstruct(best, vertex, solver)
        result.update(summarize(timeline, beyond_minimum))
        result.update(activity_timeline=timeline, total_route_time_hours=float(final[T]),
                      final_battery_energy_min_kWh=float(final[SOC]), final_battery_energy_max_kWh=float(final[SOC]))
    elif incumbent is not None:
        for key, value in incumbent.items():
            if key not in result and key not in {"charging_fallback", "charging_fallback_used", "unsupported_charging_intervals"}:
                result[key] = value
        result["activity_timeline"] = incumbent["activity_timeline"]
        result.setdefault("solver_details", {})["incumbent_source"] = "functional"
    elif completed:
        result.update(termination_status="infeasible", solution_class="exact_infeasible",
                      reason_if_infeasible="no_feasible_path", total_route_time_hours=None, best_bound_hours=None)
    else:
        result.update(feasible=None, total_route_time_hours=None, solution_class="no_incumbent")
    result.setdefault("solver_details", {}).update(polyhedral_search_seconds=search_seconds, warm_start_seconds=warm_seconds,
        labels_expanded=solver.expanded, labels_bound_pruned=solver.bound_pruned, maximum_polytope_vertices=solver.max_vertices,
        **solver.geometry_statistics)
    if result.get("feasible"):
        result["optimality_gap_hours"] = max(0., result["total_route_time_hours"] - lower)
        result["schedule_valid"] = validate_result(result, config)
    return result
