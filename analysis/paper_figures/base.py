"""Base-case route penalties by route class."""
import csv
import math
from math import hypot
import numpy as np
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor, white
from analysis.paper_figures.paths import FIGURES, TABLES


out=FIGURES/"conditions"
source=TABLES/"conditions"
with (source/"tables/base_pairs.csv").open(newline="") as f: rows=list(csv.DictReader(f))
with (source/"tables/base_case.csv").open(newline="") as f: summary={r["route_class"]:r for r in csv.DictReader(f)}
names=["time_penalty","extra_time"]
width,height=238,132
for name,field,step,unit in zip(names,["gap_pct","gap_minutes"],[1,50],["%"," min"]):
    last = max(step, math.ceil(max(float(r[field]) for r in rows) / step) * step)
    c=Canvas(str(out/(name+".pdf")),pagesize=(width,height))
    c.translate(0,-10)
    ink=HexColor("#24333A")
    def label(x,y,s,size=8,align="left"):
        c.setFillColor(ink);c.setFont("Helvetica",size)
        {"left":c.drawString,"center":c.drawCentredString,"right":c.drawRightString}[align](x,y,s)
    def pos(v): return 33+v/last*166
    for t in range(0,last+1,step):
        x=pos(t); c.setStrokeColor(HexColor("#DEE4E7"));c.setLineWidth(.5);c.line(x,24,x,135)
        c.setStrokeColor(ink);c.line(x,24,x,21);label(x,12,str(t),8,"center")
    c.line(pos(0),24,pos(last),24)
    last_tick_edge = pos(last) + c.stringWidth(str(last), "Helvetica", 8) / 2
    label(last_tick_edge+4,12,"("+unit.strip()+")",8)
    label(218,133,"Mean",8,"center")
    for i,(key,text,col) in enumerate(zip(["short","med","long"],["Short","Medium","Long"],["#007A78","#E5A34C","#A195B8"])):
        y=115-i*35; color=HexColor(col)
        a=np.sort([max(0,float(r[field])) for r in rows if r["route_class"]==key])
        mean=a.mean();assert np.isclose(mean,float(summary[key]["mean_"+field]))
        label(30,y-2.7,text,8,"right")
        placed=[(pos(mean),0,3.1)]
        for v in a:
            x=pos(v)
            for off in [0]+[sign*k*.25 for k in range(1,68) for sign in (1,-1)]:
                if all(hypot(x-px,off-py)>1.45+radius for px,py,radius in placed):break
            else:raise ValueError("Crowded markers")
            c.setFillColor(color);c.setStrokeColor(white);c.setLineWidth(.35);c.circle(x,y+off,1.45,fill=1)
            placed.append((x,off,1.45))
        x=pos(mean);p=c.beginPath();p.moveTo(x,y+3);p.lineTo(x+3,y);p.lineTo(x,y-3);p.lineTo(x-3,y);p.close()
        c.setFillColor(white);c.setStrokeColor(ink);c.setLineWidth(.75);c.drawPath(p,fill=1)
        label(218,y-2.7,(f"{mean:.2f}%" if unit=="%" else f"{mean:.1f} min"),8,"center")
    c.save()
