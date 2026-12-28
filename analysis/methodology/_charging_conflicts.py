"""Ordinary functional search and the local test for postponing breaks."""
from dataclasses import dataclass
from math import inf, isfinite

from main_parameter_settings import MIN_BREAK_HOURS, SPEED_KMH
from policies.labeling.functional.labeling_algorithm import LabelingAlgorithm
from policies.labeling.functional.network import station_section_conditions
from policies.labeling.functional.resources import (
    DRIVE_B, DRIVE_R, ELAPSED_B, ELAPSED_R, EPS, LIMITS, Label,
)


@dataclass(frozen=True)
class Conflict:
    arrival: Label
    lower: float
    upper: float


def postponement_end(label, rho):
    """Highest SOC allowing ALL breaks since the last rest to move to this station.

    On a conflicting affine interval both daily clocks increase with slope
    rho. There must be no intervening charge. Earlier service is allowed.
    Return -infinity when this sufficient test is inapplicable.
    """
    ancestor, breaks = label, 0
    while ancestor.parent and ancestor.action[0] not in {"charge", "rest"}:
        breaks += ancestor.action[0] == "break"
        ancestor = ancestor.parent
    if not breaks or not ancestor.action or ancestor.action[0] != "rest":
        return -inf
    driving, elapsed = label.resources[DRIVE_R], label.resources[ELAPSED_R]
    cap = LIMITS[ELAPSED_B] + breaks * MIN_BREAK_HOURS
    if driving.constant > LIMITS[DRIVE_B] or elapsed.constant > cap:
        return -inf
    return min((LIMITS[DRIVE_B] - driving.intercept) / rho,
               (cap - elapsed.intercept) / rho)


class ConflictSearch(LabelingAlgorithm):
    """Partial charging without a station-gap requirement. One solve per object."""

    def __init__(self, *args, postpone=True, **kwargs):
        self.postpone = postpone
        self.covered = self.split = 0
        super().__init__(*args, **kwargs)
        self.required = [0.] * len(self.route.nodes)
        for i in reversed(range(len(self.route.driving))):
            self.required[i] = self.route.driving[i] * SPEED_KMH * self.consumption
            if not self.route.nodes[i + 1].station:
                self.required[i] += self.required[i + 1]

    def check_sections(self):
        # Check input conventions but do not use the station-gap pruning rule.
        station_section_conditions(self.route)
        if self.policy != "partial":
            raise ValueError("Deferred selection is for partial charging")
        if not all(isfinite(x) for x in (self.capacity, self.rho, self.consumption)):
            raise ValueError("Require finite physical parameters")
        self.conflicts = []
        self.suffix_expanded = 0
        self.witness = None
        self.regular_hours = inf
        return None

    def handle_conflict(self, label, lower, upper, overlap, context, error):
        if context or overlap:
            raise error  # A genuine slope conflict has no usable overlap.
        if self.postpone:
            cut = postponement_end(label, self.rho)
            if cut >= upper:
                self.covered += 1
                return ()
            if cut > lower:
                # Keep the shared boundary. Selection there can also use the
                # station break from an ordinary, separately generated label.
                self.split += 1
                lower = cut
        self.conflicts.append(Conflict(label, lower, upper))
        return ()  # The ordinary search still handles all boundary energies.

    def extend(self, label, activity):
        yield from super().extend(label, activity)
        # Explicitly preserve an interruption immediately AFTER charging when
        # it cannot be moved into a synchronized daily rest.
        if (activity == "drive" and not self.rest_sync and label.action[0] == "start"
                and self.route.nodes[label.node].station and label.time_to_next > EPS):
            yield label.extend(("drive", 0.))
