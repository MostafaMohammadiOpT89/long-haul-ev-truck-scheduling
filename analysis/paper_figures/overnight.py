"""Draw the paired class averages from the experimental summary."""
import csv
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

from analysis.paper_figures.paths import ROOT, FIGURES, TABLES, DETAILS, TABLES, DETAILS
folder = FIGURES / "conditions"
source = TABLES / "conditions/tables/overnight_summary.csv"
with source.open(newline="") as stream:
    rows = {r["route_class"]: r for r in csv.DictReader(stream)}
c = Canvas(str(folder / "overnight_charging.pdf"), pagesize=(425, 162))
c.setTitle("Average additional route time relative to diesel")
ink = "#24333A"
def text(x, y, value, size=9, align="left"):
    c.setFillColor(HexColor(ink))
    c.setFont("Helvetica", size)
    {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, y, value)
def box(x, y, w, h, color):
    c.setFillColor(HexColor(color))
    c.rect(x, y, w, h, stroke=0, fill=1)
modes = [("enabled", "#007A78", "With overnight charging"), ("disabled", "#E5A34C", "Without overnight charging")]
for x, (_, color, name) in zip((64, 217), modes):
    box(x, 147, 10, 6, color)
    text(x+14, 146, name)
left, scale = 51, 42
for tick in range(0, 8):
    x=left+tick*scale
    c.setStrokeColor(HexColor("#DFE4E5")); c.setLineWidth(.45)
    c.line(x,31,x,135)
    text(x,20,str(tick),8,align="center")
for (key,name), y in zip([("short","Short"),("med","Medium"),("long","Long")],(121,84,47)):
    text(left-7,y-3,name,align="right")
    for (mode,color,_), offset in zip(modes,(2,-11)):
        pct=float(rows[key][f"mean_penalty_pct_{mode}"])
        minutes=float(rows[key][f"mean_penalty_minutes_{mode}"])
        box(left,y+offset,pct*scale,9,color)
        text(left+pct*scale+4,y+offset+1,f"{pct:.2f}% ({minutes:.0f} min)",8)
text(204,5,"Route time penalty relative to diesel (%)",9,align="center")
c.save()
