"""Charging-step research checks; these do not certify the full solver."""
import json
from pathlib import Path
import pytest

from analysis.methodology.exact_charging import charging_regions


@pytest.mark.parametrize("context", [None, "break", "rest"])
def test_regions_agree_with_scalar_charging_including_saturation(context):
    rho, capacity = .01, 500.0
    a = [5, 1 if context != "rest" else 0, 0, 2 if context != "rest" else 0, 1 if context is None else 0]
    beta = [rho, rho if context != "rest" else 0, 0, rho if context != "rest" else 0, 0]
    regions = charging_regions(a, beta, 100, 490, capacity, rho, context)
    h = {None: 0, "break": .75, "rest": 11}[context]
    for x in (100, 155.25, 299.9, 425, 490):
        for y in (100, 175, 250, 375, 499.99, 500):
            feasible_domain = y >= min(x + h / rho, capacity)
            matches = [p for p in regions if (interval := p.incoming_interval(y)) is not None
                       and interval[0] - 1e-8 <= x <= interval[1] + 1e-8]
            extra = max(0, rho * (y - x) - h)
            t, dr, db, er, eb = [c + slope * x for c, slope in zip(a, beta)]
            expected = [t + extra, dr, db, 0 if context == "rest" else er + extra,
                        0 if context else eb + extra]
            feasible_domain &= all(v <= limit + 1e-8 for v, limit in zip(expected, (168, 9, 4.5, 13, 6)))
            assert bool(matches) == feasible_domain
            for region in matches:
                assert [f.value(x, y) for f in region.resources] == pytest.approx(expected)


def test_continuous_region_retains_an_interior_choice_missed_by_three_samples():
    data = json.loads((Path(__file__).parent / "fixtures/functional_charging_gap.json").read_text())
    lo, hi, rho = data["lower_soc_kwh"], data["upper_soc_kwh"], data["rho_hours_per_kwh"]
    slopes = data["slopes"]
    intercepts = [c["affine_intercept"] if beta else c["constant"]
                  for c, beta in zip(data["incoming_resources"], slopes)]
    region = charging_regions(intercepts, slopes, lo, hi, 500, rho)[0]
    y, target = 300, lo + .25 * (hi - lo)
    # Synthetic downstream caps isolate an interior band. This is a local
    # completeness check, not a claim about an actual route continuation.
    bounds = {1: region.resources[1].value(target, y) + rho * .1,
              4: region.resources[4].value(target, y) + rho * .1}
    interval = region.incoming_interval(y, bounds)
    assert interval == pytest.approx((target - .1, target + .1))
    assert all(not (interval[0] <= x <= interval[1]) for x in (lo, (lo + hi) / 2, hi))
