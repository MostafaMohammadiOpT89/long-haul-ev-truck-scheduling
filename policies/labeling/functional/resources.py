"""Seven resources of a partial schedule, in hours and kWh.

Label.time_to_next (timeToNext) is one number shared by the whole label.
Label.lower and Label.upper bound the continuous SOC interval.
Label.resources stores five functions of SOC in a fixed order.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import inf

from main_parameter_settings import TIME_LIMITS as LIMITS

EPS = 1e-8  # Numerical tolerance for resource comparisons.

# These integers are tuple positions, never hours. A fixed order lets every
# label share the same indices and avoids a dictionary per label. For example,
# label.resources[DRIVE_B] is a clock function and LIMITS[DRIVE_B] its cap.
# Both tuples use index 0 for total time and [1:] for the four driver clocks.
# R denotes the last daily rest. B denotes the last break or daily rest.
TIME = 0       # Total time since the start of the route
DRIVE_R = 1    # Driving since the last daily rest
DRIVE_B = 2    # Driving since the last break or daily rest
ELAPSED_R = 3  # Time since the last daily rest, including breaks
ELAPSED_B = 4  # Time since the last break or daily rest


@dataclass(frozen=True, slots=True)
class ResourceFunction:
    """Hours at energy S are max(constant, intercept + rho * S).

    rho is the time to charge one kWh. A clock can stay constant, grow
    with charging time, or switch from constant to growing at a breakpoint.
    An intercept of -infinity gives a constant. A constant of -infinity
    gives a straight line across the entire interval.
    """
    constant: float
    intercept: float = -inf

    def value(self, soc, rho):
        return max(self.constant, self.intercept + rho * soc)

    def add(self, duration):
        """Increase the clock by the same duration at every energy level."""
        return ResourceFunction(self.constant + duration, self.intercept + duration)

    def shift(self, energy, rho):
        """After reserving energy, a new level S corresponds to the old S + energy."""
        return ResourceFunction(self.constant, self.intercept + rho * energy)

    def breakpoint(self, rho):
        return (self.constant - self.intercept) / rho

    def slope(self, lower, upper, rho):
        """Slope on an interval already split at every breakpoint."""
        return rho if upper - lower > EPS and upper > self.breakpoint(rho) else 0.0


ZERO = ResourceFunction(0.0)


@dataclass(slots=True, eq=False)
class Label:
    """One partial activity sequence, with continuous choices of battery energy.

    Every energy between lower and upper indexes one consistent set of clock
    values. At an intermediate position the clocks can still be provisional
    until a break or rest has been placed. The parent chain records how to
    recover the schedule for a chosen energy.
    """

    node: int  # Route index. At fit/dull this is the start of the current leg.
    state: str  # "original" (route node), "fit" or "dull"
    # timeToNext ranges from zero to the leg duration. All schedules in
    # this label share one road position, so no sixth clock index is needed.
    time_to_next: float
    # A start reserves the next leg's energy. On arrival the bounds
    # again describe physical battery energy.
    lower: float  # Minimum energy in kWh, after any leg reservation.
    upper: float  # Maximum energy in kWh, after any leg reservation.
    resources: tuple[ResourceFunction, ...]  # Route time and four clocks in LIMITS order.
    # Additional information for placing interruptions and tracing back.
    suffix: ResourceFunction = ZERO  # Uninterrupted driving available for placing a stop.
    sync_kind: str | None = None  # A break or rest that could overlap charging.
    parent: Label | None = None
    action: tuple = ()  # Activity and data for traceback.
    dead: bool = False  # Dominated while waiting in the queue.

    def extend(self, action, **changes):
        """Create a successor without changing the predecessor used in traceback."""
        return replace(self, parent=self, action=action, dead=False, **changes)


def interval_boundaries(resources, lower, upper, rho):
    """Include both endpoints and all interior resource breakpoints."""
    breakpoints = (resource.breakpoint(rho) for resource in resources)
    return sorted({lower, upper, *(x for x in breakpoints if lower < x < upper)})


def residual_driving(resources):
    """Driving after an interruption needed to reach the common position.

    Each minute of driving moves all four driver clocks by one minute.
    Their largest excess determines how far back the interruption belongs.
    """
    clocks = tuple(zip(resources[1:], LIMITS[1:]))
    return ResourceFunction(
        max(0.0, *(clock.constant - limit for clock, limit in clocks)),
        max(clock.intercept - limit for clock, limit in clocks),
    )


def feasible_interval(resources, lower, upper, rho, *, regulatory=True):
    """Restrict the energy interval to the upper limits on the time resources.

    All functions are nondecreasing. If the lowest energy already violates
    a limit, no energy survives. While driving, a modified break or rest
    can still correct the driver clocks, so only the route horizon applies.
    """
    for clock, limit in zip(resources if regulatory else resources[:1], LIMITS):
        if clock.value(lower, rho) > limit + EPS:
            return None
        if clock.intercept != -inf:
            upper = min(upper, (limit - clock.intercept) / rho)
    return (lower, max(lower, upper)) if upper >= lower - EPS else None


def restrict_leq(lower, upper, inequalities, rho):
    """Find energy intervals satisfying all inequalities f(S) <= g(S).

    Between successive breakpoints every difference is linear. Clip the
    interval at each crossing, then join adjacent feasible intervals.
    """
    points = interval_boundaries([c for pair in inequalities for c in pair], lower, upper, rho)
    segments = list(zip(points, points[1:])) or [(lower, upper)]
    answer = []
    for left, right in segments:
        lo, hi = left, right
        for f, g in inequalities:
            d0 = f.value(left, rho) - g.value(left, rho)
            d1 = f.value(right, rho) - g.value(right, rho)
            if d0 > EPS and d1 > EPS:
                lo, hi = 1.0, 0.0  # Empty intersection on this interval.
                break
            if (d0 > EPS) != (d1 > EPS):
                crossing = left + (right - left) * (-d0) / (d1 - d0)
                if d0 > EPS:
                    lo = max(lo, crossing)
                else:
                    hi = min(hi, crossing)
        if lo <= hi + EPS:
            lo, hi = lo, max(lo, hi)
            if answer and lo <= answer[-1][1] + EPS:
                answer[-1] = (answer[-1][0], hi)
            else:
                answer.append((lo, hi))
    return answer
