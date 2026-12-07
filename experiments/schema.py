"""Job structure, validation and portable identity; paper values live in main_parameter_settings.py."""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from pathlib import Path

from common.paths import ROOT, BENCHMARK
from common.hashing import input_sha256
from main_parameter_settings import BASE_SCENARIO, DIESEL_BATTERY_KWH

METHODS = ("partial", "full", "heuristic_full", "heuristic_overlap", "diesel")
SCHEMA_VERSION = 2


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


def make_job(instance, scenario=None, method="partial", families=()):
    if scenario is None:
        scenario = Scenario()
    if instance not in paper_instances():
        raise ValueError(f"Instance is not in the 43-route paper set: {instance}")
    if method not in METHODS:
        raise ValueError(f"Unknown method: {method}")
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
    config.update(instance_id=instance, method=method)
    run_id = instance + "__" + method + "__" + digest({"configuration": config, "inputs": hashes})[:16]
    return dict(run_id=run_id, configuration=config, input_sha256=hashes, families=sorted(set(families)))


def validate_job(job):
    config = dict(job["configuration"])
    instance, method = config.pop("instance_id"), config.pop("method")
    if config.get("t_sync_hours") is None:
        config["t_sync_hours"] = BASE_SCENARIO["t_sync_hours"]
    rebuilt = make_job(instance, Scenario(**config), method, job["families"])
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
        validate_job(job)
    return plan
