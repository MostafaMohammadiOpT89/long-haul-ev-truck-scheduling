"""One-page route and schedule comparison for the three-point counterexample.

Run from the repository root with python -m analysis.paper_figures.charging_counterexample.
"""
from math import isclose
from unittest.mock import patch

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.transforms import Bbox

from analysis.methodology import archived_selection
from analysis.methodology.archived_selection import sample_charge_interval
from analysis.methodology.three_point_counterexample import (
    CAPACITY, CONSUMPTION, POWER, check_schedule, example_route,
)
from analysis.paper_figures.charging_selection import (
    COLORS, GRID, INK, OUT, RED, SUB, TEAL, canvas, clock, line, text,
)
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from policies.labeling.functional.network import station_section_conditions
from main_parameter_settings import SPEED_KMH
from policies.labeling.functional.schedule import reconstruct


def schedules(route):
    """Record the choices on the discarded branch, separately from the returned plan."""
    args = route, CAPACITY, POWER, CONSUMPTION
    levels = []

    def trace(resources, lo, hi, *params, **options):
        pieces = sample_charge_interval(resources, lo, hi, *params, **options)
        if isclose(lo, 370) and isclose(hi, 405):
            levels.extend(sorted({round(p.incoming(p.lower), 6) for p in pieces}))
        return pieces

    sampled = archived_selection.Solver(*args)
    with patch.object(archived_selection, "sample_charge_interval", trace):
        label, done, _ = sampled.solve()
    assert done and label and levels == [370, 387.5, 405]
    generated, _ = reconstruct(label, sampled)
    check_schedule(generated, label.resources[0].value(label.lower, sampled.rho), label.lower)

    search = exact.Solver(*args)
    label, vertex, done, bound, _ = search.solve()
    assert done and label is not None
    optimal, _, final = exact_schedule(label, vertex, search)
    check_schedule(optimal, final[exact.T], final[exact.SOC])
    assert abs(final[exact.T] - bound) <= exact.OPT_TOL
    assert isclose(bound, 36.55) and isclose(generated[-1]["end_time"], 45.15)
    return generated, optimal, levels


def station_log(route, events):
    """Recover physical station arrival times, including stations the truck passes."""
    positions = {}
    distance = 0
    for leg, node in zip(route.driving, route.nodes[1:]):
        distance += round(leg * SPEED_KMH, 6)
        if node.station:
            positions[distance] = node.name
    log = {}
    distance, energy = 0, CAPACITY
    for event in events:
        if event["type"] == "drive":
            distance += round(event["distance_km"], 6)
            energy -= CONSUMPTION * event["distance_km"]
            if distance in positions:
                log[positions[distance]] = (event["end_time"], round(energy, 6))
        if event["type"] == "charge":
            energy += event["energy_charged_min_kWh"]
    return log


HEIGHT = 1260
LEFT, RIGHT = 33, 867
LIGHT = "#F0F5F6"
MUTED = "#607985"


def block(ax, x, y, width, height, color, **kwargs):
    ax.add_patch(Rectangle((x, y), width, height, facecolor=color, **kwargs))


def heading(ax, y, title, result, color=INK):
    text(ax, LEFT, y, title, 16, INK, True)
    text(ax, RIGHT, y, result, 15, color, True, "right")


def route_panel(ax, route):
    gap = station_section_conditions(route)["violations"]
    assert len(gap) == 1 and (gap[0]["start"], gap[0]["end"]) == ("A", "B")
    assert isclose(gap[0]["driving_hours"], 5.35) and isclose(gap[0]["driving_and_service_hours"], 7.25)
    text(ax, LEFT, 26, "A counterexample to three-point charging selection", 18, INK, True)
    text(ax, LEFT, 55, "On this constructed route, the optimal plan reaches B with exactly 375 kWh. "
         "The sampling rule skips that value.", 10.8, SUB)
    line(ax, LEFT, 77, RIGHT, 77)
    heading(ax, 105, "The instance", f"{sum(route.driving) * SPEED_KMH:,.0f} km")
    text(ax, LEFT, 133, "Driving times are shown above the legs. Customer service is uninterrupted.", 10, SUB)
    points = [63 + 129 * i for i in range(len(route.nodes))]
    y = 191
    line(ax, points[0], y, points[-1], y, MUTED, 1.7)
    for i, (x, node) in enumerate(zip(points, route.nodes)):
        if i:
            minutes = round(route.driving[i - 1] * 60)
            hours, minutes = divmod(minutes, 60)
            duration = f"{hours} h {minutes:02d} min" if hours and minutes else (
                f"{hours} h" if hours else f"{minutes} min")
            text(ax, (x + points[i - 1]) / 2, y - 23, duration, 10, INK, True, "center")
        if node.station:
            block(ax, x - 14, y - 14, 28, 28, TEAL, zorder=3)
            caption = "Charger"
        else:
            color = INK if node.service else MUTED
            ax.scatter(x, y, s=515, color=color, edgecolor="white", zorder=3)
            caption = "Customer" if node.service else ("Origin" if i == 0 else "Destination")
        ax.text(x, y, node.name, fontsize=11, color="white", fontweight="bold",
                va="center", ha="center", zorder=5)
        text(ax, x, y + 30, caption, 9.9, SUB, align="center")
        if node.service:
            text(ax, x, y + 48, clock(node.service), 9.6, INK, True, "center")
    block(ax, LEFT, 261, RIGHT - LEFT, 59, LIGHT)
    text(ax, 47, 280, "A to B requires 5 h 21 min of driving and 1 h 54 min of service at X.", 10.6, INK, True)
    text(ax, 47, 302, "Section 3.3.5 covers routes with at most 4 h 30 min of driving and 6 h including service between stations.", 9.6, SUB)
    text(ax, LEFT, 342, "Truck", 10, INK, True)
    text(ax, 110, 342, "Starts full at 1,555 kWh  ·  60 km/h  ·  100 kWh per driving hour  ·  100 kW charging at every station", 9.9, SUB)
    text(ax, LEFT, 364, "Driver", 10, INK, True)
    text(ax, 110, 364, "Breaks of at least 45 min  ·  Daily rests of 11 h  ·  9 h driving and 13 h elapsed between daily rests", 9.9, SUB)


def legend(ax, y):
    entries = [(33, "drive", "Driving"), (147, "service", "Service"), (259, "break", "Break"),
               (359, "rest", "Daily rest"), (484, "charge", "Charging"), (613, "overlap", "Charging during a break or rest")]
    for x, kind, name in entries:
        if kind == "overlap":
            block(ax, x, y - 6, 21, 12, "white", edgecolor=TEAL, hatch="////", lw=.7)
        else:
            block(ax, x, y - 6, 21, 12, COLORS[kind])
        text(ax, x + 28, y, name, 9.2, SUB)


def time_x(hours):
    return 44 + hours * 17.6


def timeline(ax, events, y, optimal):
    """Both timelines use hours from the origin and identical scales."""
    for i, e in enumerate(events):
        hours = e["duration_minutes"] / 60
        if hours < 1e-7:
            continue
        x = time_x(e["start_time"])
        kind = e["type"].split("@")[0]
        width = hours * 17.6
        block(ax, x, y - 15, width, 30, COLORS[kind], edgecolor="white", lw=.55)
        if i + 1 < len(events) and events[i + 1].get("sync_window_type") == kind:
            duration = events[i + 1]["energy_charged_min_kWh"] / POWER
            block(ax, x, y - 15, duration * 17.6, 30, "none", edgecolor=TEAL, hatch="////", lw=.7)
        if kind == "rest":
            ax.text(x + width / 2, y, "Daily rest  ·  11 h", fontsize=9.5, ha="center", va="center",
                    color=INK, bbox=dict(facecolor=COLORS["rest"], pad=1.8, lw=0))
        elif kind == "service":
            text(ax, x + width / 2, y, e["type"][-1], 9.5, "white", True, "center")
        elif kind == "charge":
            line(ax, x + width / 2, y - 15, x + width / 2, y + 15, TEAL, 1.8)
    for t in range(0, 46, 5):
        x = time_x(t)
        line(ax, x, y + 15, x, y + 20, SUB)
        text(ax, x, y + 32, str(t), 9.1, SUB, align="center")
    line(ax, time_x(0), y + 15, time_x(46), y + 15, SUB)
    for station, (t, _) in station_log(ROUTE, events).items():
        x = time_x(t)
        titles = ({"A": "A  ·  90 min charge", "B": "B  ·  6 min", "C": "C  ·  48 min"} if optimal
                  else {"A": "A  ·  charge to full", "B": "Pass B", "C": "Pass C"})
        line(ax, x, y - 28, x, y - 15, TEAL)
        offset = {"A": 0, "B": -15, "C": 14} if optimal else {"A": 0, "B": 0, "C": -10}
        text(ax, x + offset[station], y - 40, titles[station], 9.7, TEAL, True, "center")
    end = time_x(events[-1]["end_time"])
    line(ax, end, y - 15, end, y + 15, INK, 1.1)
    text(ax, end + 9, y, "D", 9.7, INK, True, "center")
    if optimal:
        later = time_x(45.15)
        line(ax, end + 18, y, later, y, TEAL, 1.0, "--")
        line(ax, later, y - 6, later, y + 6, TEAL, 1.0)
        text(ax, (end + later) / 2, y - 14, "8 h 36 min earlier", 9.5, TEAL, True, "center")
    text(ax, 445, y + 53, "Elapsed hours from the origin", 9.2, SUB, align="center")


def sampled_panel(ax, events, levels):
    assert [e["cs_node"] for e in events if e["type"] == "charge"] == ["A"]
    assert station_log(ROUTE, events)["B"][1] == 1020
    heading(ax, 415, "The plan returned by three-point sampling", clock(events[-1]["end_time"]), RED)
    legend(ax, 454)
    timeline(ax, events, 527, False)
    text(ax, LEFT, 608, "Both plans reach A after 10 h 30 min. Here the driver rests and charges to 1,555 kWh, then passes B with 1,020 kWh.", 10)
    text(ax, LEFT, 629, "From A, 10 h of driving remain. The driver reaches the 9 h daily limit 36 min before C and rests again.", 10.4)
    text(ax, LEFT, 665, "Where the search loses the one-rest plan", 11.7, INK, True)
    text(ax, LEFT, 689, "A different branch reaches B with an energy range that includes 375 kWh. On the interval below, the rule keeps", 10.1, SUB)
    text(ax, LEFT, 706, "only the endpoints and midpoint. None of the three can achieve the minimum route time.", 10.1, SUB)
    def energy_x(value):
        return 69 + (value - levels[0]) * 762 / (levels[-1] - levels[0])
    line(ax, 69, 752, 831, 752, GRID, 2.3)
    for value in [*levels, 375]:
        x = energy_x(value)
        missed = value == 375
        color = TEAL if missed else INK
        ax.scatter(x, 752, marker="D" if missed else "o", color=color, s=72 if missed else 55, zorder=4)
        text(ax, x, 734, f"{value:g} kWh", 10, color, True, "center")
        text(ax, x, 771, "Missed optimum" if missed else "Kept", 9.5, color, missed, "center")


def optimal_panel(ax, events):
    assert [e["cs_node"] for e in events if e["type"] == "charge"] == ["A", "B", "C"]
    log = station_log(ROUTE, events)
    assert [log[k][1] for k in ("A", "B", "C")] == [760, 375, 0]
    heading(ax, 816, "The optimal plan", clock(events[-1]["end_time"]), TEAL)
    legend(ax, 854)
    timeline(ax, events, 926, True)
    text(ax, LEFT, 1005, "At A the truck charges from 760 to 910 kWh. The driver continues for one hour before resting, leaving exactly", 10.3)
    text(ax, LEFT, 1025, "9 h to drive. After the rest, driving to X and serving X would take 6 h 06 min. The latest possible break is before service.", 10.0)
    text(ax, LEFT, 1057, "From the end of the break at X to the next break at C", 11.4, INK, True)
    i = next(i for i, e in enumerate(events) if e["type"] == "service@X")
    minutes = [round(e["duration_minutes"]) for e in events[i:i + 4]]
    assert minutes == [114, 9, 6, 231]
    x = LEFT
    for kind, duration, name in zip(("service", "drive", "charge", "drive"), minutes,
                                    ("Service at X  ·  114 min", "", "", "Drive to C  ·  231 min")):
        w = duration * (RIGHT - LEFT) / 360
        block(ax, x, 1100, w, 28, COLORS[kind], edgecolor="white", lw=.55)
        center = x + w / 2
        if name:
            text(ax, center, 1114, name, 10, "white" if kind == "service" else INK, align="center")
        else:
            line(ax, center, 1083, center, 1099, TEAL if kind == "charge" else SUB)
            if kind == "charge":
                text(ax, center + 5, 1083, "Charge at B  ·  6 min", 9.5, TEAL, True)
            else:
                text(ax, center - 5, 1083, "Drive to B  ·  9 min", 9.5, SUB, align="right")
        x += w
    text(ax, LEFT, 1152, "Why exactly 375 kWh at B?", 11.4, INK, True)
    text(ax, LEFT, 1177, "At most 375 kWh", 10, TEAL, True)
    text(ax, 181, 1177, "To finish with one rest, the driver must drive at least 1 h beyond A on day one.", 10)
    text(ax, 181, 1196, "The 13 h limit leaves 90 min to charge at A. That gives at most 375 kWh on arrival at B.", 10)
    text(ax, LEFT, 1220, "At least 375 kWh", 10, TEAL, True)
    text(ax, 181, 1220, "Reaching C takes 385 kWh. The 6 min available at B add only 10 kWh. The truck reaches C", 10)
    text(ax, 181, 1239, "empty and charges 80 kWh during its break for the final 48 min drive.", 10)


ROUTE = example_route(1.90)


def main():
    generated, optimal, levels = schedules(ROUTE)
    fig, ax = canvas(HEIGHT)
    route_panel(ax, ROUTE)
    sampled_panel(ax, generated, levels)
    optimal_panel(ax, optimal)
    for y in (386, 787):
        line(ax, LEFT, y, RIGHT, y, GRID, 1.0)
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "charging-counterexample.pdf", metadata={"Title": "A counterexample to three-point charging selection"})
    for name, top, bottom in [("route", 0, 385), ("sampled", 387, 786), ("optimal", 788, HEIGHT)]:
        bounds = Bbox.from_extents(0, (HEIGHT - bottom) / 90, 10, (HEIGHT - top) / 90)
        fig.savefig(OUT / f"counterexample-{name}.png", bbox_inches=bounds, dpi=185)
    plt.close(fig)


if __name__ == "__main__":
    main()
