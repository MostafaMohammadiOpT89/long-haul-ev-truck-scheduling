"""Verify the publication PDFs without needing the optional raw summary export."""
import unittest
from pypdf import PdfReader
from common.paths import ROOT


def test_combined_pdf_contains_all_four_panels(tmp_path, monkeypatch):
    import runpy
    from reportlab.pdfgen.canvas import Canvas
    import analysis.paper_figures.paths as paths

    monkeypatch.setattr(paths, 'FIGURES', tmp_path)
    folder = tmp_path / 'conditions'
    folder.mkdir()
    for name in ('battery', 'power', 'spacing', 'consumption'):
        canvas = Canvas(str(folder / (name + '.pdf')), pagesize=(200, 100))
        canvas.drawString(20, 20, 'Panel ' + name)
        canvas.save()
    runpy.run_module('analysis.paper_figures.combined', run_name='__main__')
    pages = PdfReader(folder / 'sensitivities.pdf').pages
    assert len(pages) == 1
    text = pages[0].extract_text()
    for name in ('battery', 'power', 'spacing', 'consumption'):
        assert 'Panel ' + name in text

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
