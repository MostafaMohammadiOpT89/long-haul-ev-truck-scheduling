"""One-page examples of when a break can and cannot be moved to a charger.

Run from the project root with python -m analysis.paper_figures.charging_cases.
"""
from math import ceil

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Circle

from analysis.methodology.charging_cases import CASES, compare
from analysis.methodology.overnight_coverage import historical_examples
from analysis.paper_figures.charging_counterexample import (
    LEFT, RIGHT, LIGHT, MUTED, block, heading, legend,
)
from analysis.paper_figures.charging_selection import (
    COLORS, GRID, INK, OUT, RED, SUB, TEAL, canvas, line, text,
)
from policies.labeling.functional.network import station_section_conditions

DEST = OUT / "charging-cases"
PALE = "#E3F3EF"
HEIGHT = 1260

# Each row relates to the verified schedules returned in the order of CASES.
COPY = [
    (
        "A roadside break without charging",
        "Both breaks before the daily rest are ordinary breaks. The truck charges separately at A.",
        "The driver passes A and takes two daily rests before serving X. Charging starts at B.",
        "At A the truck charges for 27 min. The driver then drives 4 h 09 min, breaks for 45 min and drives 33 min to the rest.",
        "Why the driver must stop before serving X",
        ("After the rest, reaching X takes 252 min. Adding 114 min of service gives 366 min,",
         "six minutes over the limit. The driver cannot wait until B to take the break."),
        ("At 370 kWh, reaching C requires 9 min of charging at B. Service at X and driving to C leave only 6 min.",
         "At 405 kWh, charging longer at A moves the rest earlier along the road. The next day needs 9 h 18 min of driving.",
         "At 375 kWh, the truck charges for 6 min at B and drives exactly 9 h on the second day. Both limits hold."),
    ),
    (
        "Service alone pushes the route over the limit",
        "The driver could drive from A to B without a break. Serving both customers changes that conclusion.",
        "The driver rests at G and again after C. A full battery on departure from A leaves 5 kWh at B.",
        "The driver takes a break at G, charges for 12 min at A and rests 1.8 min later. A second daily rest is unnecessary.",
        "Why even a short drive to B comes too late",
        ("After the rest, the driver needs 246 min of driving and 121.2 min of service to finish X.",
         "That totals 367.2 min. The station is just 1.2 min beyond X, but the driver must break before service."),
        ("To finish with one daily rest, the first day leaves at most 12 min to charge at A. This caps arrival at B at 3 kWh.",
         "After the break at X, service and driving to E leave 25.8 min for B and C together. That buys 430 kWh.",
         "The truck needs 433 kWh from B to E. The missing 3 kWh must already be on board at B."),
    ),
    (
        "Nine minutes lost with the same two rests",
        "The slower plan buys more energy than the trip requires. Both plans make the same number of daily rest stops.",
        "The driver charges for 81 min at A, passes B with 945 kWh and reaches the destination with 15 kWh left.",
        "Charging takes 66 min at A and 6 min at B. The truck passes C and finishes with an empty battery.",
        "Why six minutes of charging at B are enough",
        ("After the first rest, driving to X and serving U and X would take 390 min without a break.",
         "The driver breaks before X. Service at X and driving to the next rest then use 354 of the available 360 min."),
        ("From B to the destination the truck needs 930 kWh. The six minutes left at B and C can supply just 10 kWh.",
         "Arriving at B with 920 to 930 kWh lets the truck finish empty. The plan shown uses the lower end of this range.",
         "Moving 10 kWh of charging from B to A also works. Buying 15 kWh more than needed costs nine minutes."),
    ),
    (
        "No charging at all before the daily rest",
        "A larger battery lets the truck pass A. The optimum now lies at the lower endpoint of the arrival interval at B.",
        "The 1,660 kWh truck spends 126 min at P and charges for 27 min at A. Both breaks are away from a charger.",
        "The 1,705 kWh truck spends 153 min at P and passes A. Its first charge lasts 6 min at B.",
        "Why the same arrival energy now survives",
        ("The larger battery supplies the 45 kWh that the other truck buys at A. The extra 27 min of service at P",
         "use exactly the time saved at A. Both trucks drive 537 min before resting and then follow the same plan."),
        ("Passing A leaves 375 kWh on arrival at B. This is the lower endpoint of the relevant arrival interval.",
         "The algorithm processes that endpoint separately, so discarding the conflicting interval still leaves a valid plan.",
         "The service at X still forces a break before B. The route violates the sufficient bounds, yet the optimum survives."),
    ),
]


def duration(hours):
    h, rem = divmod(round(hours * 3600), 3600)
    m, sec = divmod(rem, 60)
    return (f"{h} h " if h else "") + (f"{m:02d} min" if h else f"{m} min") + (f" {sec} s" if sec else "")


def header(ax, category, title, intro, tag):
    text(ax, LEFT, 32, category.upper(), 9.8, TEAL, True)
    text(ax, RIGHT, 32, tag, 10, SUB, True, "right")
    text(ax, LEFT, 73, title, 21, INK, True)
    text(ax, LEFT, 107, intro, 11, SUB)
    line(ax, LEFT, 132, RIGHT, 132)


def route_panel(ax, case):
    route = case.route
    bad, = station_section_conditions(route)["violations"]
    title = "Route with the larger battery" if case.slug == "first-charge" else "Prescribed route"
    text(ax, LEFT, 159, title, 14.5, INK, True)
    text(ax, RIGHT, 159, "Driving above each leg  ·  Service below each customer  ·  Minutes", 10, SUB, align="right")
    points = {node.name: 62 + i * 776 / (len(route.nodes) - 1) for i, node in enumerate(route.nodes)}
    y = 224
    line(ax, 62, y, 838, y, MUTED, 1.4)
    line(ax, points["A"], y, points["B"], y, RED, 2.5)
    for i, node in enumerate(route.nodes):
        x = points[node.name]
        if i:
            left = points[route.nodes[i - 1].name]
            minutes = round(60 * route.driving[i - 1], 4)
            color = RED if points["A"] < x <= points["B"] else INK
            text(ax, (x + left) / 2, y - 25, f"{minutes:g}", 10.4, color, True, "center")
        if node.station:
            block(ax, x - 14, y - 14, 28, 28, TEAL, zorder=2.5)
            desc = "Charger"
        else:
            ax.add_patch(Circle((x, y), 14.5, facecolor=INK if node.service else MUTED, zorder=2.5))
            desc = f"{node.service * 60:g} min" if node.service else ("Origin" if i == 0 else "Destination")
        text(ax, x, y, node.name, 11, "white", True, "center")
        text(ax, x, y + 31, desc, 9.6, SUB, align="center")
    block(ax, LEFT, 282, RIGHT - LEFT, 51, LIGHT)
    text(ax, 50, 307, "A to B", 11.5, INK, True)
    for x, key, name, limit in [(139, "driving_hours", "Driving", 270),
                               (465, "driving_and_service_hours", "Driving and service", 360)]:
        actual = round(60 * bad[key], 5)
        color = RED if actual > limit else TEAL
        status = "over" if actual > limit else "within"
        text(ax, x, 307, f"{name}   {actual:g} min   ·   {status} {limit} min", 10.6, color, True)
    state = "enabled" if case.overnight else "disabled"
    text(ax, LEFT, 359, f"Starts full at {case.capacity:,} kWh   ·   {case.power:,} kW chargers   ·   "
         f"100 kWh per driving hour   ·   60 km/h   ·   Rest charging {state}", 10.4, SUB)


def timeline(ax, case, events, y, end, title, note, color):
    heading(ax, y, title, duration(events[-1]["end_time"]), color)
    x0, width = 44, 809 / end
    cy = y + 66
    for t in range(0, end + 1, 5):
        x = x0 + t * width
        line(ax, x, cy + 16, x, cy + 22, GRID, .7)
        text(ax, x, cy + 35, f"{t} h" if t == end else str(t), 9.1, SUB, align="center")
    line(ax, x0, cy + 16, x0 + width * end, cy + 16, GRID)
    charges = []
    for i, e in enumerate(events):
        kind = e["type"].split("@")[0]
        x, w = x0 + width * e["start_time"], width * e["duration_minutes"] / 60
        if kind == "charge":
            if e["sync_window_type"]:
                x = x0 + width * events[i-1]["start_time"]
                w = width * e["energy_charged_min_kWh"] / case.power
                block(ax, x, cy - 16, w, 32, "none", edgecolor=TEAL, hatch="////", lw=.7)
            else:
                block(ax, x, cy - 16, max(.85, w), 32, TEAL)
            charges.append((x + w / 2, e["cs_node"]))
        elif w > 1e-6:
            block(ax, x, cy - 16, w, 32, COLORS[kind], edgecolor="white", lw=.4 if w > 2 else 0)
            if kind == "rest":
                text(ax, x + w / 2, cy, "Daily rest  ·  11 h", 9.3, INK, align="center")
            elif kind == "service":
                text(ax, x + w / 2, cy, e["type"][-1], 8.7, "white", True, "center")
    for i, (x, name) in enumerate(charges):
        shift = (-7 if i + 1 < len(charges) and charges[i+1][0] - x < 20 else
                 7 if i and x - charges[i-1][0] < 20 else 0)
        line(ax, x, cy - 16, x + shift, cy - 24, TEAL, .85)
        text(ax, x + shift, cy - 32, name, 9.2, TEAL, True, "center")
    text(ax, LEFT, cy + 64, note, 10.2, SUB)


def interval(ax, case, control):
    low, high = case.piece
    left, right = 83, 813
    def x(value):
        return left + (right - left) * (value - low) / (high - low)
    y = 982
    block(ax, LEFT, y - 65, RIGHT - LEFT, 115, LIGHT)
    text(ax, 50, y - 42, "Arrival energy at B on the conflicting interval", 11.8, INK, True)
    message = "Interior range lost" if case.slug == "extra-energy" else "Interior value lost"
    text(ax, 848, y - 42, "Endpoint retained" if control else message, 10.8,
         TEAL if control else RED, True, "right")
    line(ax, left, y, right, y, MUTED, 2.2)
    for value in (low, high):
        ax.add_patch(Circle((x(value), y), 5.4, facecolor="white", edgecolor=MUTED, lw=1.5, zorder=3))
        if value != case.target:
            text(ax, x(value), y + 25, f"{value} kWh", 10.3, SUB, align="center")
    position = x(case.target)
    if case.slug == "extra-energy":
        line(ax, position, y, x(930), y, TEAL, 7)
        position = (position + x(930)) / 2
        label = "920–930 kWh optimal"
    else:
        ax.add_patch(Circle((position, y), 6.5, facecolor=TEAL, edgecolor="white", lw=.85, zorder=4))
        label = f"{case.target} kWh optimal"
    if control:
        text(ax, position - 16, y + 25, label, 10.7, TEAL, True)
    else:
        text(ax, position, y + 25, label, 10.7, TEAL, True, "center")


def case_page(i, case, pair, first):
    fig, ax = canvas(HEIGHT)
    title, intro, top, bottom, why, detail, reasoning = COPY[i]
    control = case.slug == "first-charge"
    tag = "COMPARISON" if control else "COUNTEREXAMPLE"
    header(ax, f"Charging selection    /    {tag}  {i+1:02d}", title, intro,
           "Constructed route    •    Section 3.3.5")
    route_panel(ax, case)
    line(ax, LEFT, 385, RIGHT, 385)
    legend(ax, 415)
    end = ceil(case.expected[0] / 5) * 5
    if control:
        timeline(ax, CASES[0], first, 462, end, "Smaller battery  ·  optimal schedule", top, INK)
        timeline(ax, case, pair[1], 641, end, "Larger battery  ·  optimal schedule", bottom, TEAL)
    else:
        timeline(ax, case, pair[0], 462, end, "If we discard the conflicting intervals", top, RED)
        timeline(ax, case, pair[1], 641, end, "Optimal schedule", bottom, TEAL)
    line(ax, LEFT, 802, RIGHT, 802)
    result = "Same route time" if control else duration(case.expected[0] - case.expected[1]) + " saved"
    heading(ax, 835, why, result, TEAL)
    for j, row in enumerate(detail):
        text(ax, LEFT, 868 + 22 * j, row, 10.7, SUB)
    interval(ax, case, control)
    for j, row in enumerate(reasoning):
        text(ax, LEFT, 1060 + 24 * j, row, 10.6, INK)
    block(ax, LEFT, 1133, RIGHT - LEFT, 44, PALE)
    conclusion = ("Discarding the conflicting intervals also yields 36 h 33 min for the larger battery." if control else
                  f"Keeping {case.target} kWh at B on this interval restores the optimum of {duration(case.expected[1])}.")
    text(ax, 50, 1155, conclusion, 10.9, TEAL, True)
    text(ax, LEFT, 1201, "Limits per day   9 h driving and 13 h elapsed    ·    Breaks at least 45 min    ·    Daily rests at least 11 h", 9.6, SUB)
    text(ax, LEFT, 1226, "The discard test deliberately ignores the station bounds. An independent continuous search verifies the optimum.", 9.6, SUB)
    return fig


def benchmark_page(results, rows):
    """Show an actual replacement at the lower endpoint and all four bounds."""
    fig, ax = canvas(HEIGHT)
    header(ax, "Charging selection    /    historical examples", "Why the break can move to the station",
           "The four historical routes use the original per-leg layout. All five conflicts admit a replacement.",
           "Rest charging disabled    •    Section 3.3.5")
    heading(ax, 167, "After the daily rest", "short_cl3_cu5_Balanced", TEAL)
    record = next(r for r in results if r.name == "short_cl3_cu5_Balanced")
    (station, lo, hi), = record.intervals
    text(ax, LEFT, 202, f"Both schedules reach {station} with {lo:.2f} kWh, the lower end of the {lo:.2f}–{hi:.2f} kWh interval.", 11, SUB)
    text(ax, LEFT, 228, "The 11-hour rest is already over. No charging takes place during that rest.", 11, SUB)
    left, scale = 190, 3.65
    for i, (row, y) in enumerate(zip(rows, (322, 435))):
        x = left
        text(ax, LEFT, y - 11, "Break after" if not i else "Break at", 11, INK, True)
        text(ax, LEFT, y + 11, "customer 5" if not i else "the station", 11, INK, True)
        for j, (kind, minutes) in enumerate(row):
            w = minutes * scale
            label = {"drive": "Drive", "break": "Break", "service": "Serve 5"}[kind]
            block(ax, x, y - 25, w, 50, COLORS[kind], edgecolor="white", lw=.8)
            fg = "white" if kind == "service" else INK
            text(ax, x + w/2, y - 9, label, 9.8, fg, True, "center")
            value = f"{round(minutes, 1):g} min"
            text(ax, x + w/2, y + 10, value, 9.2, fg, align="center")
            if j == 3:
                arrival = x if i else x + w
                line(ax, arrival, y - 37, arrival, y + 27, TEAL, 1.5)
                text(ax, arrival, y - 49, f"Station at {(arrival-left)/scale:.1f} min", 10.2, TEAL, True, "center")
            x += w
        text(ax, RIGHT, y - 8, f"{(x-left)/scale:.1f} min", 12, INK, True, "right")
        text(ax, RIGHT, y + 11, "elapsed", 9.7, SUB, align="right")
    block(ax, LEFT, 490, RIGHT - LEFT, 85, PALE)
    text(ax, 50, 516, "Moving the break frees 45 minutes for charging at the station", 12, TEAL, True)
    text(ax, 50, 546, "At 350 kW the truck can fill the remaining 255.94 kWh during the break. Both options take 144.2 min before any charge.", 10.2, INK)
    heading(ax, 619, "A lower bound for each route", "Hours")
    text(ax, LEFT, 654, "Each route requires more than 18 hours of driving, so the driver needs at least two 11-hour rests.", 10.8, SUB)
    text(ax, LEFT, 680, "Add driving, service and the time needed to buy the missing energy. Allow every break to fit inside charging.", 10.8, SUB)
    xcols = (42, 330, 464, 545, 654, 756, 858)
    labels = ("Route", "Intervals", "Drive + serve", "Rest", "Charge", "Bound", "Plan")
    for i, (x, name) in enumerate(zip(xcols, labels)):
        text(ax, x, 731, name, 9.8, INK, True, "right" if i else "left")
    line(ax, LEFT, 751, RIGHT, 751, SUB, 1)
    for j, record in enumerate(results):
        y = 777 + 51*j
        values = (record.name, len(record.intervals), f"{record.work:.3f}", f"{record.rest:g}",
                  f"{record.charging:.3f}", f"{record.lower_bound:.3f}", f"{record.hours:.3f}")
        for i, (x, value) in enumerate(zip(xcols, values)):
            text(ax, x, y, str(value), 10.4, TEAL if i == 6 else INK, i == 6, "right" if i else "left")
        line(ax, LEFT, y + 25, RIGHT, y + 25, GRID, .6)
    text(ax, LEFT, 982, "Columns are rounded independently. The unrounded plan and lower bound agree to within 0.01 seconds on each route.", 9.9, SUB)
    block(ax, LEFT, 1014, RIGHT - LEFT, 100, PALE)
    text(ax, 50, 1043, "All four functional schedules attain the lower bound.", 13.2, TEAL, True)
    text(ax, 50, 1073, "No feasible schedule can be faster. This verifies the four results independently of the interval argument.", 10.6, INK)
    text(ax, 50, 1095, "These examples illustrate break placement under the earlier station layout.", 10.6, INK)
    text(ax, LEFT, 1150, "Scope of the check", 11.5, INK, True)
    text(ax, LEFT, 1178, "The audit enables the break replacement only after checking the station bounds. It leaves the production solver unchanged.", 10.1, SUB)
    line(ax, LEFT, 1203, RIGHT, 1203)
    text(ax, LEFT, 1229, "Partial charging    ·    500 kWh battery    ·    350 kW chargers    ·    1.49 kWh/km    ·    60 km per-leg setting    ·    60 km/h", 10, SUB)
    return fig


def main():
    cases = [compare(case) for case in CASES]
    results, rows = historical_examples()
    DEST.mkdir(parents=True, exist_ok=True)
    with PdfPages(DEST / "charging-cases.pdf", metadata={"Title": "Break placement and charging selection"}) as pdf:
        for i, (case, pair) in enumerate(zip(CASES, cases)):
            fig = case_page(i, case, pair, cases[0][1])
            fig.savefig(DEST / f"{case.slug}.pdf", metadata={"Title": COPY[i][0]})
            pdf.savefig(fig)
            plt.close(fig)
        fig = benchmark_page(results, rows)
        fig.savefig(DEST / "overnight-disabled.pdf", metadata={"Title": "Four routes without overnight charging"})
        pdf.savefig(fig)
        plt.close(fig)


if __name__ == "__main__":
    main()
