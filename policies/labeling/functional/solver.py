"""Label setting on Figure 1, using the functional REFs in Tables 3-5."""
from dataclasses import dataclass, replace
from bisect import bisect_left
import heapq
import itertools
import time

from .resources import (BREAK, REST, SPEED, EPS, LIMITS, TIME, DRIVE_R, DRIVE_B, ELAPSED_R, ELAPSED_B,
                        UnsupportedChargingInterval, ChargingSlopeConflict,
                        Curve, ZERO, knots, residual, window, restrict_leq, charge_interval,
                        direct_charge_breakpoints, sample_charge_interval)
from .network import station_section_conditions


@dataclass(slots=True, eq=False)
class Label:
    node: int
    state: str  # original, fit or dull; intermediates belong to outgoing route leg.
    remaining: float
    lower: float
    upper: float
    resources: tuple
    suffix: Curve = ZERO  # uninterrupted driving available for the page-7 rewind
    sync_kind: str | None = None  # last regulatory event, not yet used for charging
    parent: object = None
    action: tuple = ()
    dead: bool = False


def dominates(a, b, rho):
    """Safe resource dominance, allowing excess SOC and requiring rewind capacity.

    For every SOC in b, a must supply at least that energy, no greater resource
    values, and no shorter uninterrupted driving suffix. Endpoints AND all
    internal knots are checked. Synchronization availability must match.
    """
    if a.sync_kind != b.sync_kind or a.upper < b.upper - EPS:
        return False
    curves = (*a.resources, *b.resources, a.suffix, b.suffix)
    points = knots(curves, b.lower, b.upper, rho)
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


class Solver:
    def __init__(self, route, capacity, power, consumption, *, policy="partial", rest_sync=True, charging_fallback="stop"):
        if policy not in {"partial", "full"}:
            raise ValueError(f"Unknown charging policy: {policy}")
        if min(capacity, power, consumption) <= 0:
            raise ValueError("Capacity, power and consumption must be positive")
        if charging_fallback not in {"stop", "sample", "breakpoints", "multistation", "structural"}:
            raise ValueError(f"Unknown charging fallback: {charging_fallback}")
        self.charging_fallback = charging_fallback
        self.fallback_count, self.first_fallback_diagnostic = 0, None
        self.discarded_charging_intervals = 0
        self.station_conditions = None
        if charging_fallback == "structural":
            if policy != "partial" or not rest_sync:
                raise ValueError("The manuscript method requires partial charging and daily-rest charging enabled")
            self.station_conditions = station_section_conditions(route)
            if not self.station_conditions["satisfied"]:
                bad = self.station_conditions["violations"][0]
                raise ValueError(f"The manuscript station-section condition fails between {bad['start']} and {bad['end']}: "
                                 f"driving={bad['driving_hours']:.6g} h, driving plus service={bad['driving_and_service_hours']:.6g} h")
        self.route, self.capacity, self.rho = route, capacity, 1.0 / power
        self.consumption, self.policy, self.rest_sync = consumption, policy, rest_sync
        self.generated = self.dominated = self.expanded = 0
        self.queue, self.buckets, self.sequence = [], {}, itertools.count()
        self.tail = [0.0] * len(route.nodes)
        self.energy_to_finish = [0.0] * len(route.nodes)
        for i in reversed(range(len(route.driving))):
            self.tail[i] = self.tail[i + 1] + route.driving[i] + route.nodes[i + 1].service
            self.energy_to_finish[i] = self.energy_to_finish[i + 1] + route.driving[i] * SPEED * consumption

    def child(self, label, action, **changes):
        return replace(label, parent=label, action=action, dead=False, **changes)

    def admit(self, label):
        domain = window(label.resources, max(0.0, label.lower), min(self.capacity, label.upper),
                        self.rho, regulatory=label.state == "original")
        if domain is None:
            return
        label.lower, label.upper = domain
        if label.lower > self.capacity + EPS or label.upper < 0:
            return
        key = (label.node, label.state, round(label.remaining, 8), label.sync_kind)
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
        remaining = self.tail[label.node]
        if label.state != "original":
            remaining -= self.route.driving[label.node] - label.remaining
        bound = label.resources[TIME].value(label.lower, self.rho) + remaining
        heapq.heappush(self.queue, (bound, next(self.sequence), label))

    def start(self, label, state="fit"):
        duration = self.route.driving[label.node]
        energy = duration * SPEED * self.consumption
        # Table 3 reserves the entire next arc's energy at START, not on drive.
        lower, upper = max(energy, label.lower), label.upper
        if lower > upper + EPS:
            return
        self.admit(self.child(label, ("start", energy), state=state, remaining=duration,
                              lower=max(0.0, lower - energy), upper=max(0.0, upper - energy),
                              resources=tuple(c.shift(energy, self.rho) for c in label.resources),
                              suffix=label.suffix.shift(energy, self.rho)))

    def charging_breakpoints(self, label, lower, upper, overlap, context):
        """Consider each target before another break/rest, with the selected charging rule."""
        driving = service = 0.0
        choices = set()
        station_positions = [0.0]  # cumulative energy use at charging opportunities
        multistation = self.charging_fallback == "multistation"
        for i in range(label.node, len(self.route.driving)):
            driving += self.route.driving[i]
            service += self.route.nodes[i + 1].service
            energy = driving * SPEED * self.consumption
            later_energy = max(0.0, energy - self.capacity)
            if (station_positions[-1] < later_energy - EPS or driving > LIMITS[DRIVE_B] + EPS
                    or driving + service > LIMITS[ELAPSED_B] + EPS):
                break
            target = self.capacity if self.policy == "full" else min(energy, self.capacity)
            if self.policy == "full":
                # Starting full, all subsequent top-ups telescope to consumption
                # up to the last refill. Choose the earliest viable last station.
                index = bisect_left(station_positions, later_energy - EPS)
                later_energy = station_positions[index]
            choices.update(direct_charge_breakpoints(label.resources, lower, upper, self.capacity,
                                                     self.rho, overlap, context, driving,
                                                     service + self.rho * later_energy, target))
            if multistation and self.route.nodes[i + 1].station:
                station_positions.append(energy)
        return choices

    def charge(self, label):
        # With enough energy for the rest of the route, charging cannot improve
        # any resource. This also makes the diesel reference entirely scalar.
        if self.charging_fallback != "structural" and label.lower + EPS >= self.energy_to_finish[label.node]:
            self.start(label)
            return
        # Full charging has a discrete q=0 alternative. Partial charging already
        # includes passing in the functional REF: retain its non-dominated
        # selections, not an extra unextended incoming family. The latter would
        # violate the constant-driving-slope invariant after a charging arc.
        if self.policy == "full":
            self.start(label)
        points = knots((*label.resources, label.suffix), label.lower, label.upper, self.rho)
        intervals = list(zip(points, points[1:])) or [(label.lower, label.upper)]
        # Include knots as scalar choices: saturation and synchronization may
        # hold only at an endpoint. These are deduplicated by label dominance.
        if len(points) > 1:
            intervals += [(s, s) for s in points]
        for lower, upper in intervals:
            middle = (lower + upper) / 2
            context = None
            if label.suffix.value(middle, self.rho) <= EPS:
                if label.sync_kind == "rest" and self.rest_sync:
                    context = "rest"
                elif label.sync_kind == "break":
                    context = "break"
            overlap = REST if context == "rest" else BREAK if context == "break" else 0.0
            try:
                pieces = charge_interval(label.resources, lower, upper, self.capacity, self.rho,
                                         overlap, context, full=self.policy == "full")
            except UnsupportedChargingInterval as exc:
                if self.charging_fallback == "structural":
                    # Under the checked route condition, ordinary arcs preserve
                    # a station-break alternative for every energy in this
                    # interval. No sampling or history rewriting is needed.
                    slopes = [c.slope(lower, upper, self.rho) for c in label.resources]
                    current, later_break = label, False
                    while current.parent is not None and current.action[0] not in {"charge", "rest"}:
                        later_break |= current.action[0] == "break"
                        current = current.parent
                    covered = (isinstance(exc, ChargingSlopeConflict) and context is None
                               and slopes[TIME] == self.rho and slopes[DRIVE_R] == self.rho
                               and slopes[ELAPSED_R] == self.rho
                               and slopes[DRIVE_B] == slopes[ELAPSED_B] == 0
                               and current.action and current.action[0] == "rest" and later_break)
                    if not covered:
                        raise
                    self.discarded_charging_intervals += 1
                    continue
                # Preserve the reason even when the explicitly selected
                # heuristic fallback allows this search to continue.
                history, current = [], label
                while current.parent is not None and len(history) < 20:
                    action = current.action[0]
                    step = dict(node=self.route.nodes[current.node].name, state=current.state,
                                action=action, soc_domain=[current.lower, current.upper])
                    if action == "drive":
                        step["duration_hours"] = current.action[1]
                    elif action == "visit":
                        step["service_hours"] = current.action[1].service
                    history.append(step)
                    current = current.parent
                exc.diagnostic.update(station=self.route.nodes[label.node].name,
                    incoming_resources=[dict(constant=None if c.a == float("-inf") else c.a,
                                             affine_intercept=None if c.b == float("-inf") else c.b)
                                        for c in label.resources],
                    rho_hours_per_kwh=self.rho, history=list(reversed(history)))
                if self.charging_fallback == "stop":
                    raise
                self.fallback_count += 1
                if self.first_fallback_diagnostic is None:
                    self.first_fallback_diagnostic = exc.diagnostic
                choices = ()
                if self.charging_fallback in {"breakpoints", "multistation"}:
                    choices = self.charging_breakpoints(label, lower, upper, overlap, context)
                pieces = sample_charge_interval(label.resources, lower, upper, self.capacity, self.rho,
                                                overlap, context, full=self.policy == "full", extra_choices=choices)
            for piece in pieces:
                domain = window(piece.resources, piece.lower, piece.upper, self.rho)
                if domain is None:
                    continue
                charged = self.child(label, ("charge", piece), lower=domain[0], upper=domain[1],
                                     resources=piece.resources, suffix=ZERO, sync_kind=None)
                self.start(charged)

    def drive(self, label):
        delta = max(0.0, min(label.remaining,
                    *(limit - c.value(label.lower, self.rho) for c, limit in zip(label.resources[1:], LIMITS[1:]))))
        # A zero drive still connects fit to dull; it allows an activity at the
        # current position without adding a prohibited station->dull arc.
        self.admit(self.child(label, ("drive", delta), state="dull",
                              remaining=max(0.0, label.remaining - delta),
                              resources=tuple(c.add(delta) for c in label.resources),
                              suffix=label.suffix.add(delta)))

    def regulate(self, label, kind):
        omega = residual(label.resources)
        duration = BREAK if kind == "break" else REST
        # Page 7: reconstruct the point BEFORE the event. Rewinding across
        # service, charging or an earlier interruption is forbidden.
        inequalities = [(omega, label.suffix)]
        for c, limit in zip(label.resources[1:], LIMITS[1:]):
            inequalities.extend(((omega, c), (c, omega.add(limit))))
        if kind == "break":
            inequalities.append((label.resources[ELAPSED_R].add(duration), omega.add(LIMITS[ELAPSED_R])))
        for lower, upper in restrict_leq(label.lower, label.upper, inequalities, self.rho):
            t, dr, db, er, eb = label.resources
            resources = ((t.add(duration), dr, omega, er.add(duration), omega) if kind == "break"
                         else (t.add(duration), omega, omega, omega, omega))
            self.admit(self.child(label, (kind, omega), state="fit", lower=lower, upper=upper,
                                  resources=resources, suffix=omega, sync_kind=kind))

    def visit(self, label):
        if label.remaining > EPS:
            return
        node = self.route.nodes[label.node + 1]
        resources = list(label.resources)
        for r in (TIME, ELAPSED_R, ELAPSED_B):
            resources[r] = resources[r].add(node.service)
        self.admit(self.child(label, ("visit", node), node=label.node + 1, state="original",
                              resources=tuple(resources), suffix=ZERO if node.service > 0 else label.suffix,
                              sync_kind=None if node.service > 0 else label.sync_kind))

    def solve(self, time_limit=None):
        begun = time.perf_counter()
        self.admit(Label(0, "original", 0.0, self.capacity, self.capacity, (ZERO,) * 5))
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
                break  # Best within retained labels; sampling loses completeness.
            if label.state == "original":
                if self.route.nodes[label.node].station:
                    self.charge(label)
                else:
                    self.start(label)
                    self.start(label, "dull")
            else:
                self.visit(label)
                if label.state == "fit":
                    self.drive(label)
                else:
                    self.regulate(label, "break")
                    self.regulate(label, "rest")
        return best, completed, time.perf_counter() - begun
