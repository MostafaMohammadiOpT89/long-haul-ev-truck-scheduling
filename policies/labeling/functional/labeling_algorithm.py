"""Functional labeling on a prescribed route. Start at LabelingAlgorithm.solve."""
from __future__ import annotations

import heapq
import itertools
import time

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from . import resource_extensions as refs
from .network import activity_network, station_section_conditions
from .resources import (
    EPS, TIME, ZERO, LIMITS, Label, feasible_interval, interval_boundaries,
)


def dominates(a, b, rho):
    """Can a cover every schedule in b at the same road position?

    For every SOC in b, a must supply at least that energy, no greater resource
    values, and enough uninterrupted driving to place the same stops.
    Between consecutive breakpoints the differences are linear, so their
    endpoint values suffice. Synchronization availability must match.
    """
    if a.sync_kind != b.sync_kind or a.upper < b.upper - EPS:
        return False
    functions = (*a.resources, *b.resources, a.suffix, b.suffix)
    points = interval_boundaries(functions, b.lower, b.upper, rho)
    if b.lower < a.lower < b.upper:
        points.append(a.lower)
    for soc in points:
        available = max(soc, a.lower)
        if available > a.upper + EPS:
            return False
        if any(x.value(available, rho) > y.value(soc, rho) + EPS
               for x, y in zip(a.resources, b.resources)):
            return False
        if a.suffix.value(available, rho) + EPS < b.suffix.value(soc, rho):
            return False
    return True


class LabelingAlgorithm:
    """Find a shortest schedule by extending and comparing partial labels."""

    def __init__(self, route, capacity, power, consumption, *, policy="partial", rest_sync=True):
        if policy not in {"partial", "full", "diesel"}:
            raise ValueError(f"Unknown charging policy: {policy}")
        if min(capacity, power, consumption) <= 0:
            raise ValueError("Capacity, power and consumption must be positive")
        self.network = activity_network(route)
        self.discarded_charging_intervals = 0
        self.route, self.capacity = route, capacity
        self.rho = 1.0 / power  # Charging hours per kWh.
        self.consumption, self.policy, self.rest_sync = consumption, policy, rest_sync
        self.station_conditions = self.check_sections()
        self.generated = self.dominated = self.expanded = 0
        self.queue, self.buckets, self.sequence = [], {}, itertools.count()
        # Travel and service still required, ignoring future stops and charging.
        self.tail = [0.0] * len(route.nodes)
        self.energy_to_finish = [0.0] * len(route.nodes)
        for i in reversed(range(len(route.driving))):
            self.tail[i] = self.tail[i + 1] + route.driving[i] + route.nodes[i + 1].service
            self.energy_to_finish[i] = self.energy_to_finish[i + 1] + route.driving[i] * SPEED_KMH * consumption

    def check_sections(self):
        """Enable the station-break replacement only for partial charging with rest overlap."""
        if self.policy != "partial" or not self.rest_sync:
            return None
        conditions = station_section_conditions(self.route)
        if not conditions["satisfied"]:
            bad = conditions["violations"][0]
            raise ValueError(f"The station-section condition fails between {bad['start']} and "
                             f"{bad['end']}: driving={bad['driving_hours']:.6g} h, "
                             f"driving plus service={bad['driving_and_service_hours']:.6g} h")
        return conditions

    def solve(self, time_limit=None):
        """Return the best destination label, completion flag and elapsed seconds."""
        begun = time.perf_counter()
        # Start at the origin with a full battery and all five clocks at zero.
        self.admit(Label(node=0, state="original", time_to_next=0.0,
                         lower=self.capacity, upper=self.capacity, resources=(ZERO,) * len(LIMITS)))
        best, completed = None, True
        while self.queue:
            if time_limit is not None and time.perf_counter() - begun >= time_limit:
                completed = False
                break
            _, _, label = heapq.heappop(self.queue)
            if label.dead:
                continue
            self.expanded += 1
            if label.node == len(self.route.nodes) - 1:
                best = label
                break  # No queued lower bound can improve this destination.
            self.expand(label)
        return best, completed, time.perf_counter() - begun

    def expand(self, label):
        """Follow each outgoing activity arc and queue its feasible successors."""
        for arc in self.network[label.node, label.state]:
            self.extend_along(label, arc)

    def extend_along(self, label, arc):
        """The network sets the next position. The REF sets its resources."""
        for successor in self.extend(label, arc.activity):
            successor.node, successor.state = arc.target
            self.admit(successor)

    def extend(self, label, activity):
        """Apply the resource extension function associated with one activity."""
        match activity:
            case "start":
                yield from refs.start(label, self.route.driving[label.node], self.consumption, self.rho)
            case "charge_start":
                for charged in self.charge(label):
                    yield from refs.start(charged, self.route.driving[label.node], self.consumption, self.rho)
            case "drive":
                yield from refs.drive(label, self.route.nodes[label.node], self.rho)
            case "break" | "rest":
                yield from refs.interruption(label, activity, self.rho)
            case "visit":
                yield from refs.visit(label, self.route.nodes[label.node + 1])
            case _:
                raise ValueError(f"Unknown activity {activity}")

    def admit(self, label):
        """Check resource windows and dominance, then queue by earliest possible finish."""
        domain = feasible_interval(label.resources, max(0.0, label.lower), min(self.capacity, label.upper),
                                   self.rho, regulatory=label.state == "original")
        if domain is None:
            return
        label.lower, label.upper = domain
        if label.lower > self.capacity + EPS or label.upper < 0:
            return
        # Compare only labels at the same position with the same overlap option.
        # Rounding absorbs tiny differences from driving the same leg in stages.
        key = (label.node, label.state, round(label.time_to_next, 8), label.sync_kind)
        bucket = self.buckets.setdefault(key, [])
        self.generated += 1
        if any(dominates(other, label, self.rho) for other in bucket):
            self.dominated += 1
            return
        kept = []
        for other in bucket:
            if dominates(label, other, self.rho):
                other.dead = True
                self.dominated += 1
            else:
                kept.append(other)
        kept.append(label)
        self.buckets[key] = kept
        # The lowest energy minimizes route time. Subtract time already
        # driven on this leg from the remaining mandatory travel and service.
        mandatory_time_left = self.tail[label.node]
        if label.state != "original":
            mandatory_time_left -= self.route.driving[label.node] - label.time_to_next
        bound = label.resources[TIME].value(label.lower, self.rho) + mandatory_time_left
        # Heap entries sort by bound, then creation order. The sequence
        # number breaks ties without comparing the label objects themselves.
        heapq.heappush(self.queue, (bound, next(self.sequence), label))

    def charge(self, label):
        """Generate departure intervals before the start REF reserves the next leg."""
        if self.policy == "diesel" or (self.station_conditions is None
                                      and label.lower + EPS >= self.energy_to_finish[label.node]):
            yield label
            return
        # Full charging permits passing or filling the battery. For partial
        # charging the charging REF itself includes the zero-charge option.
        if self.policy == "full":
            yield label

        boundaries = interval_boundaries((*label.resources, label.suffix), label.lower, label.upper, self.rho)
        intervals = list(zip(boundaries, boundaries[1:]))
        # Exactly at a boundary a break can be at the station, even if other
        # arrivals have driven since that break. Check each boundary separately.
        intervals.extend((energy, energy) for energy in boundaries)
        for lower, upper in intervals:
            context = None
            # The uninterrupted driving function is nondecreasing. A zero
            # upper value means the whole interval can use the interruption.
            if label.suffix.value(upper, self.rho) <= EPS:
                if label.sync_kind == "rest" and self.rest_sync:
                    context = "rest"
                elif label.sync_kind == "break":
                    context = "break"
            overlap = MIN_REST_HOURS if context == "rest" else MIN_BREAK_HOURS if context == "break" else 0.0
            for departure in self.charging_intervals(label, lower, upper, overlap, context):
                domain = feasible_interval(departure.resources, departure.lower, departure.upper, self.rho)
                if domain is not None:
                    yield label.extend(("charge", departure), lower=domain[0], upper=domain[1],
                                       resources=departure.resources, suffix=ZERO, sync_kind=None)

    def charging_intervals(self, label, lower, upper, overlap, context):
        """Try normal charging selection before checking for a station-break alternative."""
        try:
            return refs.charge_interval(label.resources, lower, upper, self.capacity, self.rho,
                                        overlap, context, full=self.policy == "full")
        except refs.ChargingSlopeConflict as exc:
            exc.diagnostic["station"] = self.route.nodes[label.node].name
            return self.handle_conflict(label, lower, upper, overlap, context, exc)

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        """Discard only an interval covered by an ordinary break at this station."""
        slopes = [c.slope(lower, upper, self.rho) for c in label.resources]
        if (self.station_conditions is None or context is not None
                or slopes != [self.rho, self.rho, 0, self.rho, 0]):
            raise error
        # Find a rest followed by a break since the previous station.
        # Under the checked bounds, another path can reach this station
        # after that rest and take the break here, with charging available.
        current, later_break = label, False
        while current.parent is not None and current.action[0] not in {"charge", "rest"}:
            later_break |= current.action[0] == "break"
            current = current.parent
        if not later_break or not current.action or current.action[0] != "rest":
            raise error
        self.discarded_charging_intervals += 1
        return ()
