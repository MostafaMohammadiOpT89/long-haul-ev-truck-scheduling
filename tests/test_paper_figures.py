"""Rebuild the paper from the public dataset in isolation."""
import os
import shutil
import subprocess
import sys

import pandas as pd
from pypdf import PdfReader

from common.paths import PAPER_RESULTS, ROOT


def test_paper_results_and_panels(tmp_path):
    shutil.copyfile(PAPER_RESULTS, tmp_path / "results.json")
    subprocess.run([sys.executable, "-m", "analysis.regenerate", "--results", str(tmp_path)],
                   cwd=ROOT, env=dict(os.environ, MPLBACKEND="Agg"), check=True)
    for path in PAPER_RESULTS.parent.glob("*/*.csv"):
        table = tmp_path / "analysis" / path.parent.name / "tables" / path.name
        pd.testing.assert_frame_equal(pd.read_csv(path), pd.read_csv(table),
                                      check_dtype=False, check_exact=False, atol=1e-8, rtol=1e-10)
    panels = {
        "conditions": "benchmark_routes time_penalty extra_time charging-energy charging-stops "
                      "operations-track overnight_charging battery power spacing consumption",
        "charging_policy": "paired_route_time battery_profiles",
        "simple_rules": "overlap_premium sync_horizon",
    }
    for section, names in panels.items():
        files = list((tmp_path / "figures" / section).glob("*.pdf"))
        assert {p.stem for p in files} == set(names.split())
        for path in files:
            assert len(PdfReader(path).pages) == 1
