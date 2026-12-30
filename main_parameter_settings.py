"""Shared model assumptions, scenario defaults and experimental settings.

The model assumptions apply to the whole dataset. Scenario values can vary
between jobs. define_experiments.py lists the combinations to run.
"""
import math
from typing import NamedTuple


class TimeLimits(NamedTuple):
    """Maximum hours in the order used by both labeling algorithms."""

    route_time: float
    driving_since_rest: float
    driving_since_break: float
    elapsed_since_rest: float
    elapsed_since_break: float


# Shared travel and driver assumptions
# Speed must agree with the distance and travel-time matrices of the dataset.
SPEED_KMH = 60.0
MIN_BREAK_HOURS = 0.75  # 45 minutes
MIN_REST_HOURS = 11.0   # Daily rest

# A daily rest resets all four driver clocks. A break resets only the two
# "since break" clocks. Service and charging outside interruptions count as elapsed time.
TIME_LIMITS = TimeLimits(
    route_time=168.0,  # Planning horizon for labeling
    driving_since_rest=9.0,
    driving_since_break=4.5,
    elapsed_since_rest=13.0,  # Includes breaks
    elapsed_since_break=6.0,
)

if not all(math.isfinite(x) and x > 0 for x in (SPEED_KMH, MIN_BREAK_HOURS, MIN_REST_HOURS, *TIME_LIMITS)):
    raise ValueError("Travel speed, interruption durations and time limits must be finite and positive")


def model_assumptions():
    """Record the actual values with a batch, even if this file changes later."""
    return {
        "speed_kmh": SPEED_KMH,
        "min_break_hours": MIN_BREAK_HOURS,
        "min_rest_hours": MIN_REST_HOURS,
        "time_limits_hours": TIME_LIMITS._asdict(),
    }


# Base scenario
BASE_SCENARIO = {
    "battery_kwh": 500.0,
    "charging_power_kw": 350.0,
    "station_spacing_km": 60.0,  # Stations at 60, 120, ... km from the origin, before the destination.
    "consumption_kwh_per_km": 1.49,
    "rest_charge_sync": True,  # False disables charging during daily rests. Break charging stays on.
    "t_sync_hours": 1.0,  # Driver-inspired heuristic only.
}

# Experiments
# Vary one parameter at a time. The base experiment already covers the default values.
SENSITIVITY_VALUES = {
    "battery_kwh": [300.0, 750.0, 1000.0],
    "charging_power_kw": [500.0, 1000.0],
    "station_spacing_km": [40.0, 80.0, 100.0],
    "consumption_kwh_per_km": [1.12, 2.08],
}

# Synchronization horizons for the overlap heuristic, in hours (0 to 120 minutes).
SYNCHRONIZATION_HORIZONS_HOURS = [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]

# Make battery constraints nonbinding for the diesel reference.
DIESEL_BATTERY_KWH = 100_000_000.0

# Algorithm selection
LABELING_ALGORITHM = "functional"  # Use "exact" for the separate continuous labeling algorithm.
