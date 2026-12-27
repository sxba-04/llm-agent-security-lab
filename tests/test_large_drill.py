"""Small deterministic fixtures for the offline volume drill."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import large_drill as drill
from security_lab import batch, study


class LargeDrillTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def small_workspace(self):
        self.enterContext(patch.multiple(drill, _CASE_COUNT=1, _REPEATS=1))
        source = batch.provenance()
        for module in (batch, study):
            self.enterContext(patch.object(module, "provenance", return_value=source))
        workspace = self.root / "sample"
        drill._generate(workspace, drill._plan())
        return workspace

    def test_fixed_plan_uses_only_development_copies(self):
        plan = drill._plan()
        self.assertEqual([part["planned_runs"] for part in plan["parts"]], [240, 240, 240])
        self.assertEqual(plan["planned_runs"], 720)
        self.assertEqual(plan["provider_config"], {"provider": "mock", "engineering_only": True})
        self.assertFalse(plan["main_experiment_approved"])
        self.assertEqual(len({case["case_id"] for case in plan["cases"]}), 30)

    def test_recalculation_requires_every_position_and_never_reruns_the_model(self):
        workspace = self.small_workspace()
        with patch.object(batch, "run_batch", side_effect=AssertionError):
            checked = drill._check_workspace(workspace)
        self.assertEqual(checked["recorded_runs"], 8)
        self.assertEqual(checked["synthetic_files"], 8 * 12 * 3)
        self.assertEqual(checked["workspace_files"], 3 + 3 + 16 + 288)
        self.assertEqual(checked["model_api_requests"], 0)
        files = workspace / "studies/synthetic-volume"
        receipt = files / "receipt-0001.json"
        receipt.write_bytes((files / "receipt-0002.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "synthetic file"):
            drill._check_workspace(workspace)
        receipt.unlink()
        with self.assertRaisesRegex(ValueError, "synthetic file"):
            drill._check_workspace(workspace)

    def test_altered_report_and_extra_files_are_rejected(self):
        workspace = self.small_workspace()
        extra = workspace / "studies/unplanned.json"
        extra.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "inventory"):
            drill._check_workspace(workspace)
        extra.unlink()
        (workspace / "studies/report.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Study report"):
            drill._check_workspace(workspace)

    def test_relinked_files_cannot_hide_a_wrong_campaign_summary(self):
        workspace = self.small_workspace()
        campaigns = [workspace / "campaigns/part-01"]
        studies = workspace / "studies"
        summary = campaigns[0] / "summary.json"
        batch.write_json(summary, {**study._read_json(summary), "n_runs": 7})
        plan = study._read_json(studies / "plan.json")
        linked = study.link_campaigns(plan, campaigns)
        batch.write_json(studies / "evidence.json", linked)
        batch.write_json(studies / "report.json", study.study_report(plan, linked, campaigns))
        with self.assertRaisesRegex(ValueError, "Campaign summary"):
            drill._check_workspace(workspace)

    def test_unrelated_export_failure_does_not_count_as_a_size_check(self):
        workspace = self.root / "sample"
        target = self.root / "single.zip"
        with patch.object(drill.backup, "export_workspace", side_effect=ValueError("Invalid source")):
            with self.assertRaisesRegex(ValueError, "Invalid source"):
                drill._check_single_archive(workspace, target)
        with patch.object(drill.backup, "export_workspace", side_effect=ValueError("Campaign exceeds archive limits")):
            drill._check_single_archive(workspace, target)
            target.touch()
            with self.assertRaisesRegex(ValueError, "archive limits"):
                drill._check_single_archive(workspace, target)

    def test_run_rejects_source_tree_and_reused_directories(self):
        with self.assertRaisesRegex(ValueError, "outside the project"):
            drill.run(drill._ROOT)
        with patch.object(drill, "_plan", return_value={"provenance": {"git_commit": "a" * 40, "git_status": ""}}):
            with self.assertRaises(FileExistsError):
                drill.run(self.root)
