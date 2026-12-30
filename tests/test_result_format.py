"""The public result layout stays readable, lossless and analysis-compatible."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

from experiments.results import format_result, expand_result, normalize_result, read_records, write_pair, merge


class ResultFormatTests(unittest.TestCase):
    def sample(self, **changes):
        return dict(run_id="run", batch_id="batch", instance_id="short_cl1_cu2", method="partial",
                    battery_kwh=500., battery_capacity=500., battery_capacity_kWh=500.,
                    status="ok", feasible=True, total_time=32., num_breaks=3,
                    computation_time=1.2, final_soc_kWh=100.,
                    activity_timeline=[{"type": "charge", "note": 'comma, quote" and\nnewline'}],
                    decision_log=["charge"], provenance={"host": "worker-a"}, **changes)

    def test_order_matches_in_csv_and_json_and_details_stay_last(self):
        with tempfile.TemporaryDirectory() as directory:
            stem = Path(directory) / "results"
            write_pair(stem, [self.sample(future_diagnostic=7)])
            row = json.loads(stem.with_suffix(".json").read_text())[0]
            with stem.with_suffix(".csv").open(newline="", encoding="utf-8") as stream:
                reader = csv.DictReader(stream)
                header, csv_row = reader.fieldnames, next(reader)
            self.assertEqual(header, list(row))
            self.assertEqual(header[-3:], ["solver_details", "activity_timeline", "decision_log"])
            self.assertLess(header.index("battery_kwh"), header.index("machine_id"))
            self.assertLess(header.index("machine_id"), header.index("status"))
            self.assertLess(header.index("total_route_time_hours"), header.index("number_of_breaks"))
            self.assertEqual(row["machine_id"], "worker-a")
            self.assertNotIn("battery_capacity", header)
            self.assertNotIn("total_time", header)
            self.assertEqual(json.loads(csv_row["solver_details"]), row["solver_details"])
            self.assertEqual(json.loads(csv_row["activity_timeline"]), row["activity_timeline"])
            self.assertEqual(row["future_diagnostic"], 7)

    def test_packing_is_lossless_and_repeatable(self):
        original = self.sample()
        formatted = format_result(original)
        self.assertEqual(formatted, format_result(formatted))
        restored = expand_result(formatted)
        for name, value in original.items():
            self.assertEqual(restored[name], value, name)
        self.assertEqual(formatted["number_of_breaks"], 3)
        self.assertEqual(formatted["computation_time_seconds"], 1.2)
        self.assertEqual(normalize_result(formatted)["battery_capacity_kWh"], 500.)
        self.assertEqual(original["battery_capacity"], 500.)  # Caller not mutated.

    def test_conflicting_alias_values_are_preserved_for_audit(self):
        row = self.sample()
        row["battery_capacity"] = 600.
        formatted = format_result(row)
        self.assertEqual(formatted["battery_kwh"], 500.)
        self.assertEqual(formatted["solver_details"]["battery_capacity"], 600.)

    def test_machine_from_manifest_or_provenance_never_from_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            individual = root / "runs/run/result.json"
            individual.parent.mkdir(parents=True)
            row = self.sample()
            row.pop("provenance")
            individual.write_text(json.dumps([row]))
            (root / "manifest.json").write_text(json.dumps({"batch_id": "batch", "host": "saved-worker"}))
            self.assertEqual(read_records(individual)[0]["machine_id"], "saved-worker")
            (root / "manifest.json").write_text(json.dumps({"batch_id": "different", "host": "wrong-worker"}))
            self.assertIsNone(read_records(individual)[0]["machine_id"])
            row["provenance"] = {"host": "original-worker"}
            individual.write_text(json.dumps([row]))
            self.assertEqual(read_records(individual)[0]["machine_id"], "original-worker")

    def test_merge_accepts_old_and_new_layout_and_retains_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "old.json"
            old.write_text(json.dumps([self.sample()]))
            write_pair(root / "new", [self.sample()])
            rows = merge([old, root / "new.json"], root / "merged")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["machine_id"], "worker-a")
            self.assertEqual(rows[0]["solver_details"]["total_time"], 32.)

    def test_old_solver_names_are_distinct_from_exactness(self):
        old = self.sample(labeling_algorithm="functional", solver_used="exact",
                          charging_fallback="exact", solution_class="exact", optimality_proven=True,
                          solver_details={"exact_search_seconds": 1.5})
        row = format_result(old)
        self.assertEqual(row["labeling_algorithm"], "functional")
        self.assertEqual(row["solver_used"], "polyhedral")
        self.assertEqual(row["charging_fallback"], "polyhedral")
        self.assertEqual(row["solver_details"]["polyhedral_search_seconds"], 1.5)
        self.assertEqual(row["solution_class"], "exact")
        self.assertTrue(row["optimality_proven"])
        self.assertEqual(format_result(row), row)

    def test_validation_report_is_not_treated_as_a_solver_record(self):
        with tempfile.TemporaryDirectory() as directory:
            stem = Path(directory) / "validation"
            report = dict(run_id="run", batch_id="batch", method="partial", objective_matches=True, new_hours=32.)
            write_pair(stem, [report])
            row = json.loads(stem.with_suffix(".json").read_text())[0]
            self.assertEqual(row, report)
            self.assertNotIn("solver_details", row)


if __name__ == "__main__":
    unittest.main()
