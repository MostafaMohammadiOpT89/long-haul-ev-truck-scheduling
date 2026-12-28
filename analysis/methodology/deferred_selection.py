"""Partial charging with deferred selection on incompatible arrival intervals.

This research variant shares the functional search and its traceback. Only an
arrival arc with competing resource slopes starts a constrained continuation.
One such label describes ONE activity sequence. Its continuous decisions
stay variable until the destination. No auxiliary exact solver is called.

All expressions are in hours, including battery energy divided by power.
Column 0 is a constant. The remaining columns are decision variables.
"""
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from math import ceil
from time import perf_counter

import numpy as np
from scipy.optimize import linprog

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from ._charging_conflicts import Conflict, ConflictSearch, postponement_end
from policies.labeling.functional.resource_extensions import ChargingInterval
from policies.labeling.functional.resources import (
    DRIVE_B, DRIVE_R, ELAPSED_B, ELAPSED_R, EPS, LIMITS, TIME, ZERO,
    ResourceFunction,
)

DURATION = {None: 0., "break": MIN_BREAK_HOURS, "rest": MIN_REST_HOURS}
# Rows of the affine state matrix, after the five clocks.
ENERGY, LEFT = 5, 6


@dataclass
class Continuation:
    """A linear description. Every row a of restrictions means a @ (1,z) <= 0."""
    root: Conflict
    node: int
    on_leg: bool
    state: np.ndarray
    restrictions: list
    history: tuple = ()
    last_stop: str | None = None

    @classmethod
    def begin(cls, conflict, rho):
        a, lo, hi = conflict.arrival, conflict.lower, conflict.upper
        # z[0] is the energy above the low endpoint, in charging hours.
        state = np.zeros((7, 2))
        for i, clock in enumerate(a.resources):
            state[i] = clock.value(lo, rho), clock.slope(lo, hi, rho) / rho
        state[ENERGY] = lo * rho, 1.
        return cls(conflict, a.node, False, state, [np.array([(lo - hi)*rho, 1.])])

    def fork(self, variables, *actions):
        # Earlier constraints have implicit trailing zeros. No shared row is modified.
        return replace(self, state=np.pad(self.state, ((0, 0), (0, variables))),
                       restrictions=self.restrictions.copy(), history=self.history + actions)

    def limit(self, expression, maximum=0.):
        row = expression.copy()
        row[0] -= maximum
        self.restrictions.append(row)

    def windows(self):
        for clock, limit in zip(self.state, LIMITS):
            self.limit(clock, limit)

    def minimize(self, objective):
        """Optimize for a bound only. The optimizer is never fixed in a child."""
        matrix = np.zeros((len(self.restrictions), objective.size))
        for target, row in zip(matrix, self.restrictions):
            target[:len(row)] = row
        result = linprog(objective[1:], A_ub=matrix[:, 1:], b_ub=-matrix[:, 0],
                         bounds=(0., None), method="highs",
                         options={"primal_feasibility_tolerance": 1e-9,
                                  "dual_feasibility_tolerance": 1e-9})
        if result.status == 2:
            return None
        if not result.success:
            raise ArithmeticError(result.message)
        return np.r_[1., result.x]

    def start(self, solver, context=None):
        """If applicable, charge once at this station. Reserve the next leg."""
        i = self.node
        station = solver.route.nodes[i].station
        n = self.state.shape[1]
        d = solver.route.driving[i]
        energy = d * SPEED_KMH * solver.consumption
        actions = (("charge", n, context),) if station else ()
        child = self.fork(int(station) + int(bool(context)), *actions, ("start", energy))
        a = child.state
        if station:
            a[ENERGY, n] += 1
            child.limit(a[ENERGY], solver.capacity * solver.rho)
            if context:
                # The preceding stop must be here. Its reset clock measures
                # intervening driving. No service or charge may intervene.
                child.limit(a[ELAPSED_R if context == "rest" else ELAPSED_B])
                # Extra delay >= charging duration minus the window. Minimizing
                # time at the destination makes this inequality tight if needed.
                row = np.zeros(n + 2)
                row[n:] = 1., -1.
                child.limit(row, DURATION[context])
                a[TIME, n + 1] += 1.
                if context == "break":
                    a[ELAPSED_R, n + 1] += 1.
            else:
                a[[TIME, ELAPSED_R, ELAPSED_B], n] += 1.
            # Energy for the entire stretch up to the next station is needed
            # already here, even if several customer visits intervene.
            child.limit(-a[ENERGY], -solver.required[i] * solver.rho)
            child.windows()
            child.last_stop = None
        a[ENERGY, 0] -= energy * solver.rho
        child.limit(-a[ENERGY])
        a[LEFT, 0] = d
        child.on_leg = True
        return child

    def interrupt(self, kind):
        """Drive any feasible part of this leg, possibly zero, then interrupt."""
        n = self.state.shape[1]
        child = self.fork(1, ("drive", n), (kind, ZERO))
        a = child.state
        a[:5, n] += 1.
        a[LEFT, n] -= 1.
        child.limit(-a[LEFT])
        child.windows()
        a[TIME, 0] += DURATION[kind]
        if kind == "rest":
            a[1:5] = 0.
        else:
            a[ELAPSED_R, 0] += DURATION[kind]
            a[[DRIVE_B, ELAPSED_B]] = 0.
        child.windows()
        child.last_stop = kind
        return child

    def finish(self, destination):
        """Drive the remainder, then perform the entire service without a stop."""
        child = self.fork(0, ("drive", self.state[LEFT]), ("visit", destination))
        a = child.state
        a[:5] += a[LEFT]
        a[LEFT] = 0.
        a[[TIME, ELAPSED_R, ELAPSED_B], 0] += destination.service
        child.windows()
        child.node += 1
        child.on_leg = False
        if destination.service > 0:
            child.last_stop = None
        return child

    def successors(self, solver):
        if self.on_leg:
            yield self.finish(solver.route.nodes[self.node + 1])
            yield self.interrupt("break")
            yield self.interrupt("rest")
        else:
            yield self.start(solver)
            if (solver.route.nodes[self.node].station and self.last_stop
                    and (self.last_stop != "rest" or solver.rest_sync)):
                yield self.start(solver, self.last_stop)

    def traceback(self, point, rho):
        """Link the optimized suffix to the existing functional predecessor chain."""
        x = self.root.lower + point[1] / rho
        label = replace(self.root.arrival, lower=x, upper=x)
        soc = x
        for action in self.history:
            kind, arg, *_ = action
            if kind == "charge":
                context = action[2]
                outgoing = soc + point[arg] / rho
                interval = ChargingInterval(outgoing, outgoing, (), 0., soc, DURATION[context], context)
                soc = outgoing
                action = (kind, interval)
            elif kind == "drive":
                hours = point[arg] if isinstance(arg, int) else arg @ point[:arg.size]
                action = (kind, float(hours))
            elif kind == "start":
                soc -= arg
            label = label.extend(action, node=label.node + int(kind == "visit"), lower=soc, upper=soc)
        label.resources = tuple(ResourceFunction(float(v)) for v in self.state[:5] @ point)
        return label

    def optimal_arrivals(self, point, rho):
        """Project the optimal face of THIS completed history onto its first SOC."""
        face = self.fork(0)
        face.limit(self.state[TIME], float(self.state[TIME] @ point))
        x = np.zeros_like(point)
        x[1] = 1.
        return tuple(float(self.root.lower + face.minimize(sign * x)[1] / rho)
                     for sign in (1., -1.))


class DeferredSelection(ConflictSearch):
    """Research variant that solves a linear program for each partial history."""

    def __init__(self, *args, **kwargs):
        self.lp_count = self.max_variables = 0
        super().__init__(*args, **kwargs)

    def bound(self, branch):
        """Return an affine lower bound on the total time of any completion.

        Driving before a future interruption and the distance still to drive
        cancel. Nonnegative variable coefficients let us use the constant
        part as a lower bound. Negative coefficients require a weaker bound.
        """
        a, i = branch.state, branch.node
        hours = self.tail[i] - (self.route.driving[i] if branch.on_leg else 0.)
        bound = a[TIME] + a[LEFT]
        bound[0] += hours
        remaining = sum(self.route.driving[i+int(branch.on_leg):])
        def needed(k, tail):
            expr = a[k] + a[LEFT]
            minimum = expr[0] if np.all(expr[1:] >= 0.) else 0.
            return ceil((minimum + tail - EPS) / LIMITS[k]) - 1
        rests = max(0, needed(DRIVE_R, remaining), needed(ELAPSED_R, hours))
        stops = max(0, needed(DRIVE_B, remaining), needed(ELAPSED_B, hours))
        bound[0] += rests * MIN_REST_HOURS + max(0, stops - rests) * MIN_BREAK_HOURS
        return bound

    def solve(self, time_limit=None):
        started = perf_counter()
        if max(self.required) > self.capacity + EPS:
            return None, True, perf_counter() - started
        best, done, _ = super().solve(time_limit)
        if best is not None:
            self.regular_hours = best.resources[TIME].value(best.lower, self.rho)
        upper = self.regular_hours
        pending = []
        def enqueue(branch):
            bound = self.bound(branch)
            if bound[0] > LIMITS[TIME] + EPS or bound[0] >= upper - EPS:
                return
            heappush(pending, (bound[0], next(self.sequence), branch, bound))

        for conflict in self.conflicts:
            enqueue(Continuation.begin(conflict, self.rho))
        while done and pending:
            if time_limit is not None and perf_counter() - started >= time_limit:
                done = False
                break
            estimate, _, branch, bound = heappop(pending)
            if estimate >= upper - EPS:
                break
            self.lp_count += 1
            self.max_variables = max(self.max_variables, len(bound) - 1)
            point = branch.minimize(bound)
            if point is None:
                continue
            minimum = float(bound @ point)
            if minimum >= upper - EPS or minimum > LIMITS[TIME] + EPS:
                continue
            if branch.node == len(self.route.nodes) - 1:
                best, upper = branch.traceback(point, self.rho), minimum
                self.witness = branch, point
                continue
            self.suffix_expanded += 1
            for child in branch.successors(self):
                enqueue(child)
        return best, done, perf_counter() - started
