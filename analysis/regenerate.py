"""Rebuild the paper tables and plots from the included results or a new batch."""
import argparse
from pathlib import Path

from common.paths import PAPER_RESULTS
from experiments.analyse import analyse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=PAPER_RESULTS, help="Results JSON file or batch directory")
    parser.add_argument("--tables-only", action="store_true", help="Skip drawing figures")
    args = parser.parse_args()
    analyse(args.results, tables_only=args.tables_only)


if __name__ == "__main__":
    main()
