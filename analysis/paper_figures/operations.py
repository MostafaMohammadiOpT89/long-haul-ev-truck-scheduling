"""Draw the three paired schedules from recorded base-case activity timelines."""
import csv
import math
import json
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

from analysis.paper_figures.paths import FIGURES, TABLES, DETAILS
OUT = FIGURES / "conditions"
# The route that needs a separate charge can change with station spacing.
with (TABLES / "conditions/operations_audit.json").open(encoding="utf-8") as f:
    examples = {kind: name for name, kind, _ in json.load(f)["examples"]}
with (TABLES / "conditions/tables/penalty_parts.csv").open() as f:
    penalties = {r["instance_id"]: r for r in csv.DictReader(f)}
extra = int(penalties[examples["early_charge"]]["extra_breaks"])
extra_label = {0: "", 1: "One additional break and ", 2: "Two additional breaks and "}.get(extra, f"{extra} additional breaks and ")
EXAMPLES = {
    examples["rest_overlap"]: "(i) Charging fits within the diesel schedule",
    examples["extra_breaks"]: "(ii) Charging fits within breaks and rests, with an extra break",
    examples["early_charge"]: "(iii) " + extra_label + ("a separate charging stop" if extra else "A separate charging stop"),
}
with (TABLES / "conditions/tables/charging_events.csv").open() as f:
    charges = list(csv.DictReader(f))
records = {}
with (DETAILS).open(encoding="utf-8-sig") as f:
    for line in f:
        r = json.loads(line)
        key = (r["configuration"]["instance_id"], r["policy_label"])
        if r["paper_cohort"] == "base_case" and key[0] in EXAMPLES and key[1] in ("partial","diesel_lb"):
            assert key not in records
            records[key] = r

c = Canvas(str(OUT / "operations-track.pdf"), pagesize=(540,229))
c.setTitle("Illustrative base-case diesel and electric schedules")
colors = {"drive":"#E0E4E7","service":"#263D50","break":"#E5A34C","rest":"#A195B8","charge":"#007A78"}
standalone = "#C34724"
ink = "#24333A"
def label(x,y,s,size=8,bold=False,align="left"):
    c.setFillColor(HexColor(ink))
    c.setFont("Helvetica-Bold" if bold else "Helvetica",size)
    {"left":c.drawString,"right":c.drawRightString,"center":c.drawCentredString}[align](x,y,s)
def bar(x,y,w,h,col):
    c.setFillColor(HexColor(col))
    c.rect(x,y,w,h,stroke=0,fill=1)
def marker(x,y):
    c.setFillColor(HexColor(colors["service"]))
    p=c.beginPath(); p.moveTo(x-1.7,y+4);p.lineTo(x+1.7,y+4);p.lineTo(x,y);p.close()
    c.drawPath(p,fill=1,stroke=0)

x0 = 46
end = max(r["metrics"]["total_route_time_hours"] for r in records.values())
step = 10 if end < 75 else 20
last = step * math.ceil(end / step)
scale = 411 / last
for i,(name,title) in enumerate(EXAMPLES.items()):
    y0=203-63*i
    label(7,y0+15,title,9)
    label(10+c.stringWidth(title,"Helvetica",9),y0+15,f"({name})",8)
    for j,(policy,vehicle) in enumerate([("diesel_lb","Diesel"),("partial","Electric")]):
        r=records[name,policy]; y=y0-5-16*j
        label(x0-5,y+1,vehicle,8,align="right")
        events=r["activity_timeline"]
        count=sum(e["type"]=="break" for e in events)
        assert count==r["metrics"]["number_of_breaks"]
        for e in events:
            kind=e["type"]
            if e["duration_minutes"] <= 0: continue
            if kind=="charge" and policy=="diesel_lb": continue
            if kind.startswith("service@"):kind="service"
            x=x0+e["start_time"]*scale
            bar(x,y,e["duration_minutes"]/60*scale,8,standalone if kind=="charge" else colors[kind])
            if kind=="service":marker(x,y+8)
        if policy=="partial":
            bar(x0, y-8, r["metrics"]["total_route_time_hours"]*scale, 5, "#EEF1F1")
            for e in charges:
                if e["instance_id"]==name:
                    x = x0 + float(e["display_start_hours"]) * scale
                    width = float(e["physical_minutes"]) / 60 * scale
                    outside = e["context"] == "outside"
                    bar(x, y-8, width, 5, standalone if outside else colors["charge"])
                    if outside:
                        bottom = y - 8
                        c.setStrokeColor(HexColor(ink)); c.setLineWidth(.45)
                        c.line(x+width/2, bottom-1, x+width/2-5, bottom-6)
                        label(x+width/2-7, bottom-8, f"{float(e['outside_minutes']):.1f} min charge only", 7.5, align="right")
        duration=r["metrics"]["total_route_time_hours"]
        label(x0+duration*scale+5,y+1,f"{duration:.2f} h",8)
        label(529,y+1,f"{count} break" if count==1 else f"{count} breaks",8,align="right")
y=34
tip=x0+last*scale
c.setStrokeColor(HexColor(ink));c.setLineWidth(.5);c.line(x0,y,tip,y)
c.line(tip-3,y+1.7,tip,y)
c.line(tip-3,y-1.7,tip,y)
for h in range(0,last+1,step):
    x=x0+h*scale;c.line(x,y,x,y-3);label(x,y-12,str(h),7.7,align="center")
label(tip+6,y-2.4,"Elapsed time (h)",7.8)
legend = [(12,"drive","Driving"),(78,"service","Customer service"),(179,"break","Break"),(246,"rest","Daily rest")]
legend += [(321,"charge","Overlapping charge"),(437,"standalone","Charge only")]
for x,kind,txt in legend:
    bar(x,8,14,5 if kind=="charge" else 7,standalone if kind=="standalone" else colors[kind])
    if kind=="service":marker(x,15)
    label(x+18,8,txt)
c.save()
