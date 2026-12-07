"""Build the current paper figures from the saved benchmark tables and activity log."""
from pathlib import Path
import argparse
import runpy
from shutil import copyfile
import matplotlib as mpl
from analysis.paper_figures.paths import FIGURES

def main():
    mpl.use("Agg")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="New combined batch: refresh tables and build figures in that batch")
    parser.add_argument("--plots-only", action="store_true", help="skip the two TeX illustrations")
    args = parser.parse_args()
    if args.results:
        from experiments.analyse import analyse
        analyse(args.results, plots_only=args.plots_only)
        return
    for section in ("conditions", "charging_policy", "simple_rules"):
        (FIGURES / section).mkdir(parents=True, exist_ok=True)
    for name in ("instance_visualization", *("paper_figures." + module for module in
                 ("base", "charging", "operations", "overnight", "sensitivity", "combined",
                  "savings", "profiles", "premium", "horizon"))):
        with mpl.rc_context():
            runpy.run_module("analysis." + name, run_name="__main__")
    if not args.plots_only:
        runpy.run_module("analysis.paper_figures.diagrams", run_name="__main__")
    for path in Path(__file__).with_name("paper_figures").glob("*.tex"):
        copyfile(path, FIGURES / "conditions" / path.name)

if __name__ == "__main__":
    main()
