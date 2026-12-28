"""Fixed examples of conflicting arrivals from the historical per-leg layout.

These four routes reproduce the original examples for tests and illustrations.
They are independent of the current experiment generator. The JSON rows store
node name, station flag, service hours and driving hours from the previous node.
"""
import json
from fractions import Fraction
from pathlib import Path

from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.network import route_from_stops


def examples():
    return json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))


def recorded_stops(name):
    rows = examples()[name]
    stops = [dict(name=node, kind="cs" if station else "customer",
                  dist_from_prev=hours * SPEED_KMH, service=service)
             for node, station, service, hours in rows]
    stops[0]["kind"], stops[-1]["kind"] = "depot", "destination"
    return stops


def recorded_route(name):
    return route_from_stops(recorded_stops(name))


def recorded_nodes(route):
    nodes, position = [], Fraction(0)
    for index, node in enumerate(route.nodes):
        if index:
            position += Fraction(str(route.driving[index - 1]))
        nodes.append(dict(name=node.name, station=node.station,
                          position=position, service=Fraction(str(node.service))))
    return nodes
