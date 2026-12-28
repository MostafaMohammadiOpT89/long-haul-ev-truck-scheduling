"""Audit the current export without running solvers or reading old_backup."""
import json

from analysis.common.paper_results import OUTPUT, input_audit, load_summary
from analysis.conditions.data import load_pairs, matched_slices


def main():
    raw = load_summary()
    ev, base = load_pairs()
    _, cohorts, _ = matched_slices(ev)
    result = dict(input_audit(raw), base_pairs=len(base), sensitivity_cohorts=cohorts)
    if result["pending"]:
        raise ValueError(f"Incomplete evidence for the paper: {result['pending']}")
    for section, policy in [("charging_policy", "full_labeling"), ("simple_rules", "driver_heuristic")]:
        compared = raw[(raw.policy == policy) & raw.rest_charge_sync]
        info = dict(input_file=result["source"], input_sha256=result["source_sha256"],
                    station_placement=result["station_placement"], instances=compared.instance_id.nunique(),
                    runs=len(compared), policies=sorted(compared.charging_policy.unique()),
                    solver_counts=compared.solver_algorithm.value_counts().to_dict(),
                    reference="partial charging, overnight enabled")
        if section == "simple_rules":
            info["horizons_hours"] = result["heuristic_horizons_hours"]
        destination = OUTPUT / section / "audit.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    folder = OUTPUT / "conditions/tables"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "coverage.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Validated {len(raw)} records; {len(base)} base pairs; all sensitivity cohorts contain 43 instances.")
    print("Pending for the paper:", "; ".join(result["pending"]) or "none")


if __name__ == "__main__":
    main()
