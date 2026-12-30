"""Output directories shared by the paper plots."""
import os
from pathlib import Path

from analysis.common.paper_results import OUTPUT as TABLES
from common.paths import OUTPUT

FIGURES = Path(os.environ.get("EV_TRUCK_FIGURES", OUTPUT / "paper/figures")).resolve()
