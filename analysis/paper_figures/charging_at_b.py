"""One-page charging counterexample. Run python -m analysis.paper_figures.charging_at_b."""
from math import isclose
from pathlib import Path
from types import SimpleNamespace

from matplotlib import get_data_path
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from analysis.methodology.base_case_counterexample import parameters, route, three_point_hours
from analysis.methodology.charging_cases import DiscardExperiment
from analysis.methodology.check_bound_selection import compare
from analysis.methodology.check_deferred_selection import check_plan
from analysis.paper_figures.charging_cases import duration
from analysis.paper_figures.charging_selection import COLORS, GRID, INK, RED, SUB, TEAL
from common.paths import ROOT
from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.schedule import reconstruct

OUTPUT = ROOT / "output/pdf/charging-at-b.pdf"
WHITE, LIGHT, PALE = "#FFFFFF", "#F0F5F6", "#E2F3EF"
LEFT, RIGHT, HEIGHT = 33, 867, 1260


def schedules():
    """Repeat the ordinary search, changing just one arrival choice on one label."""
    trip = route()
    args = parameters(trip)
    _, capacity, power, consumption = args
    assert (capacity, power, consumption, SPEED_KMH) == (500, 350, 1.49, 60)

    def energy(minutes):
        return power * minutes / 60

    # The truck leaves G full. Only A can replenish energy before B.
    offset = capacity - 467 * consumption
    interval = offset + energy(45), capacity - 267 * consumption
    lo = 205 * consumption - energy(40)
    hi = offset + energy(48)
    example = offset + energy(47)  # Same representative as in the appendix.
    mid = sum(interval) / 2
    assert interval[0] < lo < example < hi < mid < interval[1]

    def trial(x=None):
        case = SimpleNamespace(args=args, overnight=True, piece=interval, target=x)
        solver = DiscardExperiment(case, restore=x is not None)
        best, complete, _ = solver.solve(30)
        assert best and complete and solver.seen
        events, _ = reconstruct(best, solver)
        check_plan("charging-at-b", args, True, events, best.lower)
        return events

    ordinary, optimal = trial(), trial(example)
    # Check both boundaries, the marked interior choice and the midpoint.
    slow, fast = (events[-1]["end_time"] for events in (ordinary, optimal))
    verified = compare("charging-at-b", args, True, fast, 30)
    assert verified["status"] == "match" and verified["site"] == "B"
    assert isclose(verified["ordinary_h"], slow) and isclose(three_point_hours(args), slow)
    assert isclose(trial(mid)[-1]["end_time"], slow)
    assert all(isclose(trial(x)[-1]["end_time"], fast) for x in (lo, round(example, 2), hi))
    for events, arrival, rests in [(ordinary, 0., [330, 797]), (optimal, example, [538])]:
        stops = []
        km = 0
        for event in events:
            if event["type"] == "drive":
                km += event["distance_km"]
            elif event["type"] == "rest":
                stops.append(round(km, 5))
        assert stops == rests
        b = next(e for e in events if e.get("cs_node") == "B")
        assert isclose(b["arrival_soc_min_kWh"], arrival, abs_tol=1e-7)
    return trip, ordinary, optimal, (interval[0], lo, example, hi, mid, interval[1])


class Page:
    """Use the typography, units and page size of the other charging cases."""

    def __init__(self, path):
        for suffix in ("", "-Bold"):
            name = "DejaVuSans" + suffix
            pdfmetrics.registerFont(TTFont(name, str(Path(get_data_path()) / "fonts/ttf" / (name + ".ttf"))))
        self.c = Canvas(str(path), pagesize=(720, 1008), invariant=1)
        self.c.setTitle("How the optimal charging levels are lost at B")
        self.c.setAuthor("Charging selection")
        self.c.scale(.8, .8)

    def text(self, x, y, s, size=13, color=INK, bold=False, align="left"):
        c = self.c
        font = "DejaVuSans-Bold" if bold else "DejaVuSans"
        width = pdfmetrics.stringWidth(s, font, size)
        start = x - {"left": 0, "center": width/2, "right": width}[align]
        if start < 12 or start + width > 888:
            raise ValueError(f"Outside page at {start:g}, {start+width:g}: {s}")
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        c.drawString(start, HEIGHT-y-size*.35, s)

    def line(self, x, y, x2, y2, color=GRID, width=1):
        self.c.setStrokeColor(HexColor(color))
        self.c.setLineWidth(width)
        self.c.line(x, HEIGHT-y, x2, HEIGHT-y2)

    def box(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x, HEIGHT-y-h, w, h, stroke=0, fill=1)

    def dot(self, x, y, r, color):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, HEIGHT-y, r, stroke=0, fill=1)

    def overlap(self, x, y, w, h):
        c = self.c
        c.saveState()
        path = c.beginPath()
        path.rect(x, HEIGHT-y-h, w, h)
        c.clipPath(path, stroke=0)
        for dx in range(-h, int(w)+1, 5):
            self.line(x+dx, y+h, x+dx+h, y, TEAL, 1.45)
        c.restoreState()
        c.setLineWidth(.9)
        c.setStrokeColor(HexColor(TEAL))
        c.rect(x, HEIGHT-y-h, w, h, fill=0, stroke=1)


def instance(p, trip):
    t = p.text
    t(LEFT, 32, "CHARGING SELECTION    /    COUNTEREXAMPLE", 12.2, TEAL, True)
    t(RIGHT, 32, "Base-case vehicle    ·    Constructed route", 12.2, SUB, True, "right")
    t(LEFT, 72, "How the optimal charging levels are lost at B", 26, INK, True)
    t(LEFT, 106, "500 kWh battery, initially full    ·    350 kW chargers    ·    1.49 kWh/km    ·    60 km/h    ·    Daily-rest charging enabled", 13.1, SUB)
    p.line(LEFT, 131, RIGHT, 131)
    t(LEFT, 157, "Prescribed route   ·   1,077 km", 18.5, INK, True)
    t(RIGHT, 157, "Driving above each leg   ·   Service below each customer   ·   Minutes", 12, SUB, align="right")
    xs = {n.name: 62 + i * 97 for i, n in enumerate(trip.nodes)}
    y = 220
    p.line(62, y, 838, y, SUB, 1.7)
    p.line(xs["A"], y, xs["B"], y, RED, 3)
    for i, node in enumerate(trip.nodes):
        x = xs[node.name]
        if i:
            t(x-48.5, y-27, f"{trip.driving[i-1]*60:g}", 13.4,
              RED if xs["A"] < x <= xs["B"] else INK, True, "center")
        if node.station:
            p.box(x-14, y-14, 28, 28, TEAL)
            desc = "Charger"
        else:
            p.dot(x, y, 14.5, INK if node.service else "#607985")
            desc = f"{node.service*60:g} min" if node.service else ("Origin" if i == 0 else "Destination")
        t(x, y, node.name, 14, WHITE, True, "center")
        t(x, y+30, desc, 12.1, SUB, align="center")
    p.box(LEFT, 276, RIGHT-LEFT, 68, LIGHT)
    t(49, 296, "A to B", 14.5, INK, True)
    t(124, 296, "267 min driving  +  110 min service  =  377 min", 14, INK, True)
    t(850, 296, "17 min over the 6 h limit", 14, RED, True, "right")
    t(49, 323, "Even from the latest rest at km 540, driving to X and serving it takes 252 + 110 = 362 min. A break must precede service.", 12.65, SUB)


def legend(p, y):
    entries = [(33, "drive", "Driving"), (147, "service", "Service"), (259, "break", "Break"),
               (359, "rest", "Daily rest"), (484, "charge", "Charging"), (613, "overlap", "Charging during a break or rest")]
    for x, kind, name in entries:
        if kind == "overlap":
            p.overlap(x, y-6, 21, 12)
        else:
            p.box(x, y-6, 21, 12, COLORS[kind])
        p.text(x+28, y, name, 11.8, SUB)


def timeline(p, events, y, optimal):
    """Both bars share a 50-hour clock. Hatching covers the physical charge duration."""
    title = "Optimal schedule   ·   One daily rest" if optimal else "Generated schedule   ·   Two daily rests"
    p.text(LEFT, y, title, 19.2, INK, True)
    p.text(RIGHT, y, duration(events[-1]["end_time"]), 18.6, TEAL if optimal else RED, True, "right")
    cy, origin, scale = y+68, 44, 809/50
    for hr in range(0, 51, 5):
        xx = origin + hr * scale
        p.line(xx, cy+17, xx, cy+22)
        p.text(xx, cy+35, f"{hr} h" if hr == 50 else str(hr), 11.4, SUB, align="center")
    p.line(origin, cy+17, origin+50*scale, cy+17)
    for i, e in enumerate(events):
        kind = e["type"].split("@")[0]
        x, w = origin + scale*e["start_time"], scale*e["duration_minutes"]/60
        if kind == "charge":
            if e["sync_window_type"]:
                assert events[i-1]["type"] == e["sync_window_type"]
                x = origin + scale*events[i-1]["start_time"]
                w = scale*e["energy_charged_min_kWh"]/350
                p.overlap(x, cy-17, w, 34)
            else:
                p.box(x, cy-17, w, 34, TEAL)
            station = e["cs_node"]
            label = station
            if station in ("A", "B"):
                minutes = 60*e["energy_charged_min_kWh"]/350
                label = f"{station}   {round(minutes, 2):g} min"
            p.line(x+w/2, cy-17, x+w/2, cy-26, TEAL, 1.2)
            p.text(x+w/2, cy-36, label, 12, TEAL, True, "center")
        elif w > .01:
            p.box(x, cy-17, w, 34, COLORS[kind])
            if i and events[i-1]["type"] not in ("charge", kind) and w > 1:
                p.line(x, cy-17, x, cy+17, WHITE, .6)
            if kind == "rest":
                place = "km 538" if optimal else events[i+1]["cs_node"]
                p.text(x+w/2+(0 if optimal else 9), cy, f"Rest at {place}  ·  11 h", 12.1, INK, True, "center")
            if kind == "service":
                p.text(x+w/2, cy, e["type"][-1], 11.5, WHITE, True, "center")


def selection(p, levels, saved):
    left, lower, example, upper, mid, right = levels
    t = p.text
    p.line(LEFT, 748, RIGHT, 748)
    t(LEFT, 779, "Why the algorithm misses the shorter schedule", 19.3, INK, True)
    t(RIGHT, 779, duration(saved) + " saved", 18.2, TEAL, True, "right")
    t(LEFT, 813, "The label for the lower timeline reaches B with a full interval of arrival energies. The loss occurs when we", 13.6, SUB)
    t(LEFT, 835, "extend this label for charging at B. We keep the endpoints and discard the entire optimal range between them.", 13.6, SUB)
    p.box(LEFT, 858, RIGHT-LEFT, 165, LIGHT)
    t(50, 881, "Arrival energy at B  (kWh)", 14.7, INK, True)
    t(848, 881, "Energy needed from B to E   305.45 kWh", 13, SUB, True, "right")

    def pos(v):
        return 83 + 734*(v-left)/(right-left)
    y = 954
    p.line(pos(left), y, pos(right), y, "#94A6B0", 3)
    p.box(pos(lower), y-8, pos(upper)-pos(lower), 16, TEAL)
    for v in (left, right):
        x = pos(v)
        p.dot(x, y, 6.3, RED)
        p.dot(x, y, 3.8, WHITE)
        t(x, y-23, f"{v:.2f}", 13.3, RED, True, "center")
        t(x, y+25, "Retained", 12, SUB, align="center")
    for v in (lower, upper):
        x = pos(v)
        p.line(x, y-9, x, y+15, TEAL, 1.5)
        t(x, y+29, f"{v:.2f}", 13, TEAL, True, "center")
    x = pos(example)
    p.dot(x, y, 5, WHITE)
    p.line(x, y-8, x, y-21, TEAL, 1.4)
    t(x, y-34, f"{example:.2f} in the optimal schedule", 13.2, TEAL, True, "center")
    t((pos(lower)+pos(upper))/2, y+47, "Optimal range lost", 13, TEAL, True, "center")
    x = pos(mid)
    p.line(x, y+9, x, y-9, RED, 1.7)
    p.line(x, y-9, x+20, y-23, RED, 1.1)
    t(x+25, y-24, f"Midpoint   {mid:.2f}", 13, RED, True)
    t(x+49, y+25, f"Adding it still misses by {mid-upper:.2f} kWh", 12.6, SUB)
    t(LEFT, 1054, f"Below {lower:.2f} kWh", 14.1, RED, True)
    t(209, 1054, "Charging at B takes too long. After the break at X, service and driving to E use", 13.3)
    t(209, 1076, "320 of 360 min. Only 40 min remain for charging. At 66.67 kWh it takes 40.93 min.", 13.3)
    t(LEFT, 1112, f"Above {upper:.2f} kWh", 14.1, RED, True)
    t(209, 1112, "Charging longer at A moves the daily rest before km 537. The driver then needs", 13.3)
    t(209, 1134, "more than 540 min of driving on the second day to reach the destination.", 13.3)
    p.box(LEFT, 1159, RIGHT-LEFT, 44, PALE)
    t(50, 1181, f"Retaining {example:.2f} kWh at B is enough. The driver reaches E in time to charge during the final break.", 13.5, TEAL, True)
    t(LEFT, 1224, "To generate the first schedule we bypassed the station-section check. The standard algorithm rejects this route.", 12, SUB)
    t(LEFT, 1244, "An independent continuous search verifies the optimum. Energy levels are rounded to two decimals.", 12, SUB)


def main():
    trip, ordinary, optimal, levels = schedules()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    page = Page(OUTPUT)
    instance(page, trip)
    legend(page, 371)
    timeline(page, ordinary, 418, False)
    page.text(LEFT, 552, "The driver rests at G, charges just enough at A to reach B empty, then charges during a second daily rest at B.", 13.3, SUB)
    timeline(page, optimal, 594, True)
    page.text(LEFT, 728, "After charging for 47 min at A, the driver travels 8 km to the daily rest. The truck reaches B with 78.34 kWh.", 13.3, SUB)
    selection(page, levels, ordinary[-1]["end_time"]-optimal[-1]["end_time"])
    page.c.save()
    print(OUTPUT)


if __name__ == "__main__":
    main()
