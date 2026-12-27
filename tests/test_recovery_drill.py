"""Exercise real child termination, independent restoration and fail-closed checks."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker


class RecoveryDrillTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "source"
        self.copy = self.root / "restored"
        self.backup = self.root / "backup"

    def test_kill_at_each_committed_boundary_then_recover_without_a_worker(self):
        expected = drill.run(self.source, self.backup)
        self.assertEqual(expected, hashlib.sha256((self.backup / "recovery.json").read_bytes()).hexdigest())
        with (patch.object(subprocess, "Popen", side_effect=AssertionError),
              patch.object(drill.BudgetLedger, "reserve", side_effect=AssertionError),
              patch.object(drill.BudgetLedger, "settle", side_effect=AssertionError)):
            report = drill.verify(self.backup, self.copy, expected)
        self.assertIs(report["paid_run_authorized"], False)
        self.assertIs(report["engineering_only"], True)
        self.assertEqual(report["model_api_requests"], 0)
        observed = [(row["checkpoint"], row["ledger_state"], row["simulated_sends"], row["receipts"])
                    for row in report["checkpoints"]]
        self.assertEqual(observed, [("started", "empty", 0, 0), ("reserved", "reserved", 0, 0),
                                    ("sent", "reserved", 1, 0), ("settled", "settled", 1, 0),
                                    ("receipt", "settled", 1, 1)])
        for stage in worker.CHECKPOINTS:
            original = archive.inventory(self.source / stage)
            self.assertEqual(archive.inventory(self.source / f"{stage}-restored"), original)
            self.assertEqual(archive.inventory(self.copy / stage), original)
        with self.assertRaises(FileExistsError):
            drill.verify(self.backup, self.copy, expected)
        extra = self.backup / "unknown"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "inventory"):
            drill.verify(self.backup, self.root / "unexpected", expected)
        extra.unlink()
        with self.assertRaises(ValueError):
            drill.run(self.source, self.root / "duplicate")
        with self.assertRaises(ValueError):
            drill.verify(self.backup, self.root / "wrong-hash", "0" * 64)
        self.assertFalse((self.root / "wrong-hash").exists())
        # Even with a new hash, the index cannot turn a missing receipt into a response.
        report["checkpoints"][1]["receipts"] = 1
        raw = json.dumps(report).encode()
        (self.backup / "recovery.json").write_bytes(raw)
        changed_checksum = hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError, "disagrees"):
            drill.verify(self.backup, self.root / "changed", changed_checksum)

    def test_ledger_send_and_receipt_must_describe_the_same_request(self):
        drill._interrupt(self.source, "receipt")
        for file, field, replacement in (("sent.json", "reservation_id", "x"),
                                         ("receipt.json", "usage", {}),
                                         ("budget.json", "halted", True),
                                         ("budget.json", "settled_at", None),
                                         ("budget.json", "amount_eur", "0.001"),
                                         ("budget.json", "study_request_index", True)):
            path = self.source / file
            raw = path.read_bytes()
            obj = json.loads(raw)
            target = obj
            if field in ("amount_eur", "study_request_index", "settled_at"):
                target, = obj["reservations"].values()
                if field == "study_request_index":
                    target = target["metadata"]
            target[field] = replacement
            path.write_bytes(json.dumps(obj).encode())
            with self.subTest(field=field), self.assertRaises(ValueError):
                drill._inspect(self.source, "receipt")
            path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            drill._inspect(self.source, "reserved")

    def test_wrong_pid_or_frozen_child_fails_without_final_index(self):
        for index, code in enumerate(("print('started 0', flush=True); input()", "input()")):
            child = drill._child(self.source, "started")
            child["args"] = [sys.executable if sys.platform != "win32" else sys._base_executable,
                             "-S", "-c", code]
            with (self.subTest(code=code), patch.object(drill, "_child", return_value=child),
                  patch.object(drill, "_TIMEOUT", 3 if index == 0 else 1),
                  self.assertRaises(ValueError if index == 0 else TimeoutError)):
                drill.run(self.root / f"case{index}", self.root / f"backup{index}")
            self.assertFalse((self.root / f"backup{index}" / "recovery.json").exists())

    def test_protect_workspace_and_backup_from_accidental_writes(self):
        with patch.object(worker, "WORKSPACE", self.root / "runs"):
            with self.assertRaises(ValueError):
                worker.run(self.root / "runs", "started")
            for folder in (self.backup, self.backup / "copy", self.root / "runs"):
                with self.subTest(folder=folder), self.assertRaises(ValueError):
                    drill.run(folder, self.backup)
            self.assertFalse(self.backup.exists())
            self.backup.mkdir()
            with self.assertRaises(ValueError):
                drill.run(self.source, self.backup)
            self.assertFalse(self.source.exists())

    def test_wrong_restart_exit_is_not_a_pass(self):
        with (patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 2, b"")),
              self.assertRaisesRegex(ValueError, "restart|Restart")):
            drill._refuse_restart(self.source, "started", {})
