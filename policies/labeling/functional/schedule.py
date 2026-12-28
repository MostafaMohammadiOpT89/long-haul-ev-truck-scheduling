"""Trace a destination label back to the origin, then replay and validate its schedule."""
from collections import Counter

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from .resources import EPS, TIME


def reconstruct(best, algorithm):
    """Choose the earliest finish and recover all charging amounts and stop locations."""
    # Route time is nondecreasing in final energy. The lower endpoint gives
    # the earliest finish on this label, even when energy is left over.
    soc, current, path = best.lower, best, []
    while current.parent is not None:
        action = current.action
        kind = action[0]
        if kind == "start":
            # Undo the energy reservation for this leg.
            soc += action[1]
        elif kind == "charge":
            departure = action[1]
            # Apply the stored arrival rule to the chosen departure energy.
            incoming = departure.incoming(soc)
            path.append((kind, soc - incoming, departure.context, departure.overlap,
                         algorithm.route.nodes[current.node].name))
            soc = incoming
        elif kind in {"break", "rest"}:
            path.append((kind, action[1].value(soc, algorithm.rho)))
        elif kind in {"drive", "visit"}:
            path.append(action)
        current = current.parent
    if abs(soc - algorithm.capacity) > 1e-5:
        raise ValueError("Predecessor SOC reconstruction does not reach the initial battery")

    # Replay in route order. Zero-duration drives and zero charges were
    # transitions in the network and need no activity in the exported plan.
    events = []
    beyond_minimum = 0.0
    for action in reversed(path):
        kind = action[0]
        if kind == "drive" and action[1] > EPS:
            events.append(dict(type="drive", hours=action[1]))
        elif kind == "visit" and action[1].service > EPS:
            events.append(dict(type="service@" + action[1].name, hours=action[1].service))
        elif kind in {"break", "rest"}:
            # Place the stop before the residual driving, then resume driving.
            rewind, after = max(0.0, action[1]), []
            while rewind > EPS:
                if not events or events[-1]["type"] != "drive":
                    raise ValueError("Residual driving crosses an earlier non-driving activity")
                last = events.pop()
                take = min(rewind, last["hours"])
                after.append(dict(type="drive", hours=take))
                if last["hours"] - take > EPS:
                    events.append(dict(type="drive", hours=last["hours"] - take))
                rewind -= take
            events.append(dict(type=kind, hours=MIN_BREAK_HOURS if kind == "break" else MIN_REST_HOURS))
            events.extend(reversed(after))
        elif kind == "charge" and action[1] > 1e-7:
            _, energy, context, overlap, station = action
            physical = energy * algorithm.rho
            extra = max(0.0, physical - overlap)
            if context:
                if not events or events[-1]["type"] != context:
                    raise ValueError("Charging synchronization has no interruption at this station")
                # The interruption includes any charging beyond its minimum
                # duration. The charge record adds energy without counting time twice.
                events[-1]["hours"] += extra
                beyond_minimum += extra
            events.append(dict(type="charge", hours=0.0 if context else physical,
                               energy=energy, context=context, station=station))

    timeline, cursor, soc = [], 0.0, algorithm.capacity
    for item in events:
        hours, kind = item["hours"], item["type"]
        event = dict(type=kind, start_time=cursor, end_time=cursor + hours, duration_minutes=60 * hours)
        if kind == "drive":
            event["distance_km"] = hours * SPEED_KMH
            soc -= event["distance_km"] * algorithm.consumption
        elif kind == "charge":
            energy = item["energy"]
            event.update(cs_node=item["station"], power_kW=1.0 / algorithm.rho,
                         sync_window_type=item["context"], arrival_time_min_hours=cursor,
                         arrival_soc_min_kWh=soc, arrival_soc_max_kWh=soc,
                         departure_soc_min_kWh=soc + energy, departure_soc_max_kWh=soc + energy,
                         energy_charged_min_kWh=energy, energy_charged_max_kWh=energy,
                         extra_charge_time_min_minutes=60 * hours, extra_charge_time_max_minutes=60 * hours)
            soc += energy
        if soc < -1e-5 or soc > algorithm.capacity + 1e-5:
            raise ValueError(f"Reconstructed SOC outside battery window: {soc}")
        timeline.append(event)
        cursor += hours
    expected = best.resources[TIME].value(best.lower, algorithm.rho)
    if abs(cursor - expected) > 1e-6 or abs(soc - best.lower) > 1e-5:
        raise ValueError(f"Reconstructed time/SOC differs from label: {(cursor, soc)} vs {(expected, best.lower)}")
    validate_route_events(timeline, algorithm.route)
    return timeline, beyond_minimum


def validate_route_events(timeline, route):
    """Check the exported schedule against route distances and customer services.

    This uses the input route only, not predecessor labels or resource values.
    Hours-of-service and battery balance are independently replayed elsewhere.
    """
    positions, distance = {route.nodes[0].name: 0.0}, 0.0
    indices = {node.name: i for i, node in enumerate(route.nodes)}
    for node, duration in zip(route.nodes[1:], route.driving):
        distance += duration * SPEED_KMH
        positions[node.name] = distance
    driven, last_index, services = 0.0, 0, []
    for event in timeline:
        kind = event["type"]
        if kind == "drive":
            driven += event["distance_km"]
            if abs(event["distance_km"] - event["duration_minutes"] * SPEED_KMH / 60) > 1e-6:
                raise ValueError("Driving distance and duration disagree")
        if kind == "charge" or kind.startswith("service@"):
            name = event["cs_node"] if kind == "charge" else kind.removeprefix("service@")
            if name not in positions or abs(driven - positions[name]) > 1e-5 or indices[name] < last_index:
                raise ValueError("Charging or service occurs at the wrong route position")
            last_index = indices[name]
            if kind == "charge" and not route.nodes[last_index].station:
                raise ValueError("Charging occurs away from a station")
            if kind.startswith("service@"):
                services.append((name, event["duration_minutes"] / 60))
    expected = [(n.name, n.service) for n in route.nodes[1:] if n.service > EPS]
    if len(services) != len(expected) or any(a != b or abs(x - y) > 1e-6
                                          for (a, x), (b, y) in zip(services, expected)):
        raise ValueError("Customer services do not match the prescribed route")
    if abs(driven - distance) > 1e-5:
        raise ValueError("Schedule does not cover the prescribed driving distance")


def summarize(timeline, beyond_minimum):
    totals, counts = Counter(), Counter()
    charges = [e for e in timeline if e["type"] == "charge"]
    for e in timeline:
        kind = "service" if e["type"].startswith("service@") else e["type"]
        totals[kind] += e["duration_minutes"] / 60
        counts[kind] += 1
    sync = Counter(e["sync_window_type"] for e in charges)
    return dict(
        total_driving_time_hours=totals["drive"], total_service_time_hours=totals["service"],
        total_break_time_hours=totals["break"], total_rest_time_hours=totals["rest"],
        total_charging_time_minutes=sum(e["energy_charged_min_kWh"] / e["power_kW"] * 60 for e in charges),
        total_idle_charging_time_minutes=60 * totals["charge"],
        total_energy_charged_kWh=sum(e["energy_charged_min_kWh"] for e in charges),
        number_of_cs_stops=len(charges), number_of_breaks=counts["break"], number_of_rests=counts["rest"],
        number_of_synchronized_events=sync["rest"] + sync["break"],
        number_of_unsynchronized_charging_events=sync[None],
        number_of_rest_synchronized_charging_events=sync["rest"],
        number_of_break_synchronized_charging_events=sync["break"],
        number_of_break_fully_synchronized_charging_events=sync["break"],
        number_of_break_partial_synchronized_charging_events=0,
        number_of_unsynchronized_breaks=counts["break"] - sync["break"],
        number_of_unsynchronized_rests=counts["rest"] - sync["rest"],
        percentage_of_charging_events_synchronized=100 * (sync["rest"] + sync["break"]) / len(charges) if charges else 0.0,
        solver_details={"charging_beyond_minimum_interruption_minutes": beyond_minimum * 60},
    )
