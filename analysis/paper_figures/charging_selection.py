"""Draw the two Section 3.3.5 examples from verified schedule prefixes and solves.

Run with python -m analysis.paper_figures.charging_selection from the project root.
"""
from dataclasses import replace
from math import isclose
from types import SimpleNamespace
from unittest.mock import patch

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from analysis.methodology.ordinary_extension_coverage import station_arrivals
from analysis.methodology import archived_selection
from analysis.methodology.archived_selection import sample_charge_interval
from analysis.methodology.three_point_counterexample import (
    CAPACITY, CONSUMPTION, POWER, check_schedule, example_route,
)
from analysis.paper_figures.paths import FIGURES
from analysis.methodology.arrival_examples import recorded_route
from main_parameter_settings import BASE_SCENARIO
from experiments.results import validate_labeling_clocks
from policies.labeling.exact import solver as exact
from policies.labeling.exact.schedule import reconstruct as exact_schedule
from policies.labeling.functional import labeling_algorithm as functional
from policies.labeling.functional.network import Route, station_section_conditions
from policies.labeling.functional.schedule import reconstruct

OUT = FIGURES / "methodology"
INK, SUB, GRID = "#203748", "#465D6B", "#BBC9D0"
DRIVE, SERVICE, BREAK, REST = "#DFE6EB", "#314D65", "#F2B862", "#C8BBD9"
TEAL, RED = "#006D68", "#A74426"
COLORS = {"drive": DRIVE, "service": SERVICE, "break": BREAK, "rest": REST, "charge": TEAL}
mpl.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "hatch.linewidth": 1.1})


class BenchmarkTrace(functional.LabelingAlgorithm):
    def charge(self, label):
        before = self.discarded_charging_intervals
        yield from super().charge(label)
        if self.discarded_charging_intervals > before:
            self.conflict = label


def benchmark_prefixes():
    """Replay one arrival from the actual conflicting label and its replacement."""
    name = "short_cl3_cu5_Balanced"
    route = recorded_route(name)  # Historical example with a known arrival conflict.
    solver = BenchmarkTrace(route, BASE_SCENARIO["battery_kwh"], BASE_SCENARIO["charging_power_kw"],
                            BASE_SCENARIO["consumption_kwh_per_km"])
    best, complete, _ = solver.solve()
    assert complete and best and solver.discarded_charging_intervals == 1
    early = solver.conflict
    assert route.nodes[early.node].name == "CS_5_6_0" and abs(early.lower) < 1e-7
    _, arrivals = station_arrivals(solver, early)
    station = next(a for a in arrivals if a.sync_kind == "break" and a.lower <= early.lower
                   and a.upper >= early.upper - 1e-7 and a.suffix.value(early.lower, solver.rho) < 1e-7
                   and isclose(a.resources[0].value(early.lower, solver.rho),
                               early.resources[0].value(early.lower, solver.rho)))
    prefix = Route(route.nodes[:early.node + 1], route.driving[:early.node])
    replay = SimpleNamespace(route=prefix, capacity=solver.capacity, rho=solver.rho,
                             consumption=solver.consumption)
    rows = []
    for label in (early, station):
        events, _ = reconstruct(replace(label, lower=early.lower), replay)
        validate_labeling_clocks(events)
        last_rest = max(i for i, e in enumerate(events) if e["type"] == "rest")
        rows.append([(e["type"].split("@")[0], e["duration_minutes"]) for e in events[last_rest + 1:]])
    assert [k for k, _ in rows[0]] == ["drive", "service", "break", "drive"]
    assert [k for k, _ in rows[1]] == ["drive", "service", "drive", "break"]
    assert isclose(sum(d for _, d in rows[0]), sum(d for _, d in rows[1]))
    # Hold departure SOC fixed at the energy supplied by a whole 45-minute break.
    # The common purchase is illustrative; neither prefix is the final chosen path.
    minutes = rows[1][-1][1]
    rows[0].append(("charge", minutes))
    rows[1][-1] = ("overlap", minutes)
    return rows, minutes / (60 * solver.rho)


def solve_example():
    route = example_route(1.90)
    assert not station_section_conditions(route)["satisfied"]
    args = route, CAPACITY, POWER, CONSUMPTION
    try:
        functional.LabelingAlgorithm(*args)
    except ValueError as error:
        assert "station-section condition" in str(error)
    else:
        raise AssertionError("The station-section check accepted an out-of-scope route")
    continuous = exact.Solver(*args)
    label, vertex, complete, bound, _ = continuous.solve()
    assert complete and label is not None
    optimal, _, final = exact_schedule(label, vertex, continuous)
    assert abs(final[exact.T] - bound) <= exact.OPT_TOL
    check_schedule(optimal, final[exact.T], final[exact.SOC])
    charging_b = next(e for e in optimal if e.get("cs_node") == "B")
    interior = round(charging_b["arrival_soc_min_kWh"], 6)
    assert interior == 375 and isclose(bound, 36.55)

    def sampled(add_interior):
        seen = []

        def record(resources, lo, hi, *args, **kwargs):
            if isclose(lo, 370) and isclose(hi, 405):
                if add_interior:
                    kwargs["extra_choices"] = (interior,)
                pieces = sample_charge_interval(resources, lo, hi, *args, **kwargs)
                seen.append(sorted({round(p.incoming(p.lower), 6) for p in pieces}))
                return pieces
            return sample_charge_interval(resources, lo, hi, *args, **kwargs)

        solver = archived_selection.Solver(*args)
        with patch.object(archived_selection, "sample_charge_interval", record):
            best, done, _ = solver.solve()
        assert done and best is not None and len(seen) == 1
        events, _ = reconstruct(best, solver)
        duration = best.resources[0].value(best.lower, solver.rho)
        check_schedule(events, duration, best.lower)
        return events, seen[0], duration

    sampled_path, levels, duration = sampled(False)
    _, revised, recovered = sampled(True)
    assert levels == [370, 387.5, 405] and revised == sorted([*levels, interior])
    assert isclose(duration, 45.15) and isclose(recovered, bound)
    return optimal, sampled_path, levels, interior


def canvas(height):
    fig = plt.figure(figsize=(10, height / 90), facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 900), ylim=(height, 0))
    ax.set_axis_off()
    return fig, ax


def text(ax, x, y, value, size=10, color=INK, bold=False, align="left"):
    ax.text(x, y, value, va="center", ha=align, fontsize=size, color=color,
            fontweight="bold" if bold else "normal")


def line(ax, x1, y1, x2, y2, color=GRID, width=.8, style="-"):
    ax.plot([x1, x2], [y1, y2], color=color, lw=width, ls=style, solid_capstyle="butt")


def bar(ax, x, y, w, height, kind, label=None, overlap=0):
    color = BREAK if kind == "overlap" else COLORS[kind]
    ax.add_patch(Rectangle((x, y - height / 2), w, height, facecolor=color, edgecolor="white", lw=.65))
    if overlap:
        ax.add_patch(Rectangle((x, y - height / 2), overlap, height,
                               facecolor="none", edgecolor=TEAL, hatch="////", lw=.7))
    if label:
        text(ax, x + w / 2, y, label, 9.4, "white" if kind in ("service", "charge") else INK,
             align="center")


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=210, facecolor="white")
    plt.close(fig)


def break_placement():
    rows, purchase = benchmark_prefixes()
    fig, ax = canvas(241)
    scale, start = 3.37, 148
    text(ax, 12, 18, "Break placement after a daily rest", 13, bold=True)
    text(ax, 888, 18, f"Same charge at the station  ·  {purchase:g} kWh at {BASE_SCENARIO['charging_power_kw']:g} kW", 9.7, SUB, align="right")
    line(ax, 12, 36, 888, 36)
    for i, (row, y) in enumerate(zip(rows, [89, 151])):
        text(ax, 12, y, ["Break at customer", "Break at station"][i], 10, bold=True)
        x = start
        for kind, minutes in row:
            width = minutes * scale
            if kind == "overlap":
                bar(ax, x, y, width, 31, kind, overlap=width)
                ax.text(x + width / 2, y, "Break + charge", ha="center", va="center", fontsize=9.5,
                        color=INK, bbox=dict(facecolor="white", lw=0, pad=1.7))
            else:
                name = {"service": "Service", "drive": "Drive", "break": "Break", "charge": "Charge"}[kind]
                bar(ax, x, y, width, 31, kind, name)
            if kind in ("overlap", "charge"):
                text(ax, x, y - 25, f"Station at {(x - start) / scale:.1f} min", 9.1, SUB, align="center")
                line(ax, x, y - 19, x, y + 16, INK)
            x += width
        text(ax, x + 9, y, f"{(x - start) / scale:.1f} min", 10.2, TEAL if i else INK, True)
    for t in (0, 30, 60, 90, 120, 150, 180):
        x = start + scale * t
        line(ax, x, 187, x, 192, SUB)
        text(ax, x, 205, str(t), 9, SUB, align="center")
    line(ax, start, 187, start + scale * 190, 187, SUB)
    text(ax, start + scale * 95, 227, "Minutes since the daily rest ended", 9.6, SUB, align="center")
    save(fig, "break-placement")


def clock(hours):
    hours, minutes = divmod(round(hours * 60), 60)
    return f"{hours} h {minutes:02d} min"


def counterexample():
    optimal, sampled, levels, interior = solve_example()
    fig, ax = canvas(530)
    text(ax, 13, 19, "Why three-point sampling misses the optimum", 13.5, bold=True)
    text(ax, 886, 19, "Constructed route outside the station-section limits", 9.3, SUB, align="right")
    line(ax, 13, 38, 887, 38)
    left, scale, arrival_a = 144, 18.25, 10.5
    text(ax, left, 56, "Station A  ·  10 h 30 min from origin", 9.3, SUB)
    text(ax, 886, 56, "Route duration", 9.3, SUB, align="right")
    for events, title, y in [(optimal, "Optimal", 88), (sampled, "Three-point rule", 145)]:
        text(ax, 13, y, title, 10.1, bold=True)
        start = next(i for i, e in enumerate(events) if e.get("cs_node") == "A") - 1
        assert isclose(events[start]["start_time"], arrival_a)
        for j in range(start, len(events)):
            event = events[j]
            kind = event["type"].split("@")[0]
            if event["duration_minutes"] < 1e-7:
                continue
            x = left + (event["start_time"] - arrival_a) * scale
            width = event["duration_minutes"] * scale / 60
            overlap = 0
            if j + 1 < len(events) and events[j + 1].get("sync_window_type") == kind:
                overlap = events[j + 1]["energy_charged_min_kWh"] * scale / POWER
            bar(ax, x, y, width, 25, kind, overlap=overlap)
            if kind == "rest":
                ax.text(x + width/2, y, "Daily rest · 11 h", color=INK, fontsize=9.1, va="center",
                        ha="center", bbox=dict(facecolor=REST, lw=0, pad=1.7))
            if kind == "charge":
                center = x + width / 2
                line(ax, center, y - 11, center, y + 12, TEAL, 2)
                line(ax, center, y - 13, center, y - 22, TEAL)
                text(ax, center, y - 30, "B · 6 min", 9.5, TEAL, True, "center")
            if event["type"] == "service@X":
                text(ax, x + width / 2, y, "X", 9, "white", True, "center")
                if events is sampled:
                    arrival_b = events[j + 1]["end_time"]
                    bx = left + (arrival_b - arrival_a) * scale
                    line(ax, bx, y - 12, bx, y - 25, SUB)
                    text(ax, bx + 5, y - 25, "Pass B without charging", 9.1, SUB)
            if kind == "break" and overlap and events[j + 1].get("cs_node") == "C":
                line(ax, x, y - 13, x, y - 22, SUB)
                text(ax, x, y - 30, "C", 9.4, SUB, True, "center")
        finish = events[-1]["end_time"]
        text(ax, 886, y, clock(finish), 10.4, TEAL if events is optimal else RED, True, "right")
    for x, kind, name in [(144, "drive", "Drive"), (226, "service", "Service"), (322, "break", "Break"),
                          (410, "rest", "Daily rest"), (520, "charge", "Charge"), (617, "overlap", "Charging during break or rest")]:
        bar(ax, x, 183, 18, 10, kind, overlap=18 if kind == "overlap" else 0)
        text(ax, x + 24, 183, name, 8.9, SUB)
    line(ax, 13, 204, 887, 204)
    text(ax, 13, 226, "The six-hour window from the end of the break at X to station C", 11.2, bold=True)
    service = next(i for i, e in enumerate(optimal) if e["type"] == "service@X")
    window = optimal[service:service+4]
    assert [round(e["duration_minutes"]) for e in window] == [114, 9, 6, 231]
    x = 48
    for event, label in zip(window, ["Service at X  ·  114 min", None, None, "Drive to C  ·  231 min"]):
        kind = event["type"].split("@")[0]
        width = event["duration_minutes"] * 2.23
        bar(ax, x, 288, width, 29, kind, label)
        if label is None:
            center = x + width/2
            line(ax, center, 272, center, 255, TEAL if kind == "charge" else SUB)
            if kind == "charge":
                text(ax, center + 6, 255, "Charge at B  ·  6 min", 9.6, TEAL, True)
            else:
                text(ax, center - 6, 255, "Drive to B  ·  9 min", 9.4, SUB, align="right")
        x += width
    text(ax, 48, 318, "0 min", 9.1, SUB)
    text(ax, x, 318, "360 min  ·  break due at C", 9.1, SUB, align="right")
    line(ax, 13, 341, 887, 341)
    text(ax, 13, 364, "Arrival energy at B on the path to the optimum (kWh)", 11.2, bold=True)
    text(ax, 884, 364, "B to C requires 385 kWh", 9.5, SUB, align="right")
    def position(value):
        return 53 + (value - levels[0]) * 789 / (levels[-1] - levels[0])
    line(ax, position(levels[0]), 420, position(levels[-1]), 420, GRID, 2.5)
    for value in levels:
        x = position(value)
        ax.scatter(x, 420, s=61, c=INK, zorder=4)
        text(ax, x, 401, f"{value:g}", 10.4, INK, True, "center")
        text(ax, x, 440, "Sampled", 9.2, SUB, align="center")
    x = position(interior)
    ax.scatter(x, 420, s=96, color=TEAL, marker="D", zorder=5)
    text(ax, x, 401, f"{interior:g}", 11, TEAL, True, "center")
    text(ax, x, 440, "Missed optimum", 9.4, TEAL, True, "center")
    line(ax, 13, 461, 887, 461)
    for x, title, detail, color in [
        (13, "370 kWh is too little", "Charging at B takes 9 min.\nOnly 6 min are available.", INK),
        (279, "375 kWh fits exactly", "The truck adds 10 kWh in 6 min\nand reaches C as the break falls due.", TEAL),
        (590, "387.5 and 405 kWh are too much", "A single daily rest allows at most 90 min\nof charging at A, giving 375 kWh at B.", INK),
    ]:
        text(ax, x, 479, title, 9.9, color, True)
        text(ax, x, 506, detail, 9.1, SUB)
    save(fig, "arrival-energy")


if __name__ == "__main__":
    break_placement()
    counterexample()
