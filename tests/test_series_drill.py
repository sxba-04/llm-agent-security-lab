"""Cross-process checkpoint exchange and offline verification without the source."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_worker, series_archive as evidence, series_drill as drill, series_worker as worker
from security_lab.budget import BudgetLedger


class SeriesDrillTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "controller"
        self.backup = self.base / "backup"
        self.target = self.base / "restored"
        self.enterContext(patch.object(drill, "_TIMEOUT", 10))
        self.pool = self.enterContext(ThreadPoolExecutor(1))

    def test_loss_of_source_then_read_only_restore_of_all_seven_files(self):
        self.backup.mkdir()
        future = self.pool.submit(drill.run, self.root)
        hashes = []
        for number, stage in enumerate(worker.STAGES, 1):
            checksum = drill.wait(self.root, stage)
            self.assertFalse(future.done())
            name = f"{stage}.json"
            copy = shutil.copyfile(self.root / "export" / name, self.backup / name)
            self.assertEqual(hashlib.sha256(copy.read_bytes()).hexdigest(), checksum)
            hashes.append(checksum)
            drill.acknowledge(self.root, stage, checksum, str(number))
        future.result()
        original = evidence.snapshot(self.root / "live", "sent-3")
        with self.assertRaises(FileExistsError):
            drill.run(self.root)
        shutil.rmtree(self.root)
        with (patch("subprocess.Popen", side_effect=AssertionError),
              patch.object(worker, "OpenAIModel", side_effect=AssertionError),
              patch.object(BudgetLedger, "_locked", side_effect=AssertionError),
              patch.object(BudgetLedger, "reserve", side_effect=AssertionError)):
            report = evidence.verify(self.backup, self.target, hashes)
            with self.assertRaises(FileExistsError):
                evidence.verify(self.backup, self.target, hashes)
            with self.assertRaises(SystemExit) as stopped:
                worker.run(self.target, self.fail)
            self.assertEqual(stopped.exception.code, 3)
        self.assertEqual(evidence.snapshot(self.target, "sent-3"), original)
        self.assertEqual(report, {**worker.MARKER, "attempt_id": json.loads(original["start.json"])["attempt_id"],
                                  "model_api_requests": 0, "paid_run_authorized": False, "checkpoints": 7,
                                  "restored_files": 7, "simulated_sends": 3, "receipts": 2,
                                  "open_reservations": 1, "accounted_test_eur": "0.004598", "restart_blocked": True})

    def test_absent_or_invalid_upload_receipt_cannot_release_a_send(self):
        future = self.pool.submit(drill.run, self.root)
        first = drill.wait(self.root, "started")
        drill.acknowledge(self.root, "started", first, "1001")
        stage = "reserved-1"
        checksum = drill.wait(self.root, stage)
        for value, reference in ((checksum, ""), (checksum, "0"), ("a" * 64, "1002")):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                drill.acknowledge(self.root, stage, value, reference)
        self.assertFalse((self.root / f"{stage}.confirmed").exists())
        # A previous upload ID is syntactically valid but cannot acknowledge a new transfer.
        recovery_worker._publish(self.root / f"{stage}.ack", {"sha256": checksum, "artifact_id": "1001"})
        (self.root / f"{stage}.confirmed").touch()
        with self.assertRaisesRegex(ValueError, "acknowledgement"):
            future.result()
        self.assertFalse((self.root / f"{stage}.accepted").exists())
        self.assertFalse((self.root / "live" / "sent-1.json").exists())

    def test_export_tampering_and_timeout_stop_the_flow(self):
        with patch.object(drill, "_TIMEOUT", 2):
            future = self.pool.submit(drill.run, self.root)
            checksum = drill.wait(self.root, "started")
            (self.root / "export" / "started.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "changed"):
                drill.acknowledge(self.root, "started", checksum, "1")
            with self.assertRaises(TimeoutError):
                future.result()
        self.assertFalse((self.root / "reserved-1.ready").exists())

    def test_guard_research_workspace_and_stage_paths(self):
        with patch.object(recovery_worker, "WORKSPACE", self.root):
            with self.assertRaises(ValueError):
                drill.run(self.root)
            with self.assertRaises(ValueError):
                evidence.verify(self.backup, self.root / "copy", [])
        with self.assertRaises(ValueError):
            drill.wait(self.root, "../wrong")
        self.assertFalse(self.root.exists())


class SeriesArchiveTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = root / "directory"
        self.backup = root / "backup"
        self.backup.mkdir()
        self.target = root / "copy"
        self.hashes = []

        def capture(stage):
            raw = evidence.package(evidence.snapshot(self.source, stage), stage)
            self.hashes.append(hashlib.sha256(raw).hexdigest())
            (self.backup / f"{stage}.json").write_bytes(raw)
        with self.assertRaises(SystemExit):
            worker.run(self.source, capture)

    def rejected(self, hashes):
        with self.assertRaises(ValueError):
            evidence.verify(self.backup, self.target, hashes)
        self.assertFalse(self.target.exists())

    def test_detached_references_order_and_full_inventory_are_required(self):
        for hashes in (self.hashes[:-1], self.hashes + self.hashes[:1], self.hashes[::-1], [""] * 7):
            self.rejected(hashes)
        extra = self.backup / "extra"
        extra.touch()
        self.rejected(self.hashes)
        extra.unlink()
        (self.backup / "receipt-1.json").unlink()
        self.rejected(self.hashes)

    def change(self, stage, mutate):
        path = self.backup / f"{stage}.json"
        before = path.read_bytes()
        package = json.loads(before)
        mutate(package["files"])
        raw = json.dumps(package).encode()
        path.write_bytes(raw)
        recomputed = self.hashes.copy()
        recomputed[worker.STAGES.index(stage)] = hashlib.sha256(raw).hexdigest()
        self.rejected(recomputed)
        path.write_bytes(before)

    def test_new_references_do_not_excuse_missing_replaced_or_unrelated_evidence(self):
        for name, value in (("receipt-2.json", "{}"), ("receipt-3.json", "{}"),
                            ("sent-3.json", "{}"), ("../outside", "{}"), ("start.json", "x" * 17000)):
            with self.subTest(name=name):
                self.change("sent-3", lambda files: files.update({name: value}))
        self.change("receipt-1", lambda files: files.pop("receipt-1.json"))
        self.change("receipt-2", lambda files: files.update({"receipt-1.json": files["receipt-1.json"] + " "}))
        self.change("reserved-2", lambda files: files.update({"start.json": files["start.json"] + " "}))
        self.change("sent-3", lambda files: files.update({"budget.json": files["budget.json"] + " "}))

    def test_cannot_rewrite_prior_timestamp_index_or_reservation(self):
        def replace(files):
            ledger = json.loads(files["budget.json"])
            first = next(iter(ledger["reservations"].values()))
            target = first["metadata"] if field.startswith("study_") else first
            target[field] = value
            files["budget.json"] = json.dumps(ledger)
        for stage, field, value in (("receipt-1", "created_at", "2000-01-01T00:00:00+00:00"),
                                    ("reserved-2", "settled_at", "2001-01-01T00:00:00+00:00"),
                                    ("reserved-1", "study_request_index", True),
                                    ("reserved-1", "study_attempt_id", "9" * 32),
                                    ("receipt-2", "amount_eur", "0")):
            with self.subTest(stage=stage, field=field):
                self.change(stage, replace)

    def test_reject_inconsistent_chronology_even_in_an_otherwise_valid_snapshot(self):
        for stage, index, key in (("receipt-1", 0, "settled_at"), ("reserved-2", 1, "created_at")):
            with self.subTest(stage=stage):
                files = json.loads((self.backup / f"{stage}.json").read_bytes())["files"]
                ledger = json.loads(files["budget.json"])
                row = list(ledger["reservations"].values())[index]
                row[key] = "2001-01-01T00:00:00+00:00"
                files["budget.json"] = json.dumps(ledger)
                with self.assertRaisesRegex(ValueError, "predates"):
                    evidence._inspect(files, stage)

    def test_recovery_requires_an_effective_start_barrier_for_an_unrelated_plan(self):
        review = BudgetLedger.review_study

        def accept_new_plan(ledger, cap, *, study_plan_sha256):
            if study_plan_sha256 == worker.PLAN_SHA256:
                return review(ledger, cap, study_plan_sha256=study_plan_sha256)
            return {}

        with patch.object(BudgetLedger, "review_study", accept_new_plan), self.assertRaisesRegex(ValueError, "block"):
            evidence.verify(self.backup, self.target, self.hashes)
