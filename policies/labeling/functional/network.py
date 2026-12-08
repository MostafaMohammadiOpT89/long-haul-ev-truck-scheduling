"""Route data and Figure 1 activity graph, without importing legacy REFs."""
import csv
import math
import re
from dataclasses import dataclass

from common.instance_io import load_city_arcs
from .resources import SPEED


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
