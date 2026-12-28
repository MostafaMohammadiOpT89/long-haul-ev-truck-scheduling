"""Exact rational certificates for schedules attaining the elementary bound.

An LP only proposes a feasible point for a fixed physical activity pattern.
Fraction arithmetic recovers a basis solution and checks EVERY inequality.
Certificate verification does not depend on an LP solver's success flag or
feasibility tolerance, or on either production labeling implementation.

python -m analysis.methodology.rational_schedule_certificate
python -m analysis.methodology.rational_schedule_certificate --verify
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction as F
import json
from pathlib import Path

from common.paths import BENCHMARK
from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS
from experiments.results import write_json
from .functional_exactness_audit import (
    SOURCE, DESTINATION, base_results, exact_route_data, fraction, stop_bound, verify_input_hashes,
)


@dataclass
class Expression:
    terms: dict
    constant: F = F(0)

    def __add__(self, other):
        if not isinstance(other, Expression):
            other = Expression({}, fraction(other))
        terms = dict(self.terms)
        for key, value in other.terms.items():
            terms[key] = terms.get(key, F(0)) + value
            if not terms[key]:
                del terms[key]
        return Expression(terms, self.constant + other.constant)

    def __mul__(self, number):
        number = fraction(number)
        return Expression({k: v * number for k, v in self.terms.items() if v * number}, self.constant * number)


class Problem:
    def __init__(self):
        self.names, self.inequalities, self.equalities = [], [], []

    def variable(self, name):
        index = len(self.names)
        self.names.append(name)
        return Expression({index: F(1)})

    def leq(self, expression, rhs, name):
        self.inequalities.append((expression.terms, fraction(rhs) - expression.constant, name))

    def eq(self, expression, rhs, name):
        self.equalities.append((expression.terms, fraction(rhs) - expression.constant, name))

    def errors(self, point):
        if len(point) != len(self.names):
            return ["Wrong dimension"]
        errors = [f"negative variable {self.names[i]}" for i, value in enumerate(point) if value < 0]
        for rows, equality in ((self.equalities, True), (self.inequalities, False)):
            for terms, rhs, name in rows:
                value = sum((c * point[i] for i, c in terms.items()), F(0))
                if (value != rhs if equality else value > rhs):
                    errors.append(f"{name}: {value} {'!=' if equality else '>'} {rhs}")
        return errors

    def propose(self):
        """Numerical LP followed by exact basis recovery and exact checking."""
        import numpy as np
        from scipy.optimize import linprog

        def arrays(rows):
            matrix, rhs = np.zeros((len(rows), len(self.names))), np.zeros(len(rows))
            for j, (terms, bound, _) in enumerate(rows):
                scale = max([1., abs(float(bound))] + [abs(float(c)) for c in terms.values()])
                for i, value in terms.items():
                    matrix[j, i] = float(value) / scale
                rhs[j] = float(bound) / scale
            return matrix, rhs

        au, bu = arrays(self.inequalities)
        ae, be = arrays(self.equalities)
        result = linprog(np.zeros(len(self.names)), A_ub=au, b_ub=bu, A_eq=ae, b_eq=be,
                         bounds=(0, None), method="highs",
                         options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9})
        if not result.success:
            raise ValueError(f"No numerical proposal: {result.message}")
        candidates = []
        for index, value in enumerate(result.x):
            candidates.append((abs(value), ({index: F(1)}, F(0), f"zero:{index}")))
        for row, residual in zip(self.inequalities, bu - au @ result.x):
            candidates.append((abs(residual), row))
        candidates.sort(key=lambda item: item[0])
        failure = None
        for tolerance in (1e-10, 1e-8, 1e-6):
            rows = self.equalities + [row for slack, row in candidates if slack <= tolerance]
            try:
                point = exact_basis_solution(rows, len(self.names))
            except ValueError as exc:
                failure = str(exc)
                continue
            errors = self.errors(point)
            if not errors:
                return point
            failure = errors[:3]
        raise ValueError(f"Numerical proposal could not be certified exactly: {failure}")


def exact_basis_solution(rows, dimension):
    """Sparse rational Gaussian elimination; floating point selects no pivots."""
    pivots = {}
    for original, bound, _ in rows:
        terms, rhs = dict(original), bound
        for pivot in sorted(pivots):
            factor = terms.get(pivot, F(0))
            if not factor:
                continue
            row, value = pivots[pivot]
            rhs -= factor * value
            for key, coefficient in row.items():
                terms[key] = terms.get(key, F(0)) - factor * coefficient
                if not terms[key]:
                    del terms[key]
        if not terms:
            # An approximately active inequality can be dependent but not
            # exactly tight. It is not a basis row; all inequalities are checked
            # against the final answer regardless of their activity estimate.
            continue
        pivot = min(terms)
        factor = terms[pivot]
        pivots[pivot] = ({key: value / factor for key, value in terms.items()}, rhs / factor)
        if len(pivots) == dimension:
            break
    if len(pivots) != dimension:
        raise ValueError(f"Active constraints have rank {len(pivots)}, expected {dimension}")
    point = [F(0)] * dimension
    for pivot in sorted(pivots, reverse=True):
        terms, rhs = pivots[pivot]
        point[pivot] = rhs - sum((c * point[i] for i, c in terms.items() if i != pivot), F(0))
    return point


def activity_pattern(row):
    return [{key: e[key] for key in ("type", "cs_node", "sync_window_type") if key in e}
            for e in row["activity_timeline"]]


def fixed_pattern_problem(nodes, pattern, capacity, power, consumption, duration):
    """LP of actual activities; interruptions may move between fixed route nodes.

    No maximal-drive rule, provisional state, resource dominance, or sampled
    arrival energy is used here. Driving is continuous. Every service and
    charging event is anchored at its exact input route position.
    """
    b, p, e = map(fraction, (capacity, power, consumption))
    problem = Problem()
    zero = Expression({})
    clocks, soc, driven = [zero] * 5, zero + b, zero
    lookup = {n["name"]: n for n in nodes}
    services, index = [], 0

    def check(tag):
        for resource, limit in zip(clocks, map(fraction, TIME_LIMITS)):
            problem.leq(resource, limit, f"{tag}:clock<={limit}")
        problem.leq(soc, b, f"{tag}:SOC<=capacity")
        problem.leq(soc * -1, 0, f"{tag}:SOC>=0")

    def charging(event, tag):
        name = event["cs_node"]
        if name not in lookup or not lookup[name]["station"]:
            raise ValueError("Charge at an unknown station")
        problem.eq(driven, lookup[name]["position"], f"{tag}:station {name}")
        return problem.variable(f"{tag}:charge_kwh")

    while index < len(pattern):
        event = pattern[index]
        kind, tag = event["type"], str(index)
        if kind == "drive":
            variable = problem.variable(f"{tag}:drive_hours")
            clocks = [clock + variable for clock in clocks]
            driven = driven + variable
            soc = soc + variable * (-fraction(SPEED_KMH) * e)
        elif kind.startswith("service@"):
            name = kind.removeprefix("service@")
            node = lookup[name]
            problem.eq(driven, node["position"], f"{tag}:customer {name}")
            services.append(name)
            for resource in (0, 3, 4):
                clocks[resource] = clocks[resource] + node["service"]
        elif kind in {"break", "rest"}:
            minimum = fraction(MIN_BREAK_HOURS if kind == "break" else MIN_REST_HOURS)
            duration_here = zero + minimum
            following = pattern[index + 1] if index + 1 < len(pattern) else {}
            if following.get("type") == "charge" and following.get("sync_window_type") == kind:
                charge = charging(following, tag)
                extra = problem.variable(f"{tag}:extended_interruption_hours")
                problem.leq(charge + extra * -p, p * minimum, f"{tag}:charge fits interruption")
                duration_here = duration_here + extra
                soc = soc + charge
                index += 1
            clocks[0] = clocks[0] + duration_here
            if kind == "rest":
                clocks[1:] = [zero] * 4
            else:
                clocks[3] = clocks[3] + duration_here
                clocks[2], clocks[4] = zero, zero
        elif kind == "charge":
            if event.get("sync_window_type"):
                raise ValueError("Synchronized charge without an adjacent matching interruption")
            charge = charging(event, tag)
            for resource in (0, 3, 4):
                clocks[resource] = clocks[resource] + charge * (1 / p)
            soc = soc + charge
        else:
            raise ValueError(f"Unknown physical event: {kind}")
        check(tag)
        index += 1
    expected = [n["name"] for n in nodes if n["service"] > 0]
    if services != expected:
        raise ValueError("Physical pattern does not contain every customer service in order")
    problem.eq(driven, nodes[-1]["position"], "destination")
    problem.eq(clocks[0], duration, "attain lower bound")
    return problem


def prepare(row, pattern=None):
    matches = verify_input_hashes(row)
    name = row["instance_id"]
    nodes, legs = exact_route_data(BENCHMARK / name / (name + ".txt"), row["station_spacing_km"])
    bound = stop_bound([0] * 5, row["battery_kwh"], sum(legs, F(0)), sum((n["service"] for n in nodes), F(0)),
                       row["battery_kwh"], row["charging_power_kw"], row["consumption_kwh_per_km"])
    problem = fixed_pattern_problem(nodes, activity_pattern(row) if pattern is None else pattern,
                                    row["battery_kwh"], row["charging_power_kw"], row["consumption_kwh_per_km"], bound.hours)
    return problem, bound, matches


def make_certificate(row):
    if row.get("method") != "partial" or row.get("rest_charge_sync") is not True:
        raise ValueError("This certificate generator is for partial charging with overnight synchronization")
    problem, bound, matches = prepare(row)
    point = problem.propose()
    return dict(version=1, instance_id=row["instance_id"],
                proof_kind="exact_rational_feasible_schedule_attains_stop_bound",
                configuration={key: row[key] for key in ("method", "battery_kwh", "charging_power_kw", "station_spacing_km", "station_placement", "consumption_kwh_per_km", "rest_charge_sync")},
                input_sha256=row["input_sha256"], input_matches=matches, lower_bound=bound.record(),
                activity_pattern=activity_pattern(row),
                variables=[dict(name=name, value=str(value)) for name, value in zip(problem.names, point)],
                equality_count=len(problem.equalities), inequality_count=len(problem.inequalities))


def verify_certificate(certificate):
    if (certificate["version"] != 1 or certificate["configuration"]["rest_charge_sync"] is not True
            or certificate["configuration"].get("method") != "partial"):
        raise ValueError("Certificate uses an unsupported model/version")
    row = dict(certificate["configuration"], instance_id=certificate["instance_id"], input_sha256=certificate["input_sha256"])
    problem, bound, _ = prepare(row, certificate["activity_pattern"])
    if str(bound.hours) != certificate["lower_bound"]["hours"]:
        raise ValueError("Claimed lower bound is not the bound derived from the input")
    if [v["name"] for v in certificate["variables"]] != problem.names:
        raise ValueError("Certificate variables do not match the physical pattern")
    errors = problem.errors([F(v["value"]) for v in certificate["variables"]])
    if errors:
        raise ValueError("Exact certificate check failed: " + "; ".join(errors[:5]))
    return bound.hours


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DESTINATION / "rational_certificates")
    args = parser.parse_args()
    if args.verify:
        for path in sorted(args.output.glob("*.json")):
            certificate = json.loads(path.read_text(encoding="utf-8"))
            duration = verify_certificate(certificate)
            print(path.stem, "EXACTLY VERIFIED", float(duration), flush=True)
        return
    rows = base_results(args.source)
    for row in rows:
        problem, bound, _ = prepare(row)
        if abs(float(bound.hours) - row["total_route_time_hours"]) > 1e-6:
            continue
        certificate = make_certificate(row)
        verify_certificate(certificate)
        write_json(args.output / (row["instance_id"] + ".json"), certificate)
        print(row["instance_id"], "EXACTLY CERTIFIED", float(bound.hours), flush=True)


if __name__ == "__main__":
    main()
