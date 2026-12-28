"""Prepare the prescribed route once, before choosing a scheduling policy."""
import csv
from fractions import Fraction

from common.instance_io import load_city_arcs, travel_time_hours


# Included in job IDs so that results from the former per-leg rules stay distinct.
STATION_PLACEMENT = "fixed_from_origin"


def load_stops(instance_path, spacing_km, *, number=float):
    """Read origin, customers in prescribed order and destination from the instance."""
    visits = []
    section = None
    with open(instance_path, newline="", encoding="utf-8-sig") as stream:
        for row in csv.reader(stream):
            if not row:
                continue
            if row[0] in ("VehicleId", "NodeId"):
                section = row[0]
            elif section == "VehicleId" and not visits:
                visits.append((row[0], row[1], 0))
            elif section == "NodeId":
                visits.append((row[0], row[1], row[8]))
    if len(visits) < 2:
        raise ValueError("A route needs an origin and a destination")

    matrices = load_city_arcs(instance_path)
    legs = []
    for (start, a, _), (end, b, service) in zip(visits, visits[1:]):
        travel_time_hours(matrices[a], b)  # Check the distance against the time matrix.
        legs.append({"from": start, "to": end, "distance": matrices[a].distances[b],
                     "service_time": service})
    stops = build_stops(legs, spacing_km, number=number)
    # Node IDs identify activities. Location names link visits to map data.
    visits_only = (s for s in stops if s["kind"] != "cs")
    for stop, (_, location, _) in zip(visits_only, visits, strict=True):
        stop["location"] = location
    return stops


def build_stops(legs, spacing_km, *, number=float):
    """Place stations at X, 2X, ... km from the origin, strictly before the destination.

    A station coinciding with a customer comes first, with zero travel between
    charging and service. A customer never resets the distance counter.
    """
    # Sum the decimal distances exactly so a station on a boundary stays on it.
    # Scheduling uses floats. The rational validation code requests Fraction.
    spacing = Fraction(str(spacing_km))
    if spacing <= 0:
        raise ValueError("Station spacing must be positive")
    if not legs:
        return []
    distances = [Fraction(str(leg["distance"])) for leg in legs]
    if any(d < 0 for d in distances):
        raise ValueError("Leg distances must be nonnegative")
    total = sum(distances)
    stops = []
    previous = 0

    def append(kind, name, position, service=0):
        nonlocal previous
        stops.append(dict(kind=kind, name=name, dist_from_prev=number(position - previous),
                          service=number(str(service))))
        previous = position

    append("depot", legs[0]["from"], 0)
    distance = 0
    station = 1
    for i, (leg, length) in enumerate(zip(legs, distances)):
        distance += length
        while station * spacing <= distance and station * spacing < total:
            append("cs", f"CS_{station}", station * spacing)
            station += 1
        kind = "destination" if i == len(legs) - 1 else "customer"
        append(kind, leg["to"], distance, leg.get("service_time", 0))
    return stops
