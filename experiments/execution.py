"""Execute independent jobs on Windows or Linux without shared-file appends."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
import json
import math
import socket
import subprocess
import sys
import time
from pathlib import Path

from common.paths import ROOT, OUTPUT
from main_parameter_settings import model_assumptions
from experiments.provenance import code_state, validate_run_id
from experiments.results import format_result, normalize_result, validate_result, write_json, write_pair
from experiments.schema import SCHEMA_VERSION, validate_job, digest


def package_versions():
    """Record absent plotting packages without blocking a scheduling run."""
    versions = {}
    for name in ("numpy", "scipy", "pandas", "matplotlib", "seaborn", "reportlab", "pypdf"):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    return versions


def execute_one(job, folder, batch_id, time_limit, provenance=None):
    started = time.monotonic()
    run_dir = folder / "runs" / job["run_id"]
    run_dir.mkdir(parents=True, exist_ok=False)
    write_json(run_dir / "job.json", job)
    row = dict(schema_version=SCHEMA_VERSION, batch_id=batch_id, run_id=job["run_id"],
               **job["configuration"], families=job["families"], input_sha256=job["input_sha256"],
               started_at=datetime.now(timezone.utc).isoformat(), status="error", error=None,
               feasible=None, schedule_valid=None, timed_out=False, activity_timeline=[], decision_log=[])
    row["provenance"] = provenance or {}
    row["machine_id"] = socket.gethostname()
    row["time_limit_seconds"] = time_limit
    command = [sys.executable, "-m", "experiments.worker", str(run_dir / "job.json")]
    if time_limit is not None:
        command += ["--time-limit", str(time_limit)]
    result = {}
    try:
        proc = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                              timeout=time_limit + 10 if time_limit is not None else None)
        if proc.returncode:
            raise RuntimeError(f"Solver exited {proc.returncode}: {proc.stderr}\n{proc.stdout}")
        result = normalize_result(json.loads(proc.stdout))
        row["status"] = "timeout" if result.get("timed_out") else ("ok" if result.get("feasible") else "infeasible")
        if result.get("termination_status") == "unsupported_methodology":
            row.update(status="error", error=result["error"])
        row["schedule_valid"] = validate_result(result, job["configuration"])
    except subprocess.TimeoutExpired:
        row.update(status="timeout", timed_out=True, error=f"Process exceeded {time_limit} seconds plus shutdown grace")
    except Exception as exc:
        row.update(status="error", error=str(exc))
    for key, value in result.items():
        if key not in row:
            row[key] = value
    row.update(feasible=result.get("feasible"), timed_out=row["status"] == "timeout",
               activity_timeline=result.get("activity_timeline", []), decision_log=result.get("decision_log", []),
               elapsed_seconds=time.monotonic() - started)
    row = format_result(row)
    write_pair(run_dir / "result", [row])
    return row


def run_jobs(jobs, *, batch_name=None, workers=1, time_limit=None, output_root=None):
    if not jobs or workers < 1 or (time_limit is not None and (not math.isfinite(time_limit) or time_limit <= 0)):
        raise ValueError("Need jobs, workers >= 1, and a positive optional time limit")
    for job in jobs:
        validate_job(job)
    if len({j["run_id"] for j in jobs}) != len(jobs):
        raise ValueError("Duplicate runs in the selected jobs")
    batch_id = validate_run_id(batch_name or "paper_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    folder = Path(output_root or OUTPUT / "executions").resolve() / batch_id
    folder.mkdir(parents=True, exist_ok=False)
    manifest = dict(schema_version=SCHEMA_VERSION, batch_id=batch_id, created_at=datetime.now(timezone.utc).isoformat(),
                    host=socket.gethostname(), python=sys.version, code=code_state(), workers=workers,
                    package_versions=package_versions(), model_assumptions=model_assumptions(),
                    time_limit_seconds=time_limit, status="running", jobs=jobs)
    write_json(folder / "manifest.json", manifest)
    provenance = dict(code_sha256=digest(manifest["code"]["source_sha256"]), revision=manifest["code"]["revision"],
                      working_tree_dirty=manifest["code"]["working_tree_dirty"], python=sys.version, host=manifest["host"],
                      package_versions=manifest["package_versions"], model_assumptions=manifest["model_assumptions"])
    print(f"Running {len(jobs)} jobs with {workers} worker(s): {folder}", flush=True)
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(execute_one, j, folder, batch_id, time_limit, provenance): j for j in jobs}
        for future in as_completed(futures):
            row = future.result()
            rows.append(row)
            print(f"[{len(rows)}/{len(jobs)}] {row['status']}: {row['run_id']}", flush=True)
    rows.sort(key=lambda r: r["run_id"])
    write_pair(folder / "results", rows)
    manifest.update(status="completed" if all(r["status"] in {"ok", "infeasible"} for r in rows) else "completed_with_failures",
                    completed_runs=len(rows), status_counts={s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}})
    write_json(folder / "manifest.json", manifest)
    return folder, rows
