"""Check the station-section bounds for every applicable paper configuration."""
from fractions import Fraction as F

from common.paths import BENCHMARK
from common.route import load_stops
from main_parameter_settings import SPEED_KMH, TIME_LIMITS as LIMITS
from policies.labeling.functional.network import load_route


def fraction(value):
    return value if isinstance(value, F) else F(str(value))


def exact_route_data(instance_path, spacing):
    """Use the same station positions as the policies, retaining exact CSV decimals."""
    stops = load_stops(instance_path, spacing, number=F)
    nodes, driving, position = [], [], F(0)
    for i, stop in enumerate(stops):
        if i:
            duration = stop["dist_from_prev"] / fraction(SPEED_KMH)
            driving.append(duration)
            position += duration
        nodes.append(dict(name=stop["name"], station=stop["kind"] == "cs",
                          service=stop["service"], position=position))
    return nodes, driving


def station_gaps(nodes):
    """Exact sufficient conditions for moving post-rest breaks to a station."""
    previous, service, gaps = None, F(0), []
    for node in nodes:
        if not node["station"]:
            service += node["service"]
            continue
        if previous is not None:
            d = node["position"] - previous["position"]
            gaps.append(dict(start=previous["name"], end=node["name"], driving=str(d),
                             work=str(d + service), sufficient=d <= fraction(LIMITS.driving_since_break)
                             and d + service <= fraction(LIMITS.elapsed_since_break)))
        previous, service = node, F(0)
    return gaps


def paper_configuration_conditions():
    """Check input conditions only; never start or stage a solver job."""
    from define_experiments import build_jobs
    cache, answer = {}, []
    for job in build_jobs():
        config = job["configuration"]
        if config["method"] != "partial" or not config["rest_charge_sync"]:
            continue
        name, spacing = config["instance_id"], config["station_spacing_km"]
        if (name, spacing) not in cache:
            path = BENCHMARK / name / (name + ".txt")
            nodes, legs = exact_route_data(path, spacing)
            numeric = load_route(path, spacing)
            if ([n["name"] for n in nodes] != [n.name for n in numeric.nodes]
                    or any(abs(float(a) - b) > 1e-10 for a, b in zip(legs, numeric.driving))):
                raise ValueError("Exact decimal and production route generation disagree")
            cache[name, spacing] = station_gaps(nodes)
        gaps = cache[name, spacing]
        answer.append(dict(run_id=job["run_id"], configuration=config,
                           condition_met=all(g["sufficient"] for g in gaps), numeric_route_matches=True,
                           max_gap_driving=str(max((F(g["driving"]) for g in gaps), default=F(0))),
                           max_gap_work=str(max((F(g["work"]) for g in gaps), default=F(0)))))
    return answer


if __name__ == "__main__":
    cases = paper_configuration_conditions()
    failures = [c["run_id"] for c in cases if not c["condition_met"]]
    print(f"{len(cases) - len(failures)}/{len(cases)} partial-charging configurations satisfy both bounds.")
    if failures:
        raise SystemExit("Outside the sufficient conditions: " + ", ".join(failures))
