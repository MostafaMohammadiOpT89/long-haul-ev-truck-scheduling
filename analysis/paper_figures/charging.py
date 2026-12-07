"""Render the two vector panels from the pooled base-case results."""
import csv
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor

from analysis.paper_figures.paths import ROOT, FIGURES, TABLES, DETAILS, TABLES, DETAILS

COLORS = ("#E5A34C", "#A195B8", "#007A78")
ROUTES = (("short", "Short"), ("med", "Medium"), ("long", "Long"))

def render_panel(rows, field, name):
    folder = FIGURES / "conditions"
    folder.mkdir(parents=True, exist_ok=True)
    chart = canvas.Canvas(str(folder / f"{name}.pdf"), pagesize=(259, 105))
    chart.setTitle("Share of charged energy" if field == "energy_share_pct" else "Share of charging stops")
    left, width = 43, 192
    ink = HexColor("#24333A")
    for index, (route, label) in enumerate(ROUTES):
        y = 83 - index * 26
        chart.setFillColor(ink)
        chart.setFont("Helvetica", 9)
        chart.drawRightString(left - 5, y + 3, label)
        offset = 0
        for context, color in zip(("break", "rest", "outside"), COLORS):
            share = float(rows[route, context][field])
            bar = width * share / 100
            chart.setFillColor(HexColor(color))
            chart.rect(left + offset, y, bar, 13, stroke=0, fill=1)
            chart.setFont("Helvetica", 8.7)
            if context == "outside":
                chart.setFillColor(ink)
                chart.drawString(left + width + 3, y + 3.2, f"{share:.1f}")
            else:
                chart.setFillColor(ink)
                chart.drawCentredString(left + offset + bar / 2, y + 3.2, f"{share:.1f}")
            offset += bar
        assert abs(offset - width) < 1e-6
    chart.setLineWidth(.45)
    chart.setStrokeColor(ink)
    chart.line(left, 22, left + width, 22)
    chart.setFillColor(ink)
    chart.setFont("Helvetica", 8)
    for tick in (0, 25, 50, 75, 100):
        x = left + width * tick / 100
        chart.line(x, 22, x, 19)
        chart.drawCentredString(x, 9, f"{tick}%")
    chart.save()

if __name__ == "__main__":
    with (TABLES / "conditions/tables/charge_split.csv").open(newline="", encoding="utf-8-sig") as source:
        rows = {(r["route_class"], r["context"]): r for r in csv.DictReader(source)}
    render_panel(rows, "energy_share_pct", "charging-energy")
    render_panel(rows, "stop_share_pct", "charging-stops")
