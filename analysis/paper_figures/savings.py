"""Render paired route-time savings from the 43 benchmark instances."""
import csv
import math

import numpy as np
from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen.canvas import Canvas

from analysis.paper_figures.paths import ROOT, FIGURES, TABLES, DETAILS, TABLES, DETAILS
folder = FIGURES / "charging_policy"
tables = TABLES / "charging_policy/tables"
with (tables / "paired_routes.csv").open(newline="") as source:
    rows = list(csv.DictReader(source))
with (tables / "summary.csv").open(newline="") as source:
    summary = {r["route_class"]: r for r in csv.DictReader(source)}

c = Canvas(str(folder / "paired_route_time.pdf"), pagesize=(460,158))
c.setTitle("Route-time savings from partial charging")
ink = HexColor("#24333A")
left, right, bottom = 47, 348, 34
tick_step = .5
limit = tick_step * math.ceil(max(float(r["percent"]) for r in rows) / tick_step)
def pos(value):
    return left + value / limit * (right-left)

def label(x, y, text, size=9, alignment="center"):
    c.setFont("Helvetica",size)
    c.setFillColor(ink)
    {"center":c.drawCentredString,"left":c.drawString,"right":c.drawRightString}[alignment](x,y,text)

for tick in np.arange(0,limit+.01,tick_step):
    x = pos(tick)
    c.setStrokeColor(HexColor("#DEE4E7"))
    c.setLineWidth(.6)
    c.line(x,bottom,x,149)
    c.setStrokeColor(ink)
    c.line(x,bottom,x,bottom-3)
    label(x,bottom-12,f"{tick:g}",8)
c.line(left,bottom,right,bottom)
label((left+right)/2,6,"Route time saved (% of full-charging duration)")
label(403,144,"Mean saving")
classes=[("short","Short","#007A78"),("med","Medium","#E5A34C"),("long","Long","#A195B8")]
for i,(key,name,hex_color) in enumerate(classes):
    y = 125 - 37*i
    group = [r for r in rows if r["route_class"] == key]
    values = np.sort([float(r["percent"]) for r in group])
    minutes = np.mean([float(r["minutes"]) for r in group])
    mean = values.mean()
    assert len(group)==int(summary[key]["n"])
    assert np.isclose(mean,float(summary[key]["mean_saving_pct"]))
    assert np.isclose(minutes,float(summary[key]["mean_saving_minutes"]))
    color=HexColor(hex_color)
    label(left-7,y-3,name,9,"right")

    # Displace only vertically; reserve the diamond's position at the mean.
    placed=[(pos(mean),0,3.6)]
    for value in values:
        x=pos(value)
        for offset in (0,4.8,-4.8,9.6,-9.6,14.4,-14.4):
            if all(math.hypot(x-px,offset-py)>2.15+radius for px,py,radius in placed):
                break
        else:
            raise ValueError("Insufficient space for instance markers")
        c.setFillColor(color);c.setStrokeColor(white);c.setLineWidth(.45)
        c.circle(x,y+offset,2.15,stroke=1,fill=1)
        placed.append((x,offset,2.15))
    x=pos(mean)
    p=c.beginPath();p.moveTo(x,y+3.6);p.lineTo(x+3.6,y);p.lineTo(x,y-3.6);p.lineTo(x-3.6,y);p.close()
    c.setFillColor(white);c.setStrokeColor(ink);c.setLineWidth(.9);c.drawPath(p,stroke=1,fill=1)
    label(403,y-3,f"{mean:.2f}% ({minutes:.1f} min)")
c.save()
