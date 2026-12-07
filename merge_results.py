"""Combine batches or individual result.json files without discarding attempts."""
import argparse
from pathlib import Path
from experiments.results import merge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New destination folder")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new destination; include an old merged batch among the sources to extend it")
    rows = merge(args.sources, args.output)
    print(f"Merged {len(rows)} run attempts into {args.output}")


if __name__ == "__main__":
    main()
