"""Record source versions and input provenance for new runs."""
import hashlib
from pathlib import Path
import subprocess

from common.paths import ROOT


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def code_state():
    def git(*args):
        try:
            result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
        except FileNotFoundError:
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    sources = {}
    for folder in ("common", "policies", "experiments", "analysis"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            sources[path.relative_to(ROOT).as_posix()] = file_hash(path)
    for path in sorted(ROOT.glob("*.py")):
        sources[path.name] = file_hash(path)
    top = git("rev-parse", "--show-toplevel")
    tracked = top and Path(top).resolve() == ROOT
    return {"revision": git("rev-parse", "HEAD") if tracked else None,
            "working_tree_dirty": bool(git("status", "--porcelain")) if tracked else None,
            "source_sha256": sources}


def validate_run_id(run_id):
    import re
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", run_id):
        raise ValueError("Run ID must begin with a letter or digit and contain only letters, digits, _, - or .")
    return run_id
