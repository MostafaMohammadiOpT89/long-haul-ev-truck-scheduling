"""Functional charging with local conditional bounds on unresolved intervals.

A label in the exceptional branch retains only the current resources. During
a charge or an interruption, one temporary scalar records its duration or
location. Intersect its lower and upper bounds and immediately remove it.
"""
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from math import ceil, inf
from time import perf_counter

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from policies.labeling.functional.resource_extensions import ChargingInterval
from policies.labeling.functional.resources import EPS, LIMITS, ResourceFunction, ZERO
from ._charging_conflicts import ConflictSearch
from .interval_bounds import (
    Bounds, Empty, T, DR, DB, ER, EB, SOC, TEMP, UNIT, combine, negative,
)

DURATION = {None: 0., "break": MIN_BREAK_HOURS, "rest": MIN_REST_HOURS}
ALL = (DR, DB, ER, EB)


def equal(rows, i, j, offset=0., slope=1):
    """Resource i = offset + slope * resource j."""
    row = combine(UNIT[i], 1, UNIT[j], -slope)
    rows.limit(row, offset)
    rows.limit(negative(row), -offset)


def limits(rows):
    for i, cap in enumerate(LIMITS):
        rows.window(i, 0., cap)


@dataclass(slots=True)
class History:
    """One inverse extension. Scalar bounds are saved only for traceback."""
    parent: object
    kind: str
    data: tuple

    def undo(self, p, rho, actions):
        if self.kind == "charge":
            context, paid, removed = self.data
            removed.recover(p)
            q, departure = p[TEMP], p[SOC]/rho
            p[SOC] -= q
            if paid:
                for i in paid:
                    p[i] -= q - DURATION[context]
            record = ChargingInterval(departure, departure, (), 0., p[SOC]/rho,
                                      DURATION[context], context)
            actions.append(("charge", record))
        elif self.kind in DURATION:
            removed, = self.data
            residual = p[EB]
            actions.append((self.kind, ResourceFunction(residual)))
            p[TEMP] = residual
            p[T] -= DURATION[self.kind]
            if self.kind == "break":
                p[ER] -= MIN_BREAK_HOURS
            for rule in reversed(removed):
                rule.recover(p)
        elif self.kind == "drive":
            d, e = self.data
            p[SOC] += e*rho
            for i in range(5):
                p[i] -= d
            actions.extend((("drive", d), ("start", e)))
        else:
            node, = self.data
            for i in (T, ER, EB):
                p[i] -= node.service
            actions.append(("visit", node))
        p[TEMP] = 0.
        return self.parent


@dataclass(slots=True)
class IntervalLabel:
    root: object
    rows: Bounds
    node: int
    history: History | None = None
    last_stop: str | None = None
    on_leg: bool = False
    charged: bool = False

    @classmethod
    def begin(cls, conflict, rho):
        a = conflict.arrival
        lo, hi = conflict.lower, conflict.upper
        rows = Bounds()
        rows.window(SOC, lo*rho, hi*rho)
        for i, clock in enumerate(a.resources):
            slope = int(clock.slope(lo, hi, rho) > 0)
            equal(rows, i, SOC, clock.value(lo, rho) - slope*lo*rho, slope)
        limits(rows)
        return cls(conflict, rows, a.node)

    def child(self, rows, action, *data, **changes):
        return replace(self, rows=rows, history=History(self.history, action, data), **changes)

    def charge(self, solver, context=None, free=False):
        """Split at the end of the interruption. Units of energy are charging hours."""
        h = DURATION[context]
        rows = Bounds(self.rows)
        if context:
            if context != self.last_stop or (context == "rest" and not solver.rest_sync):
                raise Empty
            rows.limit(UNIT[EB], 0.)
        # q is a temporary charging duration. For a paid charge, substitute
        # old time = new time - q + h in each non-reset elapsed clock.
        paid = () if free else {None: (T, ER, EB), "break": (T, ER), "rest": (T,)}[context]
        updated = Bounds()
        for row, rhs in rows.items():
            clock_sum = sum(row[i] for i in paid)
            updated.limit(row[:TEMP]+(-row[SOC]-clock_sum,), rhs-h*clock_sum)
        updated.window(TEMP, 0. if free else h, h if free else solver.capacity*solver.rho)
        updated.window(SOC, solver.required[self.node]*solver.rho, solver.capacity*solver.rho)
        limits(updated)
        back = updated.remove(TEMP)
        return self.child(updated, "charge", context, paid, back, last_stop=None, charged=True)

    def drive(self, solver):
        """Work at the common end of this leg. Driver clocks are provisional."""
        d = solver.route.driving[self.node]
        energy = d*SPEED_KMH*solver.consumption
        rows = Bounds(self.rows)
        rows.advance((d, d, d, d, d, -energy*solver.rho, 0.))
        rows.window(SOC, 0., solver.capacity*solver.rho)
        rows.limit(UNIT[T], LIMITS[T])
        return self.child(rows, "drive", d, energy, on_leg=True, charged=False)

    def interrupt(self, solver, kind):
        """Place this interruption u driving hours before the common end."""
        rows = Bounds(self.rows)
        rows.window(TEMP, 0., solver.route.driving[self.node])
        for i in ALL:
            # Each clock at the physical stop is c_i - u. A previous stop
            # on this leg set both break clocks to its own residual driving.
            rows.limit(combine(UNIT[TEMP], 1, UNIT[i], -1), 0.)
            extra = MIN_BREAK_HOURS if i == ER and kind == "break" else 0.
            rows.limit(combine(UNIT[i], 1, UNIT[TEMP], -1), LIMITS[i]-extra)
        reset = (DB, EB) if kind == "break" else (DB, EB, DR, ER)
        removed = tuple(rows.remove(i) for i in reset)
        rows.advance((DURATION[kind], 0., 0., MIN_BREAK_HOURS if kind == "break" else 0., 0., 0., 0.))
        rows.limit(UNIT[T], LIMITS[T])
        rows.replace(TEMP, EB)
        for i in reset:
            if i != EB:
                equal(rows, i, EB)
        return self.child(rows, kind, removed, last_stop=kind)

    def visit(self, solver):
        node = solver.route.nodes[self.node+1]
        rows = Bounds(self.rows)
        s = node.service
        rows.advance((s, 0., 0., s, s, 0., 0.))
        limits(rows)
        return self.child(rows, "visit", node, node=self.node+1, on_leg=False,
                          last_stop=None if s else self.last_stop)

    def options(self, solver):
        if self.on_leg:
            yield self.visit, ()
            yield self.interrupt, ("break",)
            yield self.interrupt, ("rest",)
        elif solver.route.nodes[self.node].station and not self.charged:
            yield self.charge, ()
            if self.last_stop and (self.last_stop == "break" or solver.rest_sync):
                yield self.charge, (self.last_stop, True)
                yield self.charge, (self.last_stop, False)
        else:
            yield self.drive, ()

    def traceback(self, rho):
        point = self.rows.earliest(trace=True)
        final = point.copy()
        history, reverse = self.history, []
        while history:
            history = history.undo(point, rho, reverse)
        x = point[SOC]/rho
        parent = self.root.arrival
        if not self.root.lower-1e-5 <= x <= self.root.upper+1e-5:
            raise ArithmeticError("Arrival outside its incoming interval")
        if any(abs(r.value(x, rho)-v) > 1e-6 for r, v in zip(parent.resources, point)):
            raise ArithmeticError("Traceback does not match the incoming clocks")
        label = replace(parent, lower=x, upper=x)
        for action in reversed(reverse):
            label = label.extend(action, node=label.node + int(action[0] == "visit"))
        soc = final[SOC]/rho
        label.resources = tuple(ResourceFunction(v) for v in final[:5])
        label.lower = label.upper = soc
        return label, x


class BoundSelection(ConflictSearch):
    """Use ordinary labels and, only on a conflict, local bound intersections."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_rows = self.evaluations = 0
        self.driving_left = [sum(self.route.driving[i:]) for i in range(len(self.route.nodes))]

    def unavoidable(self, label):
        """Lower bound on future interruptions. The current leg is already driven."""
        i = label.node
        driving = self.driving_left[i+int(label.on_leg)]
        work = self.tail[i] - (self.route.driving[i] if label.on_leg else 0.)
        def count(k, addition):
            minimum = max(0., -label.rows.get(negative(UNIT[k]), inf))
            return ceil((minimum+addition-EPS)/LIMITS[k])-1
        r = max(0, count(DR, driving), count(ER, work))
        n = max(0, count(DB, driving), count(EB, work))
        return work + r*MIN_REST_HOURS + max(0, n-r)*MIN_BREAK_HOURS

    def solve(self, time_limit=None):
        start = perf_counter()
        if max(self.required) > self.capacity + EPS:
            return None, True, perf_counter()-start
        best, done, _ = super().solve(time_limit)
        if best is not None:
            self.regular_hours = best.resources[T].value(best.lower, self.rho)
        upper, pending = self.regular_hours, []

        def enqueue(label):
            extra = self.unavoidable(label)
            quick = -label.rows.get(negative(UNIT[T]), inf)+extra
            if quick >= upper-EPS or quick > LIMITS[T]+EPS:
                return
            label.rows.simplify()
            self.max_rows = max(self.max_rows, len(label.rows))
            self.evaluations += 1
            bound = label.rows.earliest()+extra
            if bound < upper-EPS and bound <= LIMITS[T]+EPS:
                heappush(pending, (bound, next(self.sequence), label))

        for conflict in self.conflicts:
            try:
                enqueue(IntervalLabel.begin(conflict, self.rho))
            except Empty:
                pass
        while done and pending:
            if time_limit is not None and perf_counter()-start >= time_limit:
                done = False
                break
            bound, _, label = heappop(pending)
            if bound >= upper-EPS:
                break
            if label.node == len(self.route.nodes)-1:
                best, x = label.traceback(self.rho)
                upper = bound
                self.witness = label, x
                break
            self.suffix_expanded += 1
            for extension, args in label.options(self):
                try:
                    enqueue(extension(self, *args))
                except Empty:
                    continue
        return best, done, perf_counter()-start
