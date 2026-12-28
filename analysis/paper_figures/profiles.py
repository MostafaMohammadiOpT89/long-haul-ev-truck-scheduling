"""Render the paired base-case energy profiles directly from the event log."""
import json
from math import isclose
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

from analysis.paper_figures.paths import FIGURES, DETAILS
out = FIGURES / "charging_policy"
instance = "long_cl3_cu12_Balanced"
profiles = {}
arrivals = {}
with (DETAILS).open(encoding="utf-8") as source:
    for line in source:
        row = json.loads(line)
        mode = row["policy_label"]
        if row["paper_cohort"] != "base_case" or mode not in ("full", "partial") or row["configuration"]["instance_id"] != instance:
            continue
        assert mode not in profiles
        result = row["result"]
        cap = result["battery_capacity_kWh"]
        rate = row["configuration"]["job_consumption"]
        km, soc = 0, cap
        charge, drive = [], []
        last_rest_period = None
        for e in row["activity_timeline"]:
            if e["type"] in ("break","rest"):
                last_rest_period = e
            if e["type"] == "drive":
                length = e["distance_km"]
                end = soc - length * rate
                drive.append((e["start_time"],soc,e["end_time"],end))
                soc, km = end, km+length
            elif e["type"] == "charge":
                assert isclose(soc,e["arrival_soc_min_kWh"],abs_tol=1e-5)
                end = e["departure_soc_min_kWh"]
                assert isclose(end-soc,e["energy_charged_min_kWh"],abs_tol=1e-5)
                assert end > soc and (mode != "full" or isclose(end,cap))
                context = e["sync_window_type"]
                start = e["start_time"]
                if context:
                    assert last_rest_period["type"] == context
                    assert isclose(last_rest_period["end_time"], start, abs_tol=1e-5)
                    start = last_rest_period["start_time"]
                finish = start + (end-soc)/e["power_kW"]
                assert finish <= e["end_time"] + 1e-5
                charge.append((start,soc,finish,end,context))
                soc=end
        assert len(charge)==row["metrics"]["number_of_cs_stops"]
        profiles[mode]=(km,cap,drive,charge)
        arrivals[mode]=result["total_route_time_hours"]
assert len(profiles)==2 and isclose(profiles["full"][0],profiles["partial"][0])
distance=profiles["full"][0]
profile_width = 0.85
ink,grid,driving,charging = map(HexColor,["#24333A","#DCE3E7","#637078","#007A78"])
c=Canvas(str(out/"battery_profiles.pdf"),pagesize=(455,205))

c.setTitle("Battery-energy profiles under full and partial charging")
def label(x,y,s,size=8,align="left"):
    c.setFillColor(ink); c.setFont("Helvetica",size)
    {"left":c.drawString,"center":c.drawCentredString,"right":c.drawRightString}[align](x,y,s)
def line(x1,y1,x2,y2,color,width):
    c.setStrokeColor(color); c.setLineWidth(width); c.line(x1,y1,x2,y2)
def charge_line(x1,low,x2,high):
    c.saveState()
    c.setDash(2.3,1.5)
    line(x1,low,x2,high,charging,profile_width)
    c.restoreState()
def top_up_dot(x,y):
    c.setFillColor(charging)
    c.circle(x,y,1.15,stroke=0,fill=1)
left,right=46,447
def x(hour): return left+(right-left)*hour/(max(arrivals.values())+1)
for idx, mode in enumerate(("full","partial")):
    _,cap,drive,charge=profiles[mode]
    bottom=117-81*idx
    def y(soc): return bottom+soc/cap*52
    label(left,bottom+62,f"{mode.capitalize()} charging ({len(charge)} sessions)",10)
    for tick in (0,250,500):
        label(left-5,y(tick)-2.5,str(tick),8,"right")
        line(left,y(tick),right,y(tick),grid,.55)
        line(left-3,y(tick),left,y(tick),ink,.55)
    line(left,y(0),left,y(cap),ink,.65)
    line(left,bottom,right,bottom,ink,.5)
    segments = sorted([(*d,"drive",None) for d in drive]
                      + [(a,b,h,e,"charge",ctx) for a,b,h,e,ctx in charge])
    previous,energy=0,cap
    for start,first,finish,last,kind,context in segments:
        assert start >= previous-1e-5 and isclose(first,energy,abs_tol=1e-5)
        if start > previous:
            line(x(previous),y(energy),x(start),y(energy),driving,profile_width)
        if kind == "drive":
            line(x(start),y(first),x(finish),y(last),driving,profile_width)
        else:
            charge_line(x(start),y(first),x(finish),y(last))
            if not context:top_up_dot(x(finish),y(last)+2.8)
        previous,energy=finish,last
    line(x(previous),y(energy),x(arrivals[mode]),y(energy),driving,profile_width)
    if idx==1:
        for hour in range(0,int(max(arrivals.values()))+1,20):
            line(x(hour),bottom,x(hour),bottom-3,ink,.5)
            label(x(hour),bottom-12,str(hour),8,"center")
label((left+right)/2,6,"Elapsed time since departure (h)",9,"center")
c.saveState();c.translate(11,102);c.rotate(90);label(0,0,"Battery energy (kWh)",9,"center");c.restoreState()
standalone = any(not event[-1] for profile in profiles.values() for event in profile[3])
anchor = 160 if standalone else 280
line(anchor,196,anchor+11,196,driving,profile_width)
label(anchor+15,193.5,"Not charging")
charge_line(anchor+88,191,anchor+90,201)
label(anchor+95,193.5,"Charging")
if standalone:
    top_up_dot(309,196)
    label(316,193.5,"Charge outside a break or rest")
c.save()
