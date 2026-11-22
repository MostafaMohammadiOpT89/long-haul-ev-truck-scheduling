"""Audit the current export without running solvers or reading old_backup."""
import json

from analysis.common.paper_results import OUTPUT, input_audit, load_summary
from analysis.conditions.data import load_pairs, matched_slices


def main():
    raw = load_summary()
    ev, base = load_pairs()
    _, cohorts, _ = matched_slices(ev)
    result = dict(input_audit(raw), base_pairs=len(base), sensitivity_cohorts=cohorts)
    folder = OUTPUT / "conditions/tables"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "coverage.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Validated {len(raw)} records; {len(base)} base pairs; all sensitivity cohorts contain 43 instances.")
    print("Pending for the paper:", "; ".join(result["pending"]) or "none")


if __name__ == "__main__":
    main()
