"""Exact piecewise-affine resources; equation numbers refer to the methodology PDF.

SOC is measured in kWh, time in hours. All functions have the common slope rho
or zero. The analytical charging rule and the finite incoming-level rules below
use the same scalar resource extensions.
"""
from dataclasses import dataclass
from math import inf

EPS = 1e-8
TIME, DRIVE_R, DRIVE_B, ELAPSED_R, ELAPSED_B = range(5)
LIMITS = (168.0, 9.0, 4.5, 13.0, 6.0)
BREAK, REST, SPEED = .75, 11.0, 60.0


@dataclass(frozen=True, slots=True)
class Curve:
    """max(a, b + rho*S), equation (14). rho belongs to the solver."""
    a: float
    b: float = -inf

    def value(self, soc, rho):
        return max(self.a, self.b + rho * soc)

    def add(self, duration):
        return Curve(self.a + duration, self.b + duration)

    def shift(self, energy, rho):
        """New SOC = old SOC - energy: evaluate this curve at S + energy."""
        return Curve(self.a, self.b + rho * energy)

    def knot(self, rho):
        return (self.a - self.b) / rho

    def slope(self, lower, upper, rho):
        # Singleton selections are evaluated as scalars, as required on page 10.
        return rho if upper - lower > EPS and (lower + upper) / 2 > self.knot(rho) else 0.0


ZERO = Curve(0.0)


def knots(curves, lower, upper, rho):
    return sorted({lower, upper, *(c.knot(rho) for c in curves
                                  if lower < c.knot(rho) < upper)})


def residual(resources):
    """Equations (7), (20)-(22), including already violated resources."""
    return Curve(max(0.0, *(c.a - limit for c, limit in zip(resources[1:], LIMITS[1:]))),
                 max(c.b - limit for c, limit in zip(resources[1:], LIMITS[1:])))


def window(resources, lower, upper, rho, *, regulatory=True):
    """Intersect with upper resource windows, equations (18)-(19)."""
    for c, limit in zip(resources if regulatory else resources[:1], LIMITS):
        if c.value(lower, rho) > limit + EPS:
            return None
        if c.b != -inf:
            upper = min(upper, (limit - c.b) / rho)
    return (lower, max(lower, upper)) if upper >= lower - EPS else None


def restrict_leq(lower, upper, inequalities, rho):
    """Exact interval intersection of piecewise-linear inequalities f(S)<=g(S).

    Used for the physical residual-driving guard on page 7. Unlike checking
    endpoints only, splitting at every knot also detects interior violations.
    """
    points = knots([c for pair in inequalities for c in pair], lower, upper, rho)
    segments = list(zip(points, points[1:])) or [(lower, upper)]
    answer = []
    for left, right in segments:
        lo, hi = left, right
        for f, g in inequalities:
            d0 = f.value(left, rho) - g.value(left, rho)
            d1 = f.value(right, rho) - g.value(right, rho)
            if d0 > EPS and d1 > EPS:
                lo, hi = 1.0, 0.0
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


class UnsupportedChargingInterval(ValueError):
    """The PDF's finite-selection proof does not cover this resource interval."""

    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic or {}


class ChargingSlopeConflict(UnsupportedChargingInterval):
    """Driving and non-reset elapsed resources prefer different arrival energies."""


@dataclass(frozen=True, slots=True)
class ChargePiece:
    lower: float
    upper: float
    resources: tuple
    incoming_scale: float
    incoming_offset: float
    overlap: float
    context: str | None

    def incoming(self, outgoing):
        return self.incoming_scale * outgoing + self.incoming_offset


def charge_interval(resources, lower, upper, capacity, rho, overlap=0.0,
                    context=None, full=False):
    """Equations (38)-(44), with a separate full-battery singleton.

    Call on one affine incoming interval and one synchronization regime. The
    slope condition (36)/(49) is checked, never assumed after customer service.
    """
    slopes = [c.slope(lower, upper, rho) for c in resources]
    reset = {ELAPSED_B, ELAPSED_R} if context == "rest" else ({ELAPSED_B} if context == "break" else set())
    driving_slope = max(slopes[DRIVE_R], slopes[DRIVE_B])
    if driving_slope and any(slopes[e] < driving_slope for e in (ELAPSED_R, ELAPSED_B) if e not in reset):
        raise ChargingSlopeConflict(
            f"Charging slope condition (36) fails on SOC [{lower:.9g}, {upper:.9g}]: "
            f"slopes={slopes}, synchronization={context}. The supplied methodology "
            "does not specify an exact finite extension for this case.",
            dict(lower_soc_kwh=lower, upper_soc_kwh=upper, slopes=slopes,
                 resource_order=["time", "drive_R", "drive_B", "elapsed_R", "elapsed_B"],
                 synchronization=context))
    # A non-singleton incoming time function must have slope rho (Prop. 1.6).
    if upper - lower > EPS and abs(slopes[TIME] - rho) > EPS:
        raise UnsupportedChargingInterval("Incoming time is not affine with slope rho")
    candidates = []

    def fixed(soc, lo, hi):
        if lo > hi + EPS:
            return
        v = [c.value(soc, rho) for c in resources]
        # At B, charging may fit strictly inside the synchronization window.
        if hi - lo <= EPS:
            extra = max(0.0, rho * (lo - soc) - overlap)
            out = tuple(ZERO if r in reset else Curve(x + (extra if r in (TIME, ELAPSED_R, ELAPSED_B) else 0.0))
                        for r, x in enumerate(v))
        else:
            out = tuple(ZERO if r in reset else
                        (Curve(-inf, x - rho * soc - overlap) if r in (TIME, ELAPSED_R, ELAPSED_B) else Curve(x))
                        for r, x in enumerate(v))
        candidates.append(ChargePiece(lo, hi, out, 0.0, soc, overlap, context))

    if not full:
        if driving_slope:
            fixed(lower, min(lower + overlap / rho, capacity), capacity)
        else:
            lo, hi = lower + overlap / rho, min(upper + overlap / rho, capacity)
            if lo <= hi + EPS:
                out = tuple(ZERO if r in reset else c.shift(-overlap / rho, rho)
                            for r, c in enumerate(resources))
                candidates.append(ChargePiece(lo, max(lo, hi), out, 1.0, -overlap / rho, overlap, context))
            fixed(upper, upper + overlap / rho, capacity)
    # Equation (39): B is NOT obtained by extrapolating the unsaturated interval.
    selected = lower if driving_slope else max(lower, min(upper, capacity - overlap / rho))
    fixed(selected, capacity, capacity)
    return candidates


def direct_charge_breakpoints(resources, lower, upper, capacity, rho, overlap, context,
                              driving, service, target_energy):
    """Incoming SOC boundaries for reaching a route node without another stop.

    target_energy is the minimum requested departure energy (capacity under
    full charging). The least extra charging time at x is
    max(0, rho * (target_energy - x) - overlap). Free synchronized charging
    can leave more energy aboard. Resources are affine on the incoming piece.
    """
    if target_energy > capacity + EPS:
        return []
    target_energy = min(target_energy, capacity)
    elapsed = driving + service
    inequalities = []
    for index, (clock, limit) in enumerate(zip(resources, LIMITS)):
        if index in (DRIVE_B, DRIVE_R):
            inequalities.append((clock, Curve(limit - driving)))
        elif ((index == ELAPSED_B and context in ("break", "rest"))
              or (index == ELAPSED_R and context == "rest")):
            if elapsed > limit + EPS:
                return []
        else:
            slack = limit - elapsed
            # Both branches of the maximum must respect the clock limit.
            inequalities.append((clock, Curve(slack)))
            inequalities.append((clock, Curve(-inf, slack + overlap - rho * target_energy)))

    choices = []
    switch = target_energy - overlap / rho
    for left, right in restrict_leq(lower, upper, inequalities, rho):
        # A clock intersection accepted within EPS may lie just above upper.
        left, right = min(left, upper), min(right, upper)
        choices.extend((left, right))
        if left < switch < right:
            choices.append(switch)
    return choices


def sample_charge_interval(resources, lower, upper, capacity, rho, overlap=0.0, context=None, full=False,
                           *, extra_choices=()):
    """Extend the endpoints, midpoint and any additional incoming breakpoints.

    Each choice uses the scalar PDF REF and retains a continuous outgoing SOC
    interval. It approximates the incoming frontier, not the physical resources.
    """
    pieces = []
    for incoming in sorted({lower, (lower + upper) / 2, upper, *extra_choices}):
        scalar = tuple(Curve(c.value(incoming, rho)) for c in resources)
        pieces.extend(charge_interval(scalar, incoming, incoming, capacity, rho, overlap, context, full))
    return pieces
