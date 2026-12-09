"""Paper parameter settings shared by single runs, experiments and analysis.

Edit the values here. define_experiments.py describes which combinations to run
and their order; experiments/schema.py checks and serializes individual jobs.
"""

LABELING_ALGORITHM = "legacy"  # Choices: "legacy", "functional" (PDF), "exact" (continuous sets).
FUNCTIONAL_CHARGING_FALLBACK = "sample"  # Also: "stop", "breakpoints", "multistation", "structural" (manuscript).

# Table 6: the base physical scenario, with overnight charging available.
BASE_SCENARIO = {
    "battery_kwh": 500.0,
    "charging_power_kw": 350.0,
    "station_spacing_km": 60.0,
    "consumption_kwh_per_km": 1.49,
    "rest_charge_sync": True,
    "t_sync_hours": 1.0,  # Driver-inspired heuristic only.
}

# Section 5.1 / Figure 8: alternative values, changing ONE parameter at a time.
# The base value is already covered by the base experiment; omit it here.
# Dictionary order follows the four panels of Figure 8.
SENSITIVITY_VALUES = {
    "battery_kwh": [300.0, 750.0, 1000.0],
    "charging_power_kw": [500.0, 1000.0],
    "station_spacing_km": [40.0, 80.0, 100.0],
    "consumption_kwh_per_km": [1.12, 2.08],
}

# Section 5.3 / Figure 12: overlap heuristic, in hours (0 to 120 minutes).
SYNCHRONIZATION_HORIZONS_HOURS = [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]

# Diesel reference: make battery constraints nonbinding in the labeling solver.
DIESEL_BATTERY_KWH = 100_000_000.0
