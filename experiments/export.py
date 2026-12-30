"""Regenerate the lossless CSV/JSON pair from a combined JSON result file."""
import argparse
from pathlib import Path
from experiments.results import read_records, write_pair


def export_results(run_dir):
    folder = Path(run_dir)
    write_pair(folder / "results", read_records(folder))
    for path in sorted((folder / "runs").glob("*/result.json")):
        write_pair(path.with_suffix(""), read_records(path))
    return folder / "results.csv"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    print(export_results(parser.parse_args().run_dir))
