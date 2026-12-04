"""Verify the publication PDFs without needing the optional raw summary export."""
import unittest
from pypdf import PdfReader
from common.paths import ROOT

class PaperFigureTests(unittest.TestCase):
    def test_current_panels(self):
        folder = ROOT / "output/paper-figures"
        expected = {
            "conditions": "network route-schedule-figure benchmark_routes time_penalty extra_time charging-energy charging-stops operations-track overnight_charging battery power spacing consumption sensitivities",
            "charging_policy": "paired_route_time battery_profiles",
            "simple_rules": "overlap_premium sync_horizon",
        }
        for section, names in expected.items():
            files = list((folder / section).glob("*.pdf"))
            self.assertEqual({p.stem for p in files}, set(names.split()))
            for path in files:
                self.assertEqual(len(PdfReader(path).pages), 1, path)
