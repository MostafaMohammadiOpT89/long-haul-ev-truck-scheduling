"""Prescribed routes and their parameter-free activity networks."""
import math
from dataclasses import dataclass
from typing import NamedTuple

from common.route import load_stops
from main_parameter_settings import SPEED_KMH, TIME_LIMITS


@dataclass(frozen=True, slots=True)
class Node:
    """One stop in route order. Service is measured in hours."""

    name: str
    station: bool = False
    service: float = 0.0


@dataclass(frozen=True, slots=True)
class Route:
    """Driving time in hours from nodes[i] to nodes[i + 1] is driving[i]."""

    nodes: tuple[Node, ...]
    driving: tuple[float, ...]

    @property
    def activity_arcs(self):
        """Readable (source, destination, activity) triples for inspecting a route."""
        def name(position):
            i, state = position
            return self.nodes[i].name if state == "original" else f"{state}_{i}"

        return tuple((name(source), name(arc.target), arc.activity)
                     for source, arcs in activity_network(self).items() for arc in arcs)


class ActivityArc(NamedTuple):
    activity: str
    target: tuple[int, str]


def activity_network(route):
    """Build the outgoing arcs at every route, fit and dull node.

    A position is (route index, state). Fit and dull belong to the leg
    leaving that index. A single arc represents every admissible duration
    or charging amount. Its resource extension determines feasibility.
    """
    outgoing = {}
    for i, origin in enumerate(route.nodes[:-1]):
        fit, dull = (i, "fit"), (i, "dull")
        destination = (i + 1, "original")
        # The station arc first charges (possibly zero) and then starts the leg.
        start = "charge_start" if origin.station else "start"
        outgoing[i, "original"] = (ActivityArc(start, fit),)
        outgoing[fit] = (ActivityArc("visit", destination), ActivityArc("drive", dull))
        outgoing[dull] = (ActivityArc("visit", destination), ActivityArc("break", fit),
                          ActivityArc("rest", fit))
    outgoing[len(route.nodes) - 1, "original"] = ()
    return outgoing


def station_section_conditions(route):
    """Check driving and service bounds between consecutive charging stations.

    The first station has a fixed arrival energy and the destination has no
    charging decision. Check consecutive stations even if a driver passes one.
    """
    if any(not math.isfinite(t) or t < 0 for t in (*route.driving, *(n.service for n in route.nodes))):
        raise ValueError("Functional labeling requires finite, nonnegative driving and service times")
    if any(n.service != 0 for n in route.nodes if n.station):
        raise ValueError("Functional labeling requires zero charging-station service time")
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
                                     satisfied=d <= TIME_LIMITS.driving_since_break
                                     and work <= TIME_LIMITS.elapsed_since_break))
            previous, driving, service = node.name, [], []
    return dict(satisfied=all(s["satisfied"] for s in sections), sections_checked=len(sections),
                max_driving_hours=max((s["driving_hours"] for s in sections), default=0.0),
                max_driving_and_service_hours=max((s["driving_and_service_hours"] for s in sections), default=0.0),
                violations=[s for s in sections if not s["satisfied"]])


def load_route(instance_path, spacing):
    """Read a route for a standalone labeling run."""
    return route_from_stops(load_stops(instance_path, spacing))


def route_from_stops(stops):
    """Convert the shared route into activity nodes and driving hours."""
    nodes = tuple(Node(s["name"], s["kind"] == "cs", s["service"]) for s in stops)
    driving = tuple(s["dist_from_prev"] / SPEED_KMH for s in stops[1:])
    return Route(nodes, driving)
