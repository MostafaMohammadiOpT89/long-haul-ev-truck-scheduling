"""Guard current-export pairing, scales, and exclusion of unsupported figures."""
import json
import re
import unittest
import zipfile
from io import BytesIO
from copy import deepcopy
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analysis.common.paper_results import ROOT, OUTPUT, SOURCE, MEMBERS, BASE, CONFIGURATION_KEY, load_summary
from analysis.common.merge_results import assert_same_rerun
from analysis.conditions.data import PARAMETERS, load_pairs, matched_slices
from analysis.conditions.plot_helpers import class_statistics, draw_base
from analysis.conditions.run import draw_sensitivity, shared_limit
from analysis.charging_policy.run import base_pairs
from analysis.charging_policy.run import load_schedules, checked_details
from analysis.common.schedules import load_details, durations, reconstruct_charges
from analysis.conditions.operations import analyze, charging_summary, select_examples
from analysis.conditions.overnight import paired_results as overnight_pairs
from analysis.simple_rules.run import matched_results, sweep_policies


class ConditionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ev, cls.base = load_pairs()
        cls.frames, cls.cohorts, _ = matched_slices(ev)
        cls.stats = class_statistics(cls.frames)

    def test_four_panels_use_identical_scales_without_clipping(self):
        ymax = shared_limit(self.stats)
        fig, axes = plt.subplots(2, 2)
        try:
            for index, (ax, parameter) in enumerate(zip(axes.flat, PARAMETERS)):
                draw_sensitivity(ax, parameter, self.stats, self.cohorts[parameter], index, ymax)
                self.assertEqual(ax.get_ylim(), (0, ymax))
                np.testing.assert_array_equal(ax.get_yticks(), axes.flat[0].get_yticks())
                self.assertTrue(self.stats.q75.le(ymax).all())
                self.assertTrue(self.stats.mean_gap_pct.le(ymax).all())
            future = self.stats.copy()
            future.loc[future.index[0], "q75"] = 18.2
            self.assertGreater(shared_limit(future), 18.2)
        finally:
            plt.close(fig)

    def test_base_plots_fit_new_peaks_and_their_labels(self):
        for field in ["gap_pct", "gap_minutes"]:
            fig, ax = plt.subplots(figsize=(4.25, 3.5))
            try:
                draw_base(ax, self.base, field)
                self.assertGreater(ax.get_ylim()[1], self.base[field].max())
                fig.canvas.draw()
                label = ax.texts[-1].get_window_extent(fig.canvas.get_renderer())
                self.assertGreaterEqual(label.x0, 0)
                self.assertLessEqual(label.x1, fig.bbox.width)
            finally:
                plt.close(fig)

    def test_all_settings_use_the_full_paper_cohort(self):
        members = set(MEMBERS.read_text().splitlines())
        self.assertEqual(set(self.base.instance_id), members)
        self.assertEqual(BASE, (500., 350., 60., 1.49))
        expected = [{300., 500., 750., 1000.}, {350., 500., 1000.}, {40., 60., 80., 100.}, {1.12, 1.49, 2.08}]
        for parameter, levels in zip(PARAMETERS, expected):
            frame = self.frames[parameter]
            self.assertEqual(set(frame[parameter]), levels)
            for _, group in frame.groupby(parameter):
                self.assertEqual(set(group.instance_id), members)
                self.assertEqual(len(group), 43)

    def test_pairing_and_percent_denominators_match_raw_values(self):
        raw = pd.read_csv(SOURCE)
        wide = raw[raw.paper_cohort.eq("base_case")].pivot(
            index="instance_id", columns="policy_label", values="total_route_time_hours")
        pairs = base_pairs().set_index("instance_id").sort_index()
        np.testing.assert_allclose(pairs.minutes, 60 * (wide.full - wide.partial), atol=1e-7)
        np.testing.assert_allclose(pairs.percent, 100 * (wide.full - wide.partial) / wide.full)
        self.assertTrue(pairs.solver_algorithm_full.eq("full_from_partial_labeling").all())
        headline, sweep, driver, _ = matched_results()
        self.assertEqual(list(sweep.columns.get_level_values("t_sync_hours").unique()), [0., .25, .5, .75, 1., 1.25, 1.5, 2.])
        self.assertEqual(list(sweep.xs("full", axis=1, level="charging_policy").columns), [1.])
        self.assertEqual(sweep_policies(sweep), ["overlap"])
        for policy in ["full", "overlap"]:
            np.testing.assert_allclose(headline.sort_index()[policy],
                100 * (wide["heuristic_" + policy] - wide.partial) / wide.partial, atol=1e-8)
        self.assertTrue(driver.valid.all())

    def test_csv_json_disagreement_is_rejected(self):
        altered = pd.read_csv(SOURCE)
        altered.loc[0, "total_route_time_hours"] += 1
        with patch("analysis.common.paper_results.pd.read_csv", return_value=altered):
            with self.assertRaises(AssertionError):
                load_summary()

    def test_details_cover_every_run_without_double_counting_concurrent_charge(self):
        details = load_details()
        summary = load_summary().set_index("model_run_id")
        self.assertEqual(set(details), set(summary.index))
        self.assertEqual(len(details), 989)
        concurrent = 0
        for key, record in details.items():
            result = record["result"]
            self.assertAlmostEqual(sum(durations(result).values()), summary.loc[key, "makespan_hours"] * 60, places=5)
            if record["policy_label"].startswith("heuristic"):
                naive = sum(e["duration_minutes"] for e in result["activity_timeline"])
                overlap = sum(c["overlap_minutes"] for c in record["validated_charges"])
                self.assertAlmostEqual(naive - overlap, result["total_route_time_hours"] * 60, places=5)
                concurrent += overlap > 0
            if record["policy_label"] == "full":
                self.assertTrue(all(abs(c["departure_soc_kwh"] - 500) < 1e-5 for c in record["validated_charges"]))
        self.assertEqual(concurrent, 387)
        # A plausible-looking but corrupted charging event must not reach a figure.
        altered = deepcopy(next(r["result"] for r in details.values() if r["policy_label"] == "partial"))
        charge = next(e for e in altered["activity_timeline"] if e["type"] == "charge")
        charge["energy_charged_min_kWh"] += 5
        with self.assertRaises(ValueError):
            reconstruct_charges(altered)

    def test_energy_allocation_and_penalty_mechanisms_reconcile(self):
        data, events, _, _ = analyze(self.base)
        np.testing.assert_allclose(data.outside_minutes + data.extra_break_minutes, data.penalty_minutes, atol=1e-7)
        extended = events[events.context.eq("break") & events.outside_minutes.gt(1e-6)]
        self.assertFalse(extended.empty)
        stats = charging_summary(events)
        for route, group in stats.groupby("route_class"):
            charges = events if route == "all" else events[events.route_class.eq(route)]
            self.assertAlmostEqual(group.energy_share_pct.sum(), 100)
            self.assertAlmostEqual(group.stop_share_pct.sum(), 100)
            self.assertAlmostEqual(group.energy_kwh.sum(), charges.energy_kwh.sum())
            self.assertAlmostEqual(group.physical_minutes.sum(), charges.physical_minutes.sum())
            outside = group[group.context.eq("outside")].iloc[0]
            self.assertAlmostEqual(outside.physical_minutes, charges.outside_minutes.sum())
        examples = select_examples(self.base, data, events)
        selected = data.set_index("instance_id")
        self.assertAlmostEqual(selected.loc[examples[0][0], "penalty_minutes"], 0)
        self.assertGreater(selected.loc[examples[1][0], "outside_minutes"], 0)
        self.assertAlmostEqual(selected.loc[examples[2][0], "outside_minutes"], 0)
        self.assertGreater(selected.loc[examples[2][0], "extra_break_minutes"], 0)

    def test_full_partial_components_explain_all_paired_differences(self):
        pairs = base_pairs()
        components = checked_details(pairs, load_schedules(pairs))
        self.assertEqual(len(components), 43)
        np.testing.assert_allclose(components.drop(columns="minutes").sum(axis=1), components.minutes, atol=1e-7)
        # Zero station service is a changed experiment assumption, not an inferred saving.
        np.testing.assert_allclose(components.station, 0, atol=1e-7)

    def test_merged_source_preserves_original_records_and_deduplicates_reruns(self):
        manifest = json.loads((SOURCE.parent / "merge_provenance.json").read_text())
        self.assertEqual((manifest["repeated_source_jobs"], manifest["equivalent_reruns"], manifest["added_configurations"]), (645, 43, 344))
        with zipfile.ZipFile(ROOT / manifest["source_archive"]) as archive:
            original = pd.read_csv(BytesIO(archive.read("original/results.csv")))
            self.assertIsNone(archive.testzip())
        merged = pd.read_csv(SOURCE)
        key = ["source_run", "job_job_id"]
        preserved = merged.set_index(key).loc[original.set_index(key).index]
        pd.testing.assert_frame_equal(original.set_index(key), preserved, check_dtype=False, atol=1e-9, rtol=1e-12)
        self.assertEqual(len(merged), 989)
        self.assertFalse(load_summary().duplicated(CONFIGURATION_KEY).any())

    def test_rerun_conflicts_are_rejected_instead_of_silently_deduplicated(self):
        raw = pd.read_csv(SOURCE)
        row = raw[raw.policy_label.eq("heuristic_overlap")].iloc[0]
        detail = next(r for r in load_details().values() if r["policy_label"] == "heuristic_overlap")
        changed = row.copy()
        changed["total_route_time_hours"] += 1
        with self.assertRaises(AssertionError):
            assert_same_rerun(row, changed, detail, detail)
        changed_detail = deepcopy(detail)
        changed_detail["activity_timeline"][0]["end_time"] += .1
        with self.assertRaises(ValueError):
            assert_same_rerun(row, row, detail, changed_detail)

    def test_overnight_pairs_are_matched_and_disabled_runs_have_no_rest_charging(self):
        pairs = overnight_pairs(self.base)
        self.assertEqual(set(pairs.instance_id), set(MEMBERS.read_text().splitlines()))
        self.assertTrue(pairs.additional_minutes_without_overnight.ge(0).all())
        np.testing.assert_allclose(pairs.additional_minutes_without_overnight,
                                   pairs.penalty_minutes_disabled-pairs.penalty_minutes_enabled, atol=1e-7)
        np.testing.assert_allclose(pairs.penalty_pct_disabled,
                                   100*(pairs.makespan_hours_disabled-pairs.diesel_hours)/pairs.diesel_hours, atol=1e-7)
        details = load_details()
        for key in pairs.model_run_id_disabled:
            self.assertFalse(details[key]["result"]["rest_charge_sync"])
            self.assertFalse(any(c["context"] == "rest" for c in details[key]["validated_charges"]))

    def test_available_artifacts_have_no_stale_or_missing_references(self):
        with zipfile.ZipFile(OUTPUT / "paper_results.zip") as bundle:
            names = set(bundle.namelist())
            pdfs = {n.rsplit("/", 1)[-1] for n in names if n.endswith(".pdf")}
            self.assertEqual(pdfs, {"time_penalty.pdf", "extra_time.pdf", "battery.pdf",
                "power.pdf", "spacing.pdf", "consumption.pdf", "paired_route_time.pdf",
                "paired_route_relative.pdf", "paired_route_absolute.pdf",
                "full_premium.pdf", "overlap_premium.pdf", "penalty_parts.pdf", "charge_split.pdf",
                "rest_overlap.pdf", "early_charge.pdf", "extra_breaks.pdf", "operations.pdf", "battery_profiles.pdf", "time_breakdown.pdf",
                "overnight_charging.pdf", "sync_horizon.pdf"})
            content = "\n".join(bundle.read(n).decode() for n in names if n.endswith(".tex"))
            for name in re.findall(r"\\includegraphics(?:\[[^]]*\])?\s*\{([^}]+)\}", content):
                self.assertIn(name, names)
            for name in re.findall(r"\\input\{([^}]+)\}", content):
                self.assertIn(name + ".tex", names)
            labels = set(re.findall(r"\\label\{([^}]+)\}", content))
            references = set(re.findall(r"\\(?:sub)?ref\{([^}]+)\}", content))
            self.assertFalse(references - labels)
            self.assertNotIn("750~kWh", content)
            self.assertIsNone(bundle.testzip())
        metadata = json.loads((OUTPUT / "conditions/audit.json").read_text())
        self.assertEqual(metadata["sensitivity_y_limits"], [0, shared_limit(self.stats)])
        self.assertEqual(metadata["overnight_disabled_records"], 43)
        self.assertEqual(metadata["detail_records"], 989)
        self.assertEqual(metadata["validated_electric_schedules"], 946)
        self.assertEqual(metadata["heuristic_horizons_by_policy"]["full"], [1.])
        self.assertEqual(metadata["heuristic_horizons_by_policy"]["overlap"], [0., .25, .5, .75, 1., 1.25, 1.5, 2.])
