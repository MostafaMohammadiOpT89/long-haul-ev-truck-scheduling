"""Historical arrival choices for the constructed counterexamples only.

The paper solver never imports this module. Keep these unsuccessful rules
reproducible when comparing the constructed routes with continuous search.
"""
from bisect import bisect_left
from math import inf

from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.resource_extensions import charge_interval
from policies.labeling.functional.resources import (
    DRIVE_B, DRIVE_R, ELAPSED_B, ELAPSED_R, EPS, LIMITS, ResourceFunction,
    restrict_leq,
)
from policies.labeling.functional.labeling_algorithm import LabelingAlgorithm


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
            inequalities.append((clock, ResourceFunction(limit - driving)))
        elif ((index == ELAPSED_B and context in ("break", "rest"))
              or (index == ELAPSED_R and context == "rest")):
            if elapsed > limit + EPS:
                return []
        else:
            slack = limit - elapsed
            # Both branches of the maximum must respect the clock limit.
            inequalities.append((clock, ResourceFunction(slack)))
            inequalities.append((clock, ResourceFunction(-inf, slack + overlap - rho * target_energy)))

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
        scalar = tuple(ResourceFunction(c.value(incoming, rho)) for c in resources)
        pieces.extend(charge_interval(scalar, incoming, incoming, capacity, rho, overlap, context, full))
    return pieces


class Solver(LabelingAlgorithm):
    """Replay the earlier experimental choices outside the manuscript domain."""

    def __init__(self, *args, charging_fallback="sample", **kwargs):
        if charging_fallback not in {"sample", "breakpoints", "multistation"}:
            raise ValueError(charging_fallback)
        super().__init__(*args, **kwargs)
        self.charging_fallback = charging_fallback
        self.fallback_count = 0

    def check_sections(self):
        return None

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        self.fallback_count += 1
        extra = () if self.charging_fallback == "sample" else self.charging_breakpoints(
            label, lower, upper, overlap, context)
        return sample_charge_interval(label.resources, lower, upper, self.capacity, self.rho,
                                      overlap, context, full=self.policy == "full", extra_choices=extra)

    def charging_breakpoints(self, label, lower, upper, overlap, context):
        """Consider each target before another break/rest, with the selected charging rule."""
        driving = service = 0.0
        choices = set()
        station_positions = [0.0]  # cumulative energy use at charging opportunities
        multistation = self.charging_fallback == "multistation"
        for i in range(label.node, len(self.route.driving)):
            driving += self.route.driving[i]
            service += self.route.nodes[i + 1].service
            energy = driving * SPEED_KMH * self.consumption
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
