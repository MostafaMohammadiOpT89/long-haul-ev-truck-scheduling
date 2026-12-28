"""Compare early break pruning with the manuscript algorithm.

Run from the repository root with python -m analysis.methodology.break_pruning.
This experiment uses the production extensions and leaves the solver defaults alone.
"""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import isclose

from common.paths import BENCHMARK, ROOT
from experiments.results import validate_result
from main_parameter_settings import BASE_SCENARIO
from policies.labeling.functional.network import load_route
from policies.labeling.functional.resources import EPS, ZERO, residual_driving, restrict_leq
from policies.labeling.functional.schedule import reconstruct
from policies.labeling.functional.labeling_algorithm import LabelingAlgorithm


class PrunedSolver(LabelingAlgorithm):
    """Omit breaks strictly between a daily rest and the next station."""

    def __init__(self, route, capacity, power, consumption):
        # Also enforces the manuscript's station-section bounds.
        super().__init__(route, capacity, power, consumption)
        stations = [i for i, node in enumerate(route.nodes) if node.station]
        self.sections = range(stations[0], stations[-1]) if stations else range(0)
        self.skipped = 0
        self.frontiers = {False: self.buckets, True: {}}

    def after_rest(self, label):
        if label.node not in self.sections:
            return False
        # A visit can clear sync_kind. Only the station extension, including
        # a zero purchase, ends the section for the purpose of this rule.
        while label.parent is not None:
            if label.action[0] == "charge":
                return False
            if label.action[0] == "rest":
                return True
            label = label.parent
        return False

    def admit(self, label):
        # Keep the two sets of dominance buckets separate until the station.
        # The parent solver uses buckets only during admission, with one queue.
        at_station = label.state == "original" and self.route.nodes[label.node].station
        self.buckets = self.frontiers[not at_station and self.after_rest(label)]
        super().admit(label)

    def extend(self, label, kind):
        if kind != "break" or not self.after_rest(label):
            yield from super().extend(label, kind)
            return
        if label.time_to_next > EPS or not self.route.nodes[label.node + 1].station:
            self.skipped += 1
            return
        # The common position may differ from the actual break location.
        # Only a break with zero residual driving is physically at the station.
        for lo, hi in restrict_leq(label.lower, label.upper, [(residual_driving(label.resources), ZERO)], self.rho):
            yield from super().extend(replace(label, lower=lo, upper=hi), kind)

    def charge(self, label):
        yield from super().charge(label)
        if self.discarded_charging_intervals:
            raise AssertionError("An unsupported interval survived break pruning")


def solve_and_check(solver, name):
    best, completed, _ = solver.solve()
    if not completed:
        raise RuntimeError(f"Incomplete search for {name}")
    if best is None:
        return None
    events, _ = reconstruct(best, solver)
    duration = best.resources[0].value(best.lower, solver.rho)
    record = dict(instance_id=name, feasible=True, activity_timeline=events,
                  total_route_time_hours=duration, final_battery_energy_min_kWh=best.lower,
                  battery_capacity_kWh=solver.capacity,
                  energy_consumption_rate_kWh_per_km=solver.consumption)
    validate_result(record, dict(method="partial", rest_charge_sync=True, battery_kwh=solver.capacity))
    return duration


def compare(name):
    base = BASE_SCENARIO
    route = load_route(BENCHMARK / name / (name + ".txt"), base["station_spacing_km"])
    args = route, base["battery_kwh"], base["charging_power_kw"], base["consumption_kwh_per_km"]
    original = LabelingAlgorithm(*args)
    pruned = PrunedSolver(*args)
    before = solve_and_check(original, name)
    after = solve_and_check(pruned, name)
    if before is None or after is None or not isclose(before, after, abs_tol=1e-7, rel_tol=0):
        raise AssertionError((name, before, after))
    return (name, after, original.discarded_charging_intervals, pruned.discarded_charging_intervals,
            pruned.skipped, original.generated, pruned.generated, original.expanded, pruned.expanded)


def check_generated_cases():
    """Certify pruned solutions with the independent continuous solver."""
    import random

    from analysis.methodology.functional_exactness_stress import generated_case
    from policies.labeling.exact import solver as exact

    for boundary, seed in [(False, 20261209), (True, 20261210)]:
        rng = random.Random(seed)
        for i in range(100):
            case = generated_case(rng, i, boundary)
            args = case["route"], case["capacity"], case["power"], case["consumption"]
            duration = solve_and_check(PrunedSolver(*args), f"generated_{seed}_{i}")
            if duration is None:
                raise AssertionError((seed, i, "No feasible solution"))
            _, _, complete, bound, _ = exact.Solver(*args).solve(incumbent=duration)
            if not complete or abs(duration - bound) > exact.OPT_TOL + 1e-8:
                raise AssertionError((seed, i, duration, bound))
        print(f"Certified 100 generated routes for seed {seed}, boundary={boundary}")


def main():
    names = (ROOT / "instances/PAPER_INSTANCE_SET_43.txt").read_text().splitlines()
    if len(set(names)) != 43 or len(names) != 43:
        raise ValueError("Expected the 43 distinct paper instances")
    print("instance hours conflicts_before conflicts_after omitted_break_branches "
          "generated_before generated_after expanded_before expanded_after")
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(compare, reversed(names)))
    for row in rows:
        print(*row)
    print("Matched", len(rows), "totals", *[sum(column) for column in list(zip(*rows))[2:]])
    check_generated_cases()


if __name__ == "__main__":
    main()
