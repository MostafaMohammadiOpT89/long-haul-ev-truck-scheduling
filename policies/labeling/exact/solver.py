"""Exact set-valued labeling in seven joint resources.

Driving duration and charging energy remain continuous. Each label is a convex
set for ONE activity history, with reversible convex-combination witnesses.
The solver supplies a lower bound; a time-limited incumbent is not called exact.
"""
from dataclasses import dataclass
import heapq
import itertools
import math
import time

import numpy as np
from scipy.optimize import linprog

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS as LIMITS
from .geometry import Polytope

# Column positions in each resource vector. The first five match LIMITS.
# SOC is energy in kWh and REM is timeToNext in driving hours.
T, DR, DB, ER, EB, SOC, REM = range(7)
EPS = 1e-8
OPT_TOL = 1e-6


@dataclass(eq=False)
class Label:
    node: int
    state: str
    points: np.ndarray
    sync_kind: str | None = None
    parent: object = None
    weights: object = None
    action: tuple = ()
    dead: bool = False


def dominates(a, b, scales):
    """Cover all vertices of B by a SINGLE convex A plus the dominance cone.

    Convexity then covers every interior point too. Remaining distance must
    match; independent minima of clocks are never used as a dominance proof.
    """
    ap, bp = a.points / scales, b.points / scales
    tol = 1e-9
    low, high = ap.min(axis=0), ap.max(axis=0)
    if np.any(low[:5] > bp.min(axis=0)[:5] + tol) or high[SOC] < bp[:, SOC].max() - tol:
        return False
    if low[REM] > bp[:, REM].min() + tol or high[REM] < bp[:, REM].max() - tol:
        return False
    for point in bp:
        direct = np.all(ap[:, :5] <= point[:5] + tol, axis=1) & (ap[:, SOC] >= point[SOC] - tol) & (np.abs(ap[:, REM] - point[REM]) <= tol)
        if np.any(direct):
            continue
        if len(ap) == 1:
            return False
        inequalities = np.vstack((ap[:, :5].T, -ap[:, SOC]))
        rhs = np.append(point[:5], -point[SOC])
        equality = np.vstack((np.ones(len(ap)), ap[:, REM]))
        result = linprog(np.zeros(len(ap)), A_ub=inequalities, b_ub=rhs,
                         A_eq=equality, b_eq=[1, point[REM]], bounds=(0, None),
                         method="highs", options={"primal_feasibility_tolerance": 1e-9,
                                                  "dual_feasibility_tolerance": 1e-9})
        if not result.success:
            return False
        # Verify the returned certificate ourselves, including nonnegativity.
        if min(result.x) < -tol or np.max(inequalities @ result.x - rhs) > tol or np.max(np.abs(equality @ result.x - [1, point[REM]])) > tol:
            return False
    return True


class Solver:
    def __init__(self, route, capacity, power, consumption, *, policy="partial", rest_sync=True):
        if policy not in {"partial", "full"} or min(capacity, power, consumption) <= 0:
            raise ValueError("Invalid charging policy or physical parameters")
        self.route, self.capacity, self.power, self.consumption = route, capacity, power, consumption
        self.rho, self.policy, self.rest_sync = 1 / power, policy, rest_sync
        self.scales = np.array([*LIMITS, capacity, max(1., max(route.driving))])
        self.generated = self.expanded = self.dominated = self.bound_pruned = 0
        self.geometry_statistics = dict(convex_hull_fallbacks=0, maximum_hull_fallback_points=0)
        self.max_vertices = 1
        self.queue, self.buckets, self.sequence = [], {}, itertools.count()
        self.drive_tail = np.zeros(len(route.nodes))
        self.service_tail = np.zeros(len(route.nodes))
        for i in reversed(range(len(route.driving))):
            self.drive_tail[i] = self.drive_tail[i + 1] + route.driving[i]
            self.service_tail[i] = self.service_tail[i + 1] + route.nodes[i + 1].service
        self.upper = math.inf
        self.pruned_bound = math.inf
        self.best = None
        self.best_vertex = None

    def poly(self, label):
        return Polytope.from_parent(label.points, self.scales, self.geometry_statistics)

    def lower_bound(self, label):
        p = label.points
        remaining = (p[:, REM] + self.drive_tail[label.node + 1]
                     if label.state != "original" else np.full(len(p), self.drive_tail[label.node]))
        service = self.service_tail[label.node]
        rests = max(0, math.ceil((np.min(p[:, DR] + remaining) - EPS) / LIMITS[DR]) - 1,
                    math.ceil((np.min(p[:, ER] + remaining + service) - EPS) / LIMITS[ER]) - 1)
        interruptions = max(0, math.ceil((np.min(p[:, DB] + remaining) - EPS) / LIMITS[DB]) - 1,
                            math.ceil((np.min(p[:, EB] + remaining + service) - EPS) / LIMITS[EB]) - 1)
        breaks = max(0, interruptions - rests)
        regulatory = MIN_REST_HOURS * rests + MIN_BREAK_HOURS * breaks
        energy_driving = self.drive_tail[label.node + (label.state != "original")]
        charge = max(0., (energy_driving * SPEED_KMH * self.consumption - p[:, SOC].max()) / self.power)
        # At any one interruption, free energy cannot exceed one battery fill.
        # Adding more breaks costs at least the extra free charging it provides;
        # substituting a rest for a break has the same monotonicity. Therefore
        # the relaxation is minimized by these necessary minimum stop counts.
        free_rest = min(MIN_REST_HOURS, self.capacity / self.power) if self.rest_sync else 0.
        free_break = min(MIN_BREAK_HOURS, self.capacity / self.power)
        current_free = (free_rest if label.sync_kind == "rest" else
                        free_break if label.sync_kind == "break" else 0.)
        extra = max(0., charge - current_free - rests * free_rest - breaks * free_break)
        return float(np.min(p[:, T] + remaining) + service + regulatory + extra)

    def admit(self, label, poly=None):
        if poly is not None:
            for coordinate, limit in enumerate(LIMITS):
                if poly.coordinate(coordinate, upper=limit) is None:
                    return
            if poly.coordinate(SOC, lower=0., upper=self.capacity) is None:
                return
            label.points, label.weights = poly.points, poly.weights
        if label.sync_kind:
            clock = ER if label.sync_kind == "rest" else EB
            # On the interior of a road leg, positive driving is unavoidable
            # before the next charging opportunity. It consumes this window.
            # Retain the flag on remaining=0 faces and at original stations.
            positive_leg = label.state != "original" and label.points[:, REM].min() > EPS
            if label.points[:, clock].min() > EPS or positive_leg:
                label.sync_kind = None
        self.generated += 1
        self.max_vertices = max(self.max_vertices, len(label.points))
        bound = self.lower_bound(label) if label.node < len(self.route.nodes) - 1 else float(label.points[:, T].min())
        if bound > LIMITS[T] + EPS:
            self.bound_pruned += 1
            return
        if bound >= self.upper - OPT_TOL:
            self.pruned_bound = min(self.pruned_bound, bound)
            self.bound_pruned += 1
            return
        if label.node == len(self.route.nodes) - 1:
            self.best_vertex = int(np.argmin(label.points[:, T]))
            self.upper = float(label.points[self.best_vertex, T])
            self.best = label
            return
        key = label.node, label.state, label.sync_kind
        bucket = self.buckets.setdefault(key, [])
        if any(dominates(other, label, self.scales) for other in bucket):
            self.dominated += 1
            return
        kept = []
        for other in bucket:
            if dominates(label, other, self.scales):
                other.dead = True
                self.dominated += 1
            else:
                kept.append(other)
        kept.append(label)
        self.buckets[key] = kept
        heapq.heappush(self.queue, (bound, next(self.sequence), label))

    def child(self, label, poly, action, *, node=None, state=None, sync_kind="inherit"):
        self.admit(Label(label.node if node is None else node, label.state if state is None else state,
                         poly.points, label.sync_kind if sync_kind == "inherit" else sync_kind,
                         label, poly.weights, action), poly)

    def start(self, label):
        poly = self.poly(label)
        duration = self.route.driving[label.node]
        energy = duration * SPEED_KMH * self.consumption
        if poly.coordinate(SOC, lower=energy) is None:
            return
        poly.points[:, SOC] -= energy
        poly.points[:, REM] = duration
        self.child(label, poly, ("start", energy), state="fit")

    def charge_start(self, label, context=None):
        poly = self.poly(label)
        h = MIN_REST_HOURS if context == "rest" else MIN_BREAK_HOURS if context == "break" else 0.
        if context and poly.coordinate(ER if context == "rest" else EB, upper=0.) is None:
            return
        # Model all SOC choices, including the interior of the incoming set.
        # Region 1: charging at least as long as the overlap window.
        active = Polytope(poly.points.copy(), poly.weights.copy(), poly.scales, poly.statistics)
        if active.coordinate(SOC, upper=self.capacity - h * self.power) is not None:
            lo = np.full(len(active.points), h)
            hi = (self.capacity - active.points[:, SOC]) / self.power
            if self.policy == "full":
                lo = hi
            active.extrude(lo, hi, scale=max(1., self.capacity / self.power))
            matrix = np.column_stack((np.eye(7), np.zeros(7)))
            matrix[SOC, 7] = self.power
            for clock in (T, ER, EB):
                matrix[clock, 7] = 1.
            offset = np.zeros(7)
            offset[[T, ER, EB]] = -h
            if context:
                matrix[EB] = 0.
                offset[EB] = 0.
            if context == "rest":
                matrix[ER] = 0.
                offset[ER] = 0.
            active.project(matrix, offset, self.scales)
            self.charged_start(label, active, context)
        # Region 2: the battery fills within the already-taken interruption.
        if h and poly.coordinate(SOC, lower=max(0., self.capacity - h * self.power)) is not None:
            poly.points[:, SOC] = self.capacity
            poly.reduce()
            self.charged_start(label, poly, context)

    def charged_start(self, label, poly, context):
        # Store the charging state separately for an unambiguous witness.
        charged = Label(label.node, "charged", poly.points, None, label, poly.weights,
                        ("charge", context, self.route.nodes[label.node].name))
        for coordinate, limit in enumerate(LIMITS):
            if poly.coordinate(coordinate, upper=limit) is None:
                return
        charged.points, charged.weights = poly.points, poly.weights
        self.start(charged)

    def drive(self, label):
        """Drive zero or the pointwise maximum, preserving joint correlations.

        Within a leg there is no service or charging. An earlier positive
        interruption can be moved to the first binding window/leg endpoint
        without a worse continuation; see policies/labeling/exact/README.md. The maximum
        is piecewise affine, not one scalar chosen for the whole label.
        """
        self.child(label, self.poly(label), ("drive",), state="dull")
        unit = np.eye(7)
        choices = [(unit[REM], 0.)] + [(-unit[i], limit) for i, limit in enumerate(LIMITS)]
        direction = np.array([1., 1., 1., 1., 1., 0., -1.])
        for coefficients, constant in choices:
            poly = self.poly(label)
            for other, offset in choices:
                if poly.clip(coefficients - other, offset - constant) is None:
                    break
            else:
                matrix = np.eye(7) + np.outer(direction, coefficients)
                poly.project(matrix, direction * constant, self.scales)
                self.child(label, poly, ("drive",), state="dull")

    def regulate(self, label, kind):
        poly = self.poly(label)
        duration = MIN_REST_HOURS if kind == "rest" else MIN_BREAK_HOURS
        poly.points[:, T] += duration
        if kind == "rest":
            poly.points[:, 1:5] = 0.
        else:
            poly.points[:, ER] += duration
            poly.points[:, [DB, EB]] = 0.
        poly.reduce()
        self.child(label, poly, (kind,), state="fit", sync_kind=kind)

    def visit(self, label):
        poly = self.poly(label)
        if poly.coordinate(REM, upper=0.) is None:
            return
        node = self.route.nodes[label.node + 1]
        poly.points[:, [T, ER, EB]] += node.service
        self.child(label, poly, ("visit", node), node=label.node + 1, state="original",
                   sync_kind=None if node.service > EPS else "inherit")

    def solve(self, time_limit=None, incumbent=None):
        started = time.perf_counter()
        if incumbent is not None:
            if not math.isfinite(incumbent) or not 0 <= incumbent <= LIMITS[T] + OPT_TOL:
                raise ValueError("Incumbent must be a validated feasible objective within the horizon")
            self.upper = min(self.upper, incumbent)
        point = np.zeros((1, 7))
        point[0, SOC] = self.capacity
        self.admit(Label(0, "original", point))
        completed = True
        while self.queue:
            if time_limit is not None and time.perf_counter() - started >= time_limit:
                completed = False
                break
            bound, _, label = heapq.heappop(self.queue)
            if label.dead:
                continue
            if bound >= self.upper - OPT_TOL:
                self.pruned_bound = min(self.pruned_bound, bound)
                continue
            self.expanded += 1
            if label.state == "original":
                self.start(label)
                if (self.route.nodes[label.node].station
                        and label.points[:, SOC].min() < self.drive_tail[label.node] * SPEED_KMH * self.consumption - EPS):
                    self.charge_start(label)
                    if label.sync_kind == "break" or (label.sync_kind == "rest" and self.rest_sync):
                        self.charge_start(label, label.sync_kind)
            else:
                self.visit(label)
                if label.state == "fit":
                    self.drive(label)
                else:
                    self.regulate(label, "break")
                    self.regulate(label, "rest")
        # Retain the actual discarded bound, including a sub-tolerance gap.
        # Never manufacture equality with the incumbent just because we stopped.
        lower = min([self.upper, self.pruned_bound] + [v[0] for v in self.queue if not v[2].dead])
        return self.best, self.best_vertex, completed, lower, time.perf_counter() - started
