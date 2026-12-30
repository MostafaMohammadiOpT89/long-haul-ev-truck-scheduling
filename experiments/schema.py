"""Job structure, validation and portable identity; paper values live in main_parameter_settings.py."""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from pathlib import Path

from common.route import STATION_PLACEMENT
from common.paths import ROOT, BENCHMARK
from common.hashing import input_sha256
from main_parameter_settings import BASE_SCENARIO, DIESEL_BATTERY_KWH, LABELING_ALGORITHM

METHODS = ("partial", "full", "heuristic_overlap", "diesel")
LABELING_ALGORITHMS = ("functional", "polyhedral")
SCHEMA_VERSION = 3


def functional_mode(method, rest_charge_sync):
    """Return the charging rule for each functional experiment."""
    if method == "diesel":
        return None
    return "structural" if method == "partial" and rest_charge_sync else "polyhedral"


def normalize_labeling_names(config):
    """Accept stored version 3 plans and results from before the algorithm rename."""
    for field in ("labeling_algorithm", "charging_fallback", "solver_used"):
        if config.get(field) == "exact":
            config[field] = "polyhedral"


def paper_instances():
    return [s.strip() for s in (ROOT / "instances/PAPER_INSTANCE_SET_43.txt").read_text().splitlines()
            if s.strip() and not s.startswith("#")]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Scenario:
    battery_kwh: float = BASE_SCENARIO["battery_kwh"]
    charging_power_kw: float = BASE_SCENARIO["charging_power_kw"]
    station_spacing_km: float = BASE_SCENARIO["station_spacing_km"]
    consumption_kwh_per_km: float = BASE_SCENARIO["consumption_kwh_per_km"]
    rest_charge_sync: bool = BASE_SCENARIO["rest_charge_sync"]
    t_sync_hours: float = BASE_SCENARIO["t_sync_hours"]

    def with_changes(self, **changes):
        return replace(self, **changes)


def make_job(instance, scenario=None, method="partial", families=(), *, labeling_algorithm=LABELING_ALGORITHM):
    if scenario is None:
        scenario = Scenario()
    if instance not in paper_instances():
        raise ValueError(f"Instance is not in the 43-route paper set: {instance}")
    if method not in METHODS:
        raise ValueError(f"Unknown method: {method}")
    if labeling_algorithm not in LABELING_ALGORITHMS:
        raise ValueError(f"Unknown labeling algorithm: {labeling_algorithm}")
    config = asdict(scenario)
    for key, value in config.items():
        if key == "rest_charge_sync":
            if type(value) is not bool:
                raise ValueError("rest_charge_sync must be a boolean")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or (key != "t_sync_hours" and value == 0):
            raise ValueError(f"Invalid {key}: {value}")
        else:
            config[key] = float(value)
    if method.startswith("heuristic") and not scenario.rest_charge_sync:
        raise ValueError("The paper's overnight-off experiment uses the partial labeling method")
    if method == "diesel":
        config["battery_kwh"] = DIESEL_BATTERY_KWH
    # Horizons only apply to the heuristic, so irrelevant values cannot duplicate jobs.
    if not method.startswith("heuristic"):
        config["t_sync_hours"] = None
    folder = BENCHMARK / instance
    paths = [folder / (instance + suffix) for suffix in (".txt", "_DistanceMatrix.csv", "_TimeMatrix.csv")]
    hashes = {p.relative_to(ROOT).as_posix(): input_sha256(p) for p in paths}
    config.update(instance_id=instance, method=method, station_placement=STATION_PLACEMENT)
    if not method.startswith("heuristic"):
        config["labeling_algorithm"] = labeling_algorithm
        if labeling_algorithm == "functional":
            mode = functional_mode(method, scenario.rest_charge_sync)
            if mode is not None:
                config["charging_fallback"] = mode
    # Keep the original version 3 encoding only for the hash. Renaming the
    # representation must preserve the identity of the published experiments.
    identity = dict(config)
    for field in ("labeling_algorithm", "charging_fallback"):
        if identity.get(field) == "polyhedral":
            identity[field] = "exact"
    run_id = instance + "__" + method + "__" + digest({"configuration": identity, "inputs": hashes})[:16]
    return dict(run_id=run_id, configuration=config, input_sha256=hashes, families=sorted(set(families)))


def validate_job(job):
    config = dict(job["configuration"])
    if config.pop("station_placement", None) != STATION_PLACEMENT:
        raise ValueError("Station placement changed. Regenerate this plan with define_experiments.py.")
    instance, method = config.pop("instance_id"), config.pop("method")
    algorithm = config.pop("labeling_algorithm", None)
    mode = config.pop("charging_fallback", None)
    if not method.startswith("heuristic"):
        expected = functional_mode(method, config["rest_charge_sync"]) if algorithm == "functional" else None
        if algorithm not in LABELING_ALGORITHMS or mode != expected:
            raise ValueError("Retired or invalid labeling settings. Regenerate this plan with define_experiments.py.")
    if config.get("t_sync_hours") is None:
        config["t_sync_hours"] = BASE_SCENARIO["t_sync_hours"]
    rebuilt = make_job(instance, Scenario(**config), method, job["families"], labeling_algorithm=algorithm or LABELING_ALGORITHM)
    if rebuilt != job:
        raise ValueError(f"Job settings, identifier or input hashes changed: {job['run_id']}")
    return job


def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    if plan.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported experiment plan schema; regenerate with define_experiments.py")
    jobs = plan["jobs"]
    if not jobs or len({j["run_id"] for j in jobs}) != len(jobs):
        raise ValueError("The experiment plan is empty or contains duplicate runs")
    for job in jobs:
        normalize_labeling_names(job["configuration"])
        validate_job(job)
    return plan
