"""Recover one continuous decision sequence from convex predecessor witnesses."""
import numpy as np

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from ..functional.schedule import validate_route_events
from .solver import T, SOC, REM


def reconstruct(best, vertex, solver):
    weights = np.eye(len(best.points))[vertex]
    current, path = best, []
    final = weights @ current.points
    while current.parent is not None:
        after = weights @ current.points
        weights = weights @ current.weights
        before = weights @ current.parent.points
        path.append((current.action, before, after))
        current = current.parent
    initial = weights @ current.points
    if abs(initial[T]) > 1e-7 or abs(initial[SOC] - solver.capacity) > 1e-5:
        raise ValueError("Convex witness does not reach the initial state")
    events, beyond_minimum = [], 0.
    for action, before, after in reversed(path):
        kind = action[0]
        if kind == "drive":
            duration = before[REM] - after[REM]
            if duration > 1e-9:
                events.append(dict(type="drive", hours=duration))
        elif kind in {"break", "rest"}:
            events.append(dict(type=kind, hours=MIN_BREAK_HOURS if kind == "break" else MIN_REST_HOURS))
        elif kind == "visit" and action[1].service > 1e-9:
            events.append(dict(type="service@" + action[1].name, hours=action[1].service))
        elif kind == "charge":
            energy = after[SOC] - before[SOC]
            if energy <= 1e-7:
                continue
            context, station = action[1:]
            physical = energy / solver.power
            extra = after[T] - before[T]
            if context:
                if not events or events[-1]["type"] != context:
                    raise ValueError("Charging has no adjacent physical interruption")
                events[-1]["hours"] += extra
                beyond_minimum += extra
            events.append(dict(type="charge", hours=0. if context else physical,
                               energy=energy, context=context, station=station))
    timeline, cursor, soc = [], 0., solver.capacity
    for item in events:
        hours, kind = item["hours"], item["type"]
        event = dict(type=kind, start_time=cursor, end_time=cursor + hours, duration_minutes=60 * hours)
        if kind == "drive":
            event["distance_km"] = hours * SPEED_KMH
            soc -= event["distance_km"] * solver.consumption
        elif kind == "charge":
            energy = item["energy"]
            event.update(cs_node=item["station"], power_kW=solver.power,
                         sync_window_type=item["context"], arrival_time_min_hours=cursor,
                         arrival_soc_min_kWh=soc, arrival_soc_max_kWh=soc,
                         departure_soc_min_kWh=soc + energy, departure_soc_max_kWh=soc + energy,
                         energy_charged_min_kWh=energy, energy_charged_max_kWh=energy,
                         extra_charge_time_min_minutes=60 * hours, extra_charge_time_max_minutes=60 * hours)
            soc += energy
        if soc < -1e-5 or soc > solver.capacity + 1e-5:
            raise ValueError(f"Reconstructed SOC outside battery window: {soc}")
        timeline.append(event)
        cursor += hours
    if abs(cursor - final[T]) > 1e-6 or abs(soc - final[SOC]) > 1e-5:
        raise ValueError(f"Reconstructed time/SOC differs from polyhedral witness: {(cursor, soc)} vs {final}")
    validate_route_events(timeline, solver.route)
    return timeline, beyond_minimum, final
