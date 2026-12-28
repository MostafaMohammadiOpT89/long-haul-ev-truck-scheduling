"""Resource extension functions (REFs) for the activity network.

An extension produces zero or more partial schedules, each on a continuous
energy interval. The labeling algorithm checks dominance and queues them.
"""
from dataclasses import dataclass
from math import inf

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH
from .resources import (
    EPS, LIMITS, TIME, DRIVE_R, DRIVE_B, ELAPSED_R, ELAPSED_B,
    ResourceFunction, ZERO, residual_driving, restrict_leq,
)


def start(label, duration, consumption, rho):
    """Reserve the energy for the whole leg and enter its fit state."""
    energy = duration * SPEED_KMH * consumption
    lower = max(energy, label.lower)
    if lower > label.upper + EPS:
        return
    # S after reservation corresponds to S + energy before reservation.
    yield label.extend(
        ("start", energy), time_to_next=duration,
        lower=max(0.0, lower - energy), upper=max(0.0, label.upper - energy),
        resources=tuple(clock.shift(energy, rho) for clock in label.resources),
        suffix=label.suffix.shift(energy, rho),
    )


def drive(label, origin, rho):
    """Advance the schedules to a common road position. Energy is already reserved."""
    # The lowest energy has the most time left on every driver clock.
    slack = (limit - clock.value(label.lower, rho)
             for clock, limit in zip(label.resources[1:], LIMITS[1:]))
    # A visit needs time_to_next == 0. Stop driving at the next route
    # node or the first binding driver clock, whichever comes first.
    delta = max(0.0, min(label.time_to_next, *slack))
    yield label.extend(
        ("drive", delta), time_to_next=max(0.0, label.time_to_next - delta),
        resources=tuple(clock.add(delta) for clock in label.resources),
        suffix=label.suffix.add(delta),
    )

    # An immediate break or rest is possible at the origin or after service.
    # A zero drive connects fit to dull. Avoid adding it twice if delta is zero.
    if delta > 0 and label.action and label.action[0] == "start" and not origin.station:
        yield label.extend(("drive", 0.0))


def interruption(label, kind, rho):
    """Break and daily-rest REFs, including energy-dependent interruption locations."""
    duration = MIN_BREAK_HOURS if kind == "break" else MIN_REST_HOURS
    # Some schedules had to stop before the common position. Their residual
    # driving omega occurs AFTER the interruption. It must lie within the
    # uninterrupted driving since the last service, charge or interruption.
    omega = residual_driving(label.resources)
    inequalities = [(omega, label.suffix)]
    for clock, limit in zip(label.resources[1:], LIMITS[1:]):
        # At the actual stopping point: 0 <= clock - omega <= limit.
        inequalities.extend(((omega, clock), (clock, omega.add(limit))))
    if kind == "break":
        # The break must fit into the same working day.
        inequalities.append((label.resources[ELAPSED_R].add(duration), omega.add(LIMITS[ELAPSED_R])))

    # A break or rest changes clocks at the same road position. The successor
    # inherits time_to_next even when the physical interruption occurred earlier.
    for lower, upper in restrict_leq(label.lower, label.upper, inequalities, rho):
        elapsed, daily_driving, _, daily_elapsed, _ = label.resources
        # A break resets two clocks. A daily rest resets all four. At the
        # common position each reset clock has accumulated omega hours again.
        if kind == "break":
            resources = (elapsed.add(duration), daily_driving, omega, daily_elapsed.add(duration), omega)
        else:
            resources = (elapsed.add(duration), omega, omega, omega, omega)
        yield label.extend((kind, omega), lower=lower, upper=upper, resources=resources,
                           suffix=omega, sync_kind=kind)


def visit(label, destination):
    """Finish the leg. Uninterrupted service adds elapsed time but no driving."""
    if label.time_to_next > EPS:
        return
    resources = list(label.resources)
    for index in (TIME, ELAPSED_R, ELAPSED_B):
        resources[index] = resources[index].add(destination.service)
    # A zero-service station preserves a break or rest taken on arrival.
    yield label.extend(("visit", destination), resources=tuple(resources),
                       suffix=ZERO if destination.service > 0 else label.suffix,
                       sync_kind=None if destination.service > 0 else label.sync_kind)


class UnsupportedChargingInterval(ValueError):
    """The charging rule cannot safely select an arrival energy on this interval."""

    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic or {}


class ChargingSlopeConflict(UnsupportedChargingInterval):
    """Driving and elapsed-time limits favour different arrival energies."""


@dataclass(frozen=True, slots=True)
class ChargingInterval:
    """Departure energies and clocks, plus the arrival energy for traceback."""

    lower: float
    upper: float
    resources: tuple[ResourceFunction, ...]
    incoming_scale: float
    incoming_offset: float
    overlap: float
    context: str | None

    def incoming(self, outgoing):
        """Recover arrival kWh for a chosen departure energy on this interval."""
        return self.incoming_scale * outgoing + self.incoming_offset


def charge_interval(resources, lower, upper, capacity, rho, overlap=0.0,
                    context=None, full=False):
    """Charging REF for one affine arrival interval with a fixed overlap option.

    For each departure energy, keep an arrival energy minimizing time and
    all four driver clocks together. When such a choice is unsupported,
    let the labeling algorithm check whether another arrival covers it.
    """
    slopes = [clock.slope(lower, upper, rho) for clock in resources]
    reset = {"rest": {ELAPSED_B, ELAPSED_R}, "break": {ELAPSED_B}, None: set()}[context]
    driving_slope = max(slopes[DRIVE_R], slopes[DRIVE_B])
    if driving_slope and any(slopes[e] < driving_slope for e in (ELAPSED_R, ELAPSED_B) if e not in reset):
        raise ChargingSlopeConflict(
            f"Charging slope condition fails on [{lower:.9g}, {upper:.9g}] kWh: "
            f"slopes={slopes}, synchronization={context}.",
            dict(lower_soc_kwh=lower, upper_soc_kwh=upper, slopes=slopes,
                 resource_order=["time", "drive_R", "drive_B", "elapsed_R", "elapsed_B"],
                 synchronization=context))
    if upper - lower > EPS and abs(slopes[TIME] - rho) > EPS:
        raise UnsupportedChargingInterval("Incoming route time must grow at the charging rate")
    departures = []

    def fixed_arrival(arrival, lo, hi):
        """One arrival energy supports departures from lo to hi kWh."""
        if lo > hi + EPS:
            return
        clocks = []
        for index, clock in enumerate(resources):
            value = clock.value(arrival, rho)
            if index in reset:
                clocks.append(ZERO)
            elif index in (DRIVE_R, DRIVE_B):
                clocks.append(ResourceFunction(value))
            elif hi - lo <= EPS:
                # A single departure, including a battery filled during a break.
                extra = max(0.0, rho * (lo - arrival) - overlap)
                clocks.append(ResourceFunction(value + extra))
            else:
                # Only charging beyond the interruption adds time.
                clocks.append(ResourceFunction(-inf, value - rho * arrival - overlap))
        departures.append(ChargingInterval(lo, hi, tuple(clocks), 0.0, arrival, overlap, context))

    free_energy = overlap / rho
    if not full:
        if driving_slope:
            # More arrival energy would increase driving since a reset.
            fixed_arrival(lower, min(lower + free_energy, capacity), capacity)
        else:
            # With constant driving clocks, use the largest compatible arrival.
            # First use the overlap alone, then charge longer from the upper bound.
            lo, hi = lower + free_energy, min(upper + free_energy, capacity)
            if lo <= hi + EPS:
                clocks = tuple(ZERO if i in reset else clock.shift(-free_energy, rho)
                               for i, clock in enumerate(resources))
                departures.append(ChargingInterval(lo, max(lo, hi), clocks, 1.0, -free_energy, overlap, context))
            fixed_arrival(upper, upper + free_energy, capacity)

    # Both policies allow a full battery. It can fill before the interruption
    # ends, so evaluate capacity separately even if an interval reaches it.
    selected = lower if driving_slope else max(lower, min(upper, capacity - free_energy))
    fixed_arrival(selected, capacity, capacity)
    return departures
