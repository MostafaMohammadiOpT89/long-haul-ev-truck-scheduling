"""Route data and Figure 1 activity graph, without importing legacy REFs."""
import csv
import math
import re
from dataclasses import dataclass

from common.instance_io import load_city_arcs
from .resources import SPEED, LIMITS, DRIVE_B, ELAPSED_B


@dataclass(frozen=True, slots=True)
class Node:
    name: str
    station: bool = False
    service: float = 0.0


@dataclass(frozen=True, slots=True)
class Route:
    nodes: tuple
    driving: tuple

    @property
    def activity_arcs(self):
        arcs = []
        for i, (start, end) in enumerate(zip(self.nodes, self.nodes[1:])):
            fit, dull = f"fit_{i}", f"dull_{i}"
            arcs.append((start.name, fit, "charge_start" if start.station else "start"))
            if not start.station:
                arcs.append((start.name, dull, "start"))
            arcs.extend(((fit, dull, "drive"), (dull, fit, "break"),
                         (dull, fit, "rest"), (fit, end.name, "visit"), (dull, end.name, "visit")))
        return tuple(arcs)


def station_section_conditions(route):
    """Check driving and service bounds between consecutive charging stations.

    The first arrival has fixed energy; the theorem needs no bound before the
    first station or after the last. Stations count even when no energy is charged.
    """
    if any(not math.isfinite(t) or t < 0 for t in (*route.driving, *(n.service for n in route.nodes))):
        raise ValueError("The manuscript method requires finite, nonnegative driving and service times")
    if any(n.service != 0 for n in route.nodes if n.station):
        raise ValueError("The manuscript method requires zero charging-station service time")
    previous, driving, service, sections = None, [], [], []
    for i, node in enumerate(route.nodes):
        if i:
            driving.append(route.driving[i - 1])
            service.append(node.service)
        if node.station:
            if previous is not None:
                d, work = math.fsum(driving), math.fsum((*driving, *service))
                sections.append(dict(start=previous, end=node.name, driving_hours=d,
                                     driving_and_service_hours=work,
                                     satisfied=d <= LIMITS[DRIVE_B] and work <= LIMITS[ELAPSED_B]))
            previous, driving, service = node.name, [], []
    return dict(satisfied=all(s["satisfied"] for s in sections), sections_checked=len(sections),
                max_driving_hours=max((s["driving_hours"] for s in sections), default=0.0),
                max_driving_and_service_hours=max((s["driving_and_service_hours"] for s in sections), default=0.0),
                violations=[s for s in sections if not s["satisfied"]])


def load_route(instance_path, spacing):
    """Use the same frozen route and CS placement as the original implementation.

    In particular, a leg with exactly one station places it at its midpoint.
    Distances used for energy are driving time * 60, as in Table 3 and legacy.
    Customer time windows are deliberately not propagated by this methodology.
    """
    cities, section = {}, None
    with open(instance_path, newline="") as stream:
        for row in csv.reader(stream):
            if not row:
                continue
            if row[0].startswith("VehicleId"):
                section = "vehicle"
            elif row[0].startswith("NodeId"):
                section = "nodes"
            elif section == "vehicle" and not cities:
                cities[row[0]] = (row[1], 0.0)
            elif section == "nodes":
                cities[row[0]] = (row[1], float(row[8]))
    names = sorted(cities, key=lambda x: [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", x)])
    if len(names) < 2:
        raise ValueError("A route needs an origin and a destination")
    matrices = load_city_arcs(instance_path)
    nodes, driving = [Node(names[0])], []
    for start, end in zip(names, names[1:]):
        duration = float(matrices[cities[start][0]].times[cities[end][0]])
        count = max(1, math.floor(duration * SPEED / spacing))
        positions = [duration / 2] if count == 1 else [(i + 1) * spacing / SPEED for i in range(count)]
        previous = 0.0
        for i, position in enumerate(positions):
            nodes.append(Node(f"CS_{start}_{end}_{i}", True))
            driving.append(position - previous)
            previous = position
        nodes.append(Node(end, service=cities[end][1]))
        driving.append(max(0.0, duration - previous))
    return Route(tuple(nodes), tuple(driving))
