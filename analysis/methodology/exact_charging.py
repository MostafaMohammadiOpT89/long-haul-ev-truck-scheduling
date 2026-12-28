"""Exact continuous representation of ONE charging extension on an affine cell.

This research prototype retains both incoming SOC x and outgoing SOC y. It
does not implement a complete labeling algorithm or prove its exactness.
Domains are intersections of linear inequalities, without SOC sampling.
"""
from dataclasses import dataclass
from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, TIME_LIMITS as LIMITS
from policies.labeling.functional.resources import TIME, ELAPSED_R, ELAPSED_B


@dataclass(frozen=True)
class Affine2:
    constant: float
    incoming: float
    outgoing: float = 0.0

    def value(self, x, y):
        return self.constant + self.incoming * x + self.outgoing * y


@dataclass(frozen=True)
class ChargingRegion:
    resources: tuple
    constraints: tuple  # a*x + b*y <= c

    def incoming_interval(self, outgoing, extra_upper_bounds=None):
        """Analytically intersect a fixed-y slice with joint resource bounds."""
        lower, upper = -float("inf"), float("inf")
        constraints = list(self.constraints)
        if extra_upper_bounds:
            for index, limit in extra_upper_bounds.items():
                f = self.resources[index]
                constraints.append((f.incoming, f.outgoing, limit - f.constant))
        for a, b, c in constraints:
            right = c - b * outgoing
            if a > 0:
                upper = min(upper, right / a)
            elif a < 0:
                lower = max(lower, right / a)
            elif right < -1e-9:
                return None
        return (lower, max(lower, upper)) if lower <= upper + 1e-9 else None


def charging_regions(intercepts, slopes, lower, upper, capacity, rho, context=None):
    """Table 4 as affine regions, without the incoming-SOC selection assumption.

    Input resources are a_r + beta_r*x on one interval with a fixed actual
    synchronization regime. Split at resource breakpoints and changes in overlap beforehand.
    """
    if len(intercepts) != 5 or len(slopes) != 5 or not (0 <= lower <= upper <= capacity) or rho <= 0:
        raise ValueError("Expected five affine resources and a valid incoming SOC interval")
    h = {None: 0.0, "break": MIN_BREAK_HOURS, "rest": MIN_REST_HOURS}[context]
    reset = {ELAPSED_R, ELAPSED_B} if context == "rest" else {ELAPSED_B} if context == "break" else set()
    domain = ((-1.0, 0.0, -lower), (1.0, 0.0, upper), (0.0, -1.0, 0.0), (0.0, 1.0, capacity))
    answer = []
    # Positive/uncovered charging: tau=rho*(y-x)-h, y>=x+h/rho.
    # Saturated free charging: y=B, x>=B-h/rho, tau=0.
    for free in (False, True):
        if free and upper < capacity - h / rho:
            continue
        functions = []
        for r, (a, beta) in enumerate(zip(intercepts, slopes)):
            if r in reset:
                functions.append(Affine2(0.0, 0.0))
            elif not free and r in (TIME, ELAPSED_R, ELAPSED_B):
                functions.append(Affine2(a - h, beta - rho, rho))
            else:
                functions.append(Affine2(a, beta))
        inequalities = list(domain)
        inequalities.extend(((0.0, -1.0, -capacity), (-1.0, 0.0, -(capacity - h / rho)))
                            if free else ((1.0, -1.0, -h / rho),))
        inequalities.extend((f.incoming, f.outgoing, limit - f.constant) for f, limit in zip(functions, LIMITS))
        answer.append(ChargingRegion(tuple(functions), tuple(inequalities)))
    return tuple(answer)
