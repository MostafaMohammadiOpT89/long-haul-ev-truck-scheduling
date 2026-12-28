"""Locations for the publication figures and their checked-in data."""
import os
from pathlib import Path
from common.paths import ROOT
FIGURES = Path(os.environ.get("EV_TRUCK_FIGURES", ROOT / "output/paper-figures")).resolve()
TABLES = Path(os.environ.get("EV_TRUCK_ANALYSIS_OUTPUT", ROOT / "analysis")).resolve()
DETAILS = Path(os.environ.get("EV_TRUCK_RESULTS", ROOT / "output/runs/fixed_from_origin")).resolve() / "details.jsonl"
