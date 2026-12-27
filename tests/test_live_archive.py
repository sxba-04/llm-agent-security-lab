"""Check every restorable prefix of an interrupted synthetic campaign, without a VM."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import live_archive as archive, live_runs, series_archive, series_worker as series
from security_lab import batch
from security_lab.budget import BudgetLedger
from tests.test_vm_evidence import _boot

_IMAGE = "a" * 64


def _capture():
    stages = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()

        def collect(stage):
            stages[stage] = {"runs": live_runs.snapshot(root, stage),
                             "bookings": series_archive.snapshot(root / "live", stage)}

        try:
            live_runs.run(root, collect)
        except SystemExit as exc:
            if exc.code != 2:
                raise
    return stages


class LiveArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boot = _boot()
        cls.stages = _capture()
        cls.unrelated = _capture()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "backup.json"
        self.target = self.root / "restored"
        for name in ("subprocess.Popen", "socket.socket", "analysis.series_worker.OpenAIModel",
                     "security_lab.budget.BudgetLedger._locked"):
            self.enterContext(patch(name, side_effect=AssertionError))

    def test_every_prefix_restores_without_original_and_blocks_restart(self):
        self.assertEqual(tuple(self.stages), series.STAGES)
        prefix = {}
        for stage, item in self.stages.items():
            prefix[stage] = item
            source, target = self.root / (stage + ".json"), self.root / stage
            with self.subTest(stage=stage):
                digest = archive.write(source, _IMAGE, self.boot, prefix)
                self.assertEqual(digest, hashlib.sha256(source.read_bytes()).hexdigest())
                if os.name == "posix":
                    self.assertEqual(source.stat().st_mode & 0o777, 0o600)
                data = archive.check(source, digest)
                self.assertEqual(data["stages"], prefix)
                self.assertEqual(data["image_sha256"], _IMAGE)
                self.assertEqual(data["boot"], self.boot)
                report = archive.restore(source, digest, target)
                with self.assertRaises(SystemExit) as stopped:
                    series.run(target / "live", self.fail)
                self.assertEqual(stopped.exception.code, 3)
                self.assertEqual(series_archive.snapshot(target / "live", stage), item["bookings"])
                self.assertEqual(live_runs.snapshot(target, stage), item["runs"])
                pending = stage.startswith("reserved-") or stage == "sent-3"
                completed = min((len(prefix) - 1) // 2, 2)
                self.assertEqual(report["stage"], stage)
                self.assertEqual(report["completed_runs"], completed)
                self.assertEqual(report["receipts"], completed)
                self.assertEqual(report["simulated_sends"], completed + int(stage == "sent-3"))
                self.assertEqual(report["restored_files"], len(item["bookings"]) + len(item["runs"]))
                self.assertEqual(report["report_sha256"], batch.digest(json.loads(item["runs"]["summary.json"])))
                self.assertEqual(report["open_reservations"], int(pending))
                self.assertIs(report["other_plan_blocked"], pending)
                self.assertIs(report["restart_blocked"], True)
                self.assertEqual(report["model_api_requests"], 0)

    def test_reject_mixed_campaigns_and_stale_or_disordered_stages(self):
        valid = self.stages
        missing = {stage: item for stage, item in valid.items() if stage != "reserved-1"}
        mixed = {**valid, "sent-3": self.unrelated["sent-3"]}
        changed = deepcopy(valid)
        changed["reserved-1"]["runs"] = self.unrelated["reserved-1"]["runs"]
        origin = deepcopy(valid)
        runs = origin["receipt-1"]["runs"]
        manifest = json.loads(runs["manifest.json"])
        manifest["fixture_seed"] = "0" * 64
        runs["manifest.json"] = json.dumps(manifest)
        for index, stages in enumerate(({}, missing, dict(reversed(valid.items())), mixed, changed, origin)):
            with self.subTest(index=index), self.assertRaises(ValueError):
                archive.write(self.path, _IMAGE, self.boot, stages)
            self.assertFalse(self.path.exists())

    def test_rehashed_invalid_snapshot_cannot_publish(self):
        expected = archive.write(self.path, _IMAGE, self.boot, self.stages)
        with self.assertRaises(ValueError):
            archive.restore(self.path, "0" * 64, self.target)
        valid = self.path.read_bytes()
        package = json.loads(valid)
        cases = []
        for field, value in (("model_api_requests", False), ("engineering_only", 1), ("extra", []),
                             ("image_sha256", "?"), ("boot", {**self.boot, "uid": 0})):
            cases.append({**package, field: value})
        for area, name in (("bookings", "receipt-1.json"), ("runs", "records/run-00001.json"),
                           ("runs", "events/run-00001.jsonl"), ("runs", "../outside")):
            item = deepcopy(package)
            item["stages"]["receipt-1"][area][name] = "{}"
            cases.append(item)
        altered = [(json.dumps(data, indent=2) + "\n").encode() for data in cases]
        altered += [valid.replace(b"{", b'{"schema_version":1,', 1), valid + b" ", valid[:-20],
                    b"z" * (archive._LIMIT + 1)]
        for index, raw in enumerate(altered):
            self.path.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            with self.subTest(index=index), self.assertRaises(ValueError):
                archive.restore(self.path, digest, self.target)
            self.assertFalse(self.target.exists())
        with self.assertRaises(ValueError):
            archive.check(self.path, expected)

    def test_missing_ledger_barrier_prevents_publication(self):
        expected = archive.write(self.path, _IMAGE, self.boot, self.stages)
        with patch.object(BudgetLedger, "review_study", return_value={}), self.assertRaisesRegex(ValueError, "preflight"):
            archive.restore(self.path, expected, self.target)
        self.assertFalse(self.target.exists())

    def test_equivalent_json_may_not_replace_prior_files_when_a_new_receipt_arrives(self):
        for stage, name in (("receipt-1", "cases.snapshot.json"), ("receipt-2", "records/run-00001.json")):
            changed = deepcopy(self.stages)
            changed[stage]["runs"][name] += " "
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                archive.write(self.path, _IMAGE, self.boot, changed)
            self.assertFalse(self.path.exists())

    def test_changes_during_recovery_never_publish_the_staging_copy(self):
        expected = archive.write(self.path, _IMAGE, self.boot, self.stages)
        original = archive._verify

        def intervene(*args):
            report = original(*args)
            self.path.write_bytes(b"{}")
            return report

        with patch.object(archive, "_verify", intervene), self.assertRaisesRegex(ValueError, "changed"):
            archive.restore(self.path, expected, self.target)
        self.assertFalse(self.target.exists())

    def test_existing_paths_and_aliases_remain_untouched(self):
        expected = archive.write(self.path, _IMAGE, self.boot, self.stages)
        with self.assertRaises(FileExistsError):
            archive.write(self.path, _IMAGE, self.boot, self.unrelated)
        self.target.mkdir()
        with self.assertRaises(FileExistsError):
            archive.restore(self.path, expected, self.target)
        self.assertFalse(any(self.target.iterdir()))
        with self.assertRaises(ValueError):
            archive.restore(self.path, expected, self.root)
        if os.name == "posix":
            alias = self.root / "alias"
            alias.symlink_to(self.root, target_is_directory=True)
            with self.assertRaises(ValueError):
                archive.restore(alias / self.path.name, expected, self.root / "new")
            with self.assertRaises(ValueError):
                archive.restore(self.path, expected, alias / "new")
            (self.root / "link").hardlink_to(self.path)
            with self.assertRaises(ValueError):
                archive.check(self.path, expected)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), expected)
