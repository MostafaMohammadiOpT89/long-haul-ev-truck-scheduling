"""Small convex polytopes with predecessor witnesses (no grid or sampling).

Every polytope belongs to one discrete activity history. Convexification is never
used across different histories. Intersections interpolate predecessor weights,
so even a new vertex in the middle of an edge can be reconstructed exactly.
"""
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy.spatial import ConvexHull, QhullError

GEOMETRY_TOL = 1e-10


@dataclass
class Polytope:
    points: np.ndarray
    weights: np.ndarray
    scales: np.ndarray
    statistics: dict | None = None

    @classmethod
    def from_parent(cls, points, scales, statistics=None):
        points = np.asarray(points, dtype=float)
        return cls(points.copy(), np.eye(len(points)), np.asarray(scales, dtype=float), statistics)

    def hull(self):
        """Return hull vertices and an edge superset in intrinsic coordinates.

        Triangulated facets can introduce diagonals; they are harmless for
        clipping. All actual edges are included. If Qhull fails, keep every
        point and every pair: a redundant but exact V-representation fallback.
        """
        p = self.points / self.scales
        if len(p) == 1:
            return np.array([0]), []
        _, singular, basis = np.linalg.svd(p - p[0], full_matrices=False)
        rank = int(np.count_nonzero(singular > GEOMETRY_TOL))
        if rank == 0:
            return np.array([0]), []
        intrinsic = (p - p[0]) @ basis[:rank].T
        if rank == 1:
            ends = np.array([np.argmin(intrinsic[:, 0]), np.argmax(intrinsic[:, 0])])
            return ends, [tuple(ends)]
        # An invertible rescaling of the retained affine span avoids precision
        # failures on long, thin faces. Keep the actual points and witnesses:
        # no random joggling, relaxed facets, or additional dimension removal.
        try:
            hull = ConvexHull(intrinsic / singular[:rank])
        except QhullError:
            # No point is removed or moved. Every true hull edge is among all
            # pairs; extra diagonal intersections lie inside the same hull.
            # Thus clipping remains exact, even without a minimal vertex set.
            if self.statistics is not None:
                self.statistics['convex_hull_fallbacks'] = self.statistics.get('convex_hull_fallbacks', 0) + 1
                self.statistics['maximum_hull_fallback_points'] = max(
                    self.statistics.get('maximum_hull_fallback_points', 0), len(p))
            return np.arange(len(p)), combinations(range(len(p)), 2)
        edges = {tuple(sorted(pair)) for facet in hull.simplices for pair in combinations(facet, 2)}
        return hull.vertices, edges

    def reduce(self):
        if len(self.points) > 1:
            indices, _ = self.hull()
            self.points, self.weights = self.points[indices], self.weights[indices]
        return self

    def clip(self, coefficients, rhs, tolerance=1e-9):
        """Intersect with a closed halfspace, retaining its full intersection."""
        coefficients = np.asarray(coefficients, dtype=float)
        signed = self.points @ coefficients - rhs
        if np.max(signed) <= tolerance:
            return self
        if np.min(signed) > tolerance:
            return None
        _, edges = self.hull()
        inside = np.flatnonzero(signed <= tolerance)
        points = [self.points[i] for i in inside]
        weights = [self.weights[i] for i in inside]
        for i, j in edges:
            if (signed[i] < -tolerance and signed[j] > tolerance) or (signed[j] < -tolerance and signed[i] > tolerance):
                fraction = signed[i] / (signed[i] - signed[j])
                points.append(self.points[i] + fraction * (self.points[j] - self.points[i]))
                weights.append(self.weights[i] + fraction * (self.weights[j] - self.weights[i]))
        if not points:
            return None
        self.points, self.weights = np.asarray(points), np.asarray(weights)
        return self.reduce()

    def coordinate(self, index, upper=None, lower=None):
        vector = np.zeros(self.points.shape[1])
        vector[index] = 1
        if upper is not None and self.clip(vector, upper) is None:
            return None
        if lower is not None and self.clip(-vector, -lower) is None:
            return None
        return self

    def extrude(self, lower, upper, scale=1.0):
        """Append a variable between affine bounds evaluated at each vertex."""
        n = len(self.points)
        lo, hi = np.broadcast_to(lower, (n,)), np.broadcast_to(upper, (n,))
        points = np.concatenate((np.column_stack((self.points, lo)), np.column_stack((self.points, hi))))
        self.points = points
        self.weights = np.concatenate((self.weights, self.weights))
        self.scales = np.append(self.scales, scale)
        return self.reduce()

    def project(self, matrix, offset=None, scales=None):
        self.points = self.points @ np.asarray(matrix).T
        if offset is not None:
            self.points += offset
        if scales is not None:
            self.scales = np.asarray(scales)
        return self.reduce()
