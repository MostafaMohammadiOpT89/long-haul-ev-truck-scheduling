"""Paper coverage, charging restrictions, lossless outputs and failure handling."""
import csv
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from common.paths import PAPER_RESULTS
from common.hashing import input_sha256
from define_experiments import build_jobs, FAMILIES
from main_parameter_settings import BASE_SCENARIO
from experiments.schema import Scenario, make_job, validate_job
from experiments.results import merge, write_pair, validate_labeling_clocks
from experiments.execution import execute_one, run_jobs
from experiments.analyse import prepare
from validate_results import key
from policies.labeling.functional.network import Node, Route
from policies.labeling.functional.resources import ResourceFunction
from policies.labeling.functional.labeling_algorithm import Label, LabelingAlgorithm


class WorkflowTests(unittest.TestCase):
    def test_jobs_follow_paper_sections_across_all_instances(self):
        instances = ['short_cl1_cu2', 'short_cl2_cu3_Balanced']
        jobs = build_jobs(instances)
        stages = []
        for job in jobs:
            c = job['configuration']
            if c['method'] == 'full':
                stage = 3  # Section 5.2
            elif c['method'].startswith('heuristic'):
                stage = 4 if c['t_sync_hours'] == 1 else 5  # Section 5.3
            elif not c['rest_charge_sync']:
                stage = 1  # Overnight comparison precedes sensitivities.
            elif c['method'] != 'diesel' and any(c[k] != BASE_SCENARIO[k] for k in
                    ('battery_kwh', 'charging_power_kw', 'station_spacing_km', 'consumption_kwh_per_km')):
                stage = 2
            else:
                stage = 0  # Section 5.1 base performance and operational details.
            stages.append(stage)
        self.assertEqual(stages, [0] * 4 + [1] * 2 + [2] * 20 + [3] * 2 + [4] * 2 + [5] * 14)
        self.assertEqual(jobs, build_jobs(instances, families=tuple(reversed(FAMILIES))))
        self.assertEqual([j['configuration']['battery_kwh'] for j in jobs[6:8]], [300, 300])
        self.assertEqual([j['configuration']['instance_id'] for j in jobs[6:8]], instances)

    def test_selected_comparisons_include_their_reference_runs(self):
        instance = ['short_cl1_cu2']
        jobs = build_jobs(instance, families=['charging_policy'])
        self.assertEqual([j['configuration']['method'] for j in jobs], ['partial', 'full'])
        jobs = build_jobs(instance, families=['overnight'])
        self.assertEqual([j['configuration']['method'] for j in jobs], ['diesel', 'partial', 'partial'])
        self.assertFalse(jobs[-1]['configuration']['rest_charge_sync'])
        self.assertEqual(len(build_jobs(instance, families=['base', 'overnight', 'charging_policy', 'heuristic'])), 5)

    def test_input_fingerprints_are_portable_but_detect_data_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            windows, linux = Path(tmp) / 'windows.txt', Path(tmp) / 'linux.txt'
            windows.write_bytes(b'node,distance\r\n1,60\r\n')
            linux.write_bytes(b'node,distance\n1,60\n')
            self.assertEqual(input_sha256(windows), input_sha256(linux))
            linux.write_bytes(b'node,distance\n1,61\n')
            self.assertNotEqual(input_sha256(windows), input_sha256(linux))

    def test_plan_matches_all_published_runs_and_input_hashes(self):
        jobs = build_jobs()
        rows = json.loads(PAPER_RESULTS.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), len(jobs))
        self.assertEqual({key(j["configuration"]) for j in jobs}, {key(r) for r in rows})
        self.assertEqual({j["run_id"]: j["input_sha256"] for j in jobs},
                         {r["run_id"]: r["input_sha256"] for r in rows})
        self.assertTrue(all(not Path(p).is_absolute() and '\\' not in p for j in jobs for p in j['input_sha256']))

    def test_version_3_plan_preserves_run_ids_after_algorithm_rename(self):
        from experiments.schema import load_plan

        jobs = [make_job("short_cl1_cu2", method="full"),
                make_job("short_cl1_cu2", labeling_algorithm="polyhedral")]
        plan = json.dumps(dict(schema_version=3, jobs=jobs)).replace('"polyhedral"', '"exact"')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(plan, encoding="utf-8")
            self.assertEqual(load_plan(path)["jobs"], jobs)

    def test_parameter_validation_and_hash_tampering(self):
        with self.assertRaises(ValueError):
            make_job('short_cl1_cu2', Scenario().with_changes(battery_kwh=-1))
        with self.assertRaises(ValueError):
            make_job('short_cl2_cu2_Balanced')
        job = make_job('short_cl1_cu2')
        job['configuration']['battery_kwh'] = 750
        with self.assertRaises(ValueError):
            validate_job(job)

    def test_csv_and_json_preserve_details_and_merge_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = dict(batch_id='a', run_id='same', activity_timeline=[{'type': 'charge', 'note': 'comma, newline\nquote"'}], decision_log=['a', 'b'])
            write_pair(root / 'a/results', [row])
            with (root / 'a/results.csv').open(newline='', encoding='utf-8') as stream:
                csv_row = next(csv.DictReader(stream))
            self.assertEqual(json.loads(csv_row['activity_timeline']), row['activity_timeline'])
            write_pair(root / 'b/results', [dict(row, batch_id='b')])
            merged = merge([root / 'a', root / 'a', root / 'b'], root / 'merged')
            self.assertEqual(len(merged), 2)
            write_pair(root / 'conflict/results', [dict(row, decision_log=['changed'])])
            with self.assertRaises(ValueError):
                merge([root / 'a', root / 'conflict'], root / 'invalid')

    def test_worker_records_error_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = make_job('short_cl1_cu2')
            with patch('experiments.execution.subprocess.run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='failure')):
                row = execute_one(job, Path(tmp) / 'error', 'error', 1)
                self.assertEqual(row['status'], 'error')
                self.assertIn('failure', row['error'])
            with patch('experiments.execution.subprocess.run', side_effect=subprocess.TimeoutExpired('solver', 1)):
                row = execute_one(job, Path(tmp) / 'timeout', 'timeout', 1)
                self.assertEqual(row['status'], 'timeout')
                self.assertTrue(row['timed_out'])

    def test_batches_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'existing').mkdir()
            with self.assertRaises(FileExistsError):
                run_jobs([make_job('short_cl1_cu2')], batch_name='existing', output_root=tmp)

    def test_partial_analysis_is_explicitly_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = dict(make_job('short_cl1_cu2')['configuration'], status='ok', feasible=True, schedule_valid=True)
            write_pair(Path(tmp) / 'results', [row])
            with self.assertRaisesRegex(ValueError, 'Missing/invalid: 945'):
                prepare(tmp)
            self.assertFalse(json.loads((Path(tmp) / 'analysis/coverage.json').read_text())['ready'])


class ChargingRestrictionTests(unittest.TestCase):
    def test_independent_replay_rejects_missing_break(self):
        with self.assertRaisesRegex(ValueError, "Hours-of-service"):
            validate_labeling_clocks([dict(type="drive", start_time=0., end_time=5., duration_minutes=300.)])

    def charge(self, policy, rest_sync, at_rest):
        solver = LabelingAlgorithm(Route((Node("cs", True), Node("destination")), (2.,)),
                        500, 350, 1.49, policy=policy, rest_sync=rest_sync)
        clocks = (12, 0, 0, 0 if at_rest else 4.75, 0)
        label = Label(0, "original", 0, 100, 100, tuple(ResourceFunction(x) for x in clocks),
                      sync_kind="rest" if at_rest else "break")
        solver.expand(label)
        return solver.queue[0][2].parent

    def test_full_charge_accounts_only_uncovered_time(self):
        label = self.charge("full", True, False)
        self.assertEqual((label.lower, label.upper), (500, 500))
        self.assertAlmostEqual(label.resources[0].value(500, 1 / 350), 12 + 400 / 350 - .75)
        self.assertAlmostEqual(label.resources[3].value(500, 1 / 350), 4.75 + 400 / 350 - .75)
        self.assertEqual(label.action[1].context, "break")

    def test_partial_charge_can_end_before_full(self):
        label = self.charge("partial", True, False)
        self.assertAlmostEqual(label.resources[0].value(label.lower, 1 / 350), 12)
        self.assertAlmostEqual(label.lower, 100 + 350 * .75)

    def test_overnight_disabled_does_not_fall_back_to_break(self):
        for policy in ("partial", "full"):
            label = self.charge(policy, False, True)
            self.assertAlmostEqual(label.resources[0].value(500, 1 / 350), 12 + 400 / 350)
            self.assertAlmostEqual(label.resources[3].value(500, 1 / 350), 400 / 350)
            self.assertIsNone(label.action[1].context)
            enabled = self.charge(policy, True, True)
            self.assertAlmostEqual(enabled.resources[0].value(500, 1 / 350), 12)
            self.assertEqual(enabled.action[1].context, "rest")

    def test_diesel_never_generates_charging_intervals(self):
        from experiments.worker import solve
        job = make_job("short_cl1_cu2", method="diesel")
        with patch("policies.labeling.functional.resource_extensions.charge_interval",
                   side_effect=AssertionError("Charging a diesel vehicle")):
            result = solve(job)
        self.assertTrue(result["schedule_valid"])
        self.assertFalse(any(e["type"] == "charge" for e in result["activity_timeline"]))


if __name__ == '__main__':
    unittest.main()
