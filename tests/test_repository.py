"""Benchmark integrity and coverage of the published experiments."""
import csv
from pathlib import Path
import tempfile
import unittest

from common.paths import ROOT, BENCHMARK
from common.hashing import input_sha256
from define_experiments import build_jobs
from experiments.schema import paper_instances, validate_job
from instances.materialize import materialize


class RepositoryTests(unittest.TestCase):
    def test_catalog_checksums_and_complete_datasets(self):
        with (ROOT / "instances/catalog.csv").open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        for dataset in ("benchmark_v1",):
            subset = [r for r in rows if r["dataset"] == dataset]
            self.assertEqual(len(subset), 217)
            self.assertEqual({r["instance_id"] for r in subset if r["instance_id"]}, set(paper_instances()))
            for row in subset:
                self.assertEqual(input_sha256(ROOT / row["path"]), row["sha256"], row["path"])

    def test_benchmark_dataset_can_be_reconstructed(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "dataset"
            self.assertEqual(materialize("benchmark_v1", destination), 217)
            name = "short_cl1_cu2"
            self.assertEqual((destination / name / (name + "_DistanceMatrix.csv")).read_bytes(),
                                (BENCHMARK / name / (name + "_DistanceMatrix.csv")).read_bytes())

    def test_full_and_partial_share_functional_labeling(self):
        jobs = build_jobs(["short_cl1_cu2"], families=["charging_policy"])
        self.assertEqual([(j["configuration"]["method"], j["configuration"]["labeling_algorithm"])
                          for j in jobs], [("partial", "functional"), ("full", "functional")])

    def test_paper_plan_has_unique_valid_jobs(self):
        jobs = build_jobs()
        self.assertEqual(len(jobs), 946)
        self.assertEqual(len({j['run_id'] for j in jobs}), 946)
        for job in jobs:
            validate_job(job)

    def test_station_section_bounds_for_paper_jobs(self):
        from analysis.check_conditions import paper_configuration_conditions

        cases = paper_configuration_conditions()
        self.assertEqual(len(cases), 473)
        self.assertEqual([c["run_id"] for c in cases if not c["condition_met"]], [])


if __name__ == "__main__":
    unittest.main()
