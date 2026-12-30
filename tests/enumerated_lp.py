"""Independent exhaustive LP oracle for small routes needing no daily rest.

Enumerate every possible number/order of breaks on each leg, then optimize all
break positions and charging quantities in a whole-route LP. No labels, convex
hulls, dominance tests or production lower bounds are used. An independently
validated upper bound limits the number of breaks. Restricted to positive legs
and an interruption budget shorter than a daily rest, which excludes daily rests by cost.
This deliberately small oracle is a development check, not a production runner.
"""
import itertools
import math

import numpy as np
from scipy.optimize import linprog

from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS


def compositions(total, count):
    if count == 1:
        yield (total,)
    else:
        for value in range(total + 1):
            for rest in compositions(total - value, count - 1):
                yield (value, *rest)


def solve(route, capacity, power, consumption, upper_bound):
    base = sum(route.driving) + sum(n.service for n in route.nodes[1:])
    budget = upper_bound - base
    if budget >= MIN_REST_HOURS - 1e-7 or min(route.driving) <= 0:
        raise ValueError("Oracle needs positive legs and an interruption budget shorter than a daily rest")
    maximum = max(0, math.floor((budget + 1e-7) / MIN_BREAK_HOURS))
    station_indices = [i for i, node in enumerate(route.nodes) if node.station]
    best, solved = math.inf, 0
    for count in range(maximum + 1):
        for pattern in compositions(count, len(route.driving)):
            contexts = [(None, "break") if i > 0 and pattern[i - 1] else (None,) for i in station_indices]
            for context_values in itertools.product(*contexts):
                context = dict(zip(station_indices, context_values))
                drive_count = len(route.driving) + count
                variables = drive_count + 2 * len(station_indices)
                charge_index = {i: drive_count + 2 * j for j, i in enumerate(station_indices)}
                bounds = [(0., duration) for duration, k in zip(route.driving, pattern) for _ in range(k + 1)]
                bounds += [(0., capacity), (0., max(0., budget))] * len(station_indices)
                clocks = np.zeros((5, variables + 1))
                soc = np.zeros(variables + 1)
                soc[-1] = capacity
                inequalities, rhs, equalities, equal_rhs = [], [], [], []

                def leq(expression, bound):
                    inequalities.append(expression[:-1].copy())
                    rhs.append(bound - expression[-1])

                def check():
                    for expression, limit in zip(clocks, TIME_LIMITS):
                        leq(expression, limit)
                    leq(soc, capacity)
                    leq(-soc, 0.)

                variable = 0
                for leg, (duration, breaks) in enumerate(zip(route.driving, pattern)):
                    if leg in charge_index:
                        energy, extra = charge_index[leg], charge_index[leg] + 1
                        charging = np.zeros(variables + 1)
                        charging[energy], charging[extra] = 1 / power, -1
                        leq(charging, MIN_BREAK_HOURS if context[leg] else 0.)
                        soc[energy] += 1
                        clocks[[0, 3, 4], extra] += 1
                        if context[leg]:
                            clocks[4] = 0.
                        check()
                    leg_sum = np.zeros(variables)
                    for segment in range(breaks + 1):
                        leg_sum[variable] = 1.
                        clocks[:, variable] += 1.
                        soc[variable] -= SPEED_KMH * consumption
                        if segment == breaks and context.get(leg + 1):
                            bounds[variable] = (0., 0.)  # break at the station
                        check()
                        variable += 1
                        if segment < breaks:
                            clocks[0, -1] += MIN_BREAK_HOURS
                            clocks[3, -1] += MIN_BREAK_HOURS
                            clocks[[2, 4]] = 0.
                            check()
                    equalities.append(leg_sum)
                    equal_rhs.append(duration)
                    clocks[[0, 3, 4], -1] += route.nodes[leg + 1].service
                    check()
                result = linprog(clocks[0, :-1], A_ub=inequalities, b_ub=rhs,
                                 A_eq=equalities, b_eq=equal_rhs, bounds=bounds, method="highs")
                solved += 1
                if result.success:
                    best = min(best, float(result.fun + clocks[0, -1]))
    return best, solved
