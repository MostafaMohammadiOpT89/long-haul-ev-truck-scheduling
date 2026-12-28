"""Local elimination of one obsolete resource by intersecting its bounds.

Each row a is a tuple of integer coefficients. The corresponding limit b
means a[0]*time + ... + a[5]*energy <= b. Energy is in charging hours.
Only the temporary seventh coordinate is used inside an extension.
"""
from dataclasses import dataclass
from math import gcd, inf
from functools import lru_cache

from policies.labeling.functional.resources import EPS

T, DR, DB, ER, EB, SOC, TEMP = range(7)
UNIT = tuple(tuple(int(i == j) for j in range(7)) for i in range(7))


@lru_cache(maxsize=8192)
def negative(row):
    return tuple(-v for v in row)


@lru_cache(maxsize=16384)
def combine(a, i, b, j):
    """Return i*a + j*b."""
    return tuple(i*x + j*y for x, y in zip(a, b))


def value(row, state):
    return sum(c*v for c, v in zip(row, state) if c)


class Empty(Exception):
    """The lower and upper bounds are inconsistent."""


@dataclass(slots=True)
class Removed:
    """One scalar interval, conditional on the surviving coordinates."""
    index: int
    lower: list
    upper: list

    def recover(self, state):
        # Rows here have zero in the eliminated column. Reversing the
        # elimination order ensures all their other arguments are known.
        lo = max(((b-value(a, state))/k for k, a, b in self.lower), default=-inf)
        hi = min(((b-value(a, state))/k for k, a, b in self.upper), default=inf)
        if lo > hi + 10*EPS:
            raise ArithmeticError(f"Inconsistent traceback bounds {lo}, {hi}")
        state[self.index] = lo if lo != -inf else min(0., hi)


class Bounds(dict):
    """Keep the strongest of parallel bounds. Comparisons use hours throughout."""
    def limit(self, a, b):
        b = float(b)
        scale = gcd(*a)
        if not scale:
            if b < -EPS:
                raise Empty
            return
        if scale != 1:
            a = tuple(c//scale for c in a)
            b /= scale
        if b >= self.get(a, inf):
            return
        if b + self.get(negative(a), inf) < -EPS:
            raise Empty
        self[a] = b

    def window(self, k, lo, hi):
        self.limit(UNIT[k], hi)
        self.limit(negative(UNIT[k]), -lo)

    def simplify(self):
        """Substitute explicit equalities, keeping each defining equality.

        For example, whenever time equals SOC plus a constant, there is
        no need to retain other inequalities involving both quantities.
        An exact coincidence is required. A narrow interval is not fixed.
        """
        definitions = {}
        for k in (EB, DB, ER, DR, SOC, TEMP, T):
            found = next((a for a, b in self.items()
                          if a[k] == 1 and self.get(negative(a)) == -b), None)
            if found is None:
                continue
            rhs = self.pop(found)
            self.pop(negative(found))
            definitions[found] = rhs
            definitions[negative(found)] = -rhs
            for row in list(self):
                if row[k]:
                    b = self.pop(row)
                    self.limit(combine(row, 1, found, -row[k]), b-row[k]*rhs)
        # A row is redundant if even the largest value over the independent
        # coordinate bounds satisfies it. Never test a simple bound against itself.
        if len(self) > 4:
            for a in list(self):
                if sum(bool(c) for c in a) < 2:
                    continue
                worst = sum(abs(c)*self.get(UNIT[i] if c > 0 else negative(UNIT[i]), inf)
                            for i, c in enumerate(a) if c)
                if worst <= self[a]:
                    del self[a]
        self.update(definitions)

    def remove(self, k):
        """Keep precisely those states for which max(lower) <= min(upper).

        An equality fixes the omitted value. In this case comparing that
        bound alone with all other bounds is sufficient.
        """
        lower, upper = [], []
        fixed = None
        for a in list(self):
            c = a[k]
            if not c:
                continue
            b = self.pop(a)
            rest = a[:k]+(0,)+a[k+1:]
            row = c, rest, b
            (upper if c > 0 else lower).append(row)
            if self.get(negative(a), inf) == -b:
                fixed = row
        if fixed is None:
            for l, a, b in lower:
                for u, p, q in upper:
                    self.limit(combine(a, u, p, -l), u*b-l*q)
        else:
            c, a, b = fixed
            for k2, p, q in (*lower, *upper):
                self.limit(combine(p, abs(c), a, -k2 if c > 0 else k2),
                           abs(c)*q - (k2 if c > 0 else -k2)*b)
        if len(self) > 25 and fixed is None:
            self.simplify()
        return Removed(k, lower, upper)

    def replace(self, old, new):
        """Substitute the new coordinate for the old one."""
        for row in list(self):
            if row[old]:
                rhs = self.pop(row)
                a = list(row)
                a[new] += a[old]
                a[old] = 0
                self.limit(tuple(a), rhs)

    def advance(self, changes):
        """Translate resource values by fixed amounts."""
        for a in self:
            self[a] += value(a, changes)

    def earliest(self, trace=False):
        """Leave time until last. Its lower endpoint gives the earliest finish."""
        rows, removed = Bounds(self), []
        # A previously reset clock is usually linked by equality. Eliminate
        # those clocks first so there are few pairs of bounds to compare.
        for k in (EB, DB, ER, DR, SOC):
            back = rows.remove(k)
            if trace:
                removed.append(back)
        start = -rows[negative(UNIT[T])]
        if not trace:
            return start
        point = [start, 0., 0., 0., 0., 0., 0.]
        for back in reversed(removed):
            back.recover(point)
        return point
