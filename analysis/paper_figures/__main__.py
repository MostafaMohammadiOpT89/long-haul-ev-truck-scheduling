"""Draw the 15 empirical panels using the validated tables and schedules."""
import runpy

import matplotlib as mpl

from analysis.paper_figures.paths import FIGURES


def main():
    mpl.use("Agg")
    for section in ("conditions", "charging_policy", "simple_rules"):
        (FIGURES / section).mkdir(parents=True, exist_ok=True)
    modules = ("base", "charging", "operations", "overnight", "sensitivity",
               "savings", "profiles", "premium", "horizon")
    with mpl.rc_context():
        runpy.run_module("analysis.instance_visualization", run_name="__main__")
    for module in modules:
        with mpl.rc_context():
            runpy.run_module("analysis.paper_figures." + module, run_name="__main__")


if __name__ == "__main__":
    main()
