"""Full charging derived from the partial solver, without CS service overhead.

The shared network restricts both battery endpoints to full after every charge.
Sharing the other REFs prevents drift between the two methods.
"""
from policies.labeling.partial_recharge.single_scenario_runner import main as shared_main
from policies.labeling.partial_recharge.single_scenario_runner import run_labeling_one as shared_run


def run_labeling_one(**kwargs):
    return shared_run(**kwargs, charging_policy="full")


if __name__ == "__main__":
    raise SystemExit(shared_main(default_policy="full"))
