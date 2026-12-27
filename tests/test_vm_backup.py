"""Private one-file recovery, using synthetic data and a portable boot fixture."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_drill as drill, recovery_worker as worker
from analysis import series_archive, series_worker as series, vm_backup as backup
from tests.test_vm_evidence import _boot

_IMAGE = "a" * 64


class VMBackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source, controls = root / "source", root / "controls"
            checksum = drill.run(source, controls)
            cls.controls = {"index_sha256": checksum,
                            "files": {p.name: p.read_bytes().decode("utf-8") for p in controls.iterdir()}}
            cls.stages = {}

            def record(stage):
                cls.stages[stage] = series_archive.snapshot(root / "series", stage)

            try:
                series.run(root / "series", record)
            except SystemExit as stopped:
                if stopped.code != 2:
                    raise
            cls.boot = _boot()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "backup.json"
        self.target = self.root / "restore"
        for name in ("subprocess.Popen", "socket.socket", "security_lab.budget.BudgetLedger._locked"):
            self.enterContext(patch(name, side_effect=AssertionError))

    def write(self):
        return backup.write_backup(self.path, _IMAGE, self.boot, self.controls, self.stages)

    def test_loss_of_source_then_byte_exact_read_only_recovery(self):
        backup.check_controls(self.controls)
        expected = self.write()
        raw = self.path.read_bytes()
        self.assertEqual(expected, hashlib.sha256(raw).hexdigest())
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertIs(json.loads(raw)["engineering_only"], True)
        reordered = dict(reversed(self.boot.items()))
        second = backup.write_backup(self.root / "copy.json", _IMAGE, reordered, self.controls, self.stages)
        self.assertEqual(expected, second)
        reports = backup.restore(self.path, expected, self.target)
        self.assertIs(reports["series"]["restart_blocked"], True)
        self.assertEqual(reports["series"]["open_reservations"], 1)
        self.assertEqual(reports["controls"], json.loads(self.controls["files"]["recovery.json"]))
        self.assertEqual(series_archive.snapshot(self.target / "series", "sent-3"), self.stages["sent-3"])
        for stage in worker.CHECKPOINTS:
            folder = self.target / "controls" / stage
            restored = {p.name: p.read_bytes().decode("utf-8") for p in folder.iterdir()}
            self.assertEqual(restored, json.loads(self.controls["files"][stage + ".json"])["files"])
        with self.assertRaises(FileExistsError):
            self.write()
        with self.assertRaises(FileExistsError):
            backup.restore(self.path, expected, self.target)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_controls_checked_before_acknowledgement_and_before_writing(self):
        controls = deepcopy(self.controls)
        files = controls["files"]
        index = json.loads(files["recovery.json"])
        index["checkpoints"][1]["receipts"] = 1
        files["recovery.json"] = json.dumps(index)
        controls["index_sha256"] = hashlib.sha256(files["recovery.json"].encode()).hexdigest()
        for bad in (controls, {**self.controls, "index_sha256": "0" * 64},
                    {**self.controls, "files": {**files, "../out": "x"}},
                    {**self.controls, "files": {**files, "sent.json": None}}):
            with self.assertRaises(ValueError):
                backup.check_controls(bad)
            with self.assertRaises(ValueError):
                backup.write_backup(self.path, _IMAGE, self.boot, bad, self.stages)
        self.assertFalse(self.path.exists())

    def test_checksum_and_rehashed_invalid_packages_leave_no_target(self):
        self.write()
        with self.assertRaises(ValueError):
            backup.restore(self.path, "0" * 64, self.target)
        valid = self.path.read_bytes()
        obj = json.loads(valid)
        stages = obj["stages"]
        earlier = deepcopy(stages)
        earlier["reserved-1"]["start.json"] += " "
        traversal = deepcopy(stages)
        traversal["sent-3"]["../out"] = "x"
        cases = ({"engineering_only": 1}, {"model_api_requests": False}, {"extra": 0},
                 {"image_sha256": "?"}, {"boot": {**self.boot, "uid": 0}},
                 {"stages": dict(reversed(stages.items()))}, {"stages": earlier}, {"stages": traversal})
        altered = [(json.dumps({**obj, **changes}, indent=2) + "\n").encode() for changes in cases]
        altered += [valid + b" ", valid.replace(b"{", b'{"schema_version":1,', 1), b"x" * (backup._LIMIT + 1)]
        for index, raw in enumerate(altered):
            self.path.write_bytes(raw)
            checksum = hashlib.sha256(raw).hexdigest()
            with self.subTest(case=index), self.assertRaises(ValueError):
                backup.restore(self.path, checksum, self.target)
            self.assertFalse(self.target.exists())

    def test_reject_foreign_hard_link_when_supported(self):
        expected = self.write()
        try:
            (self.root / "other.json").hardlink_to(self.path)
        except OSError as error:
            self.skipTest(f"Hard links unavailable: {error.errno}")
        with self.assertRaises(ValueError):
            backup.restore(self.path, expected, self.target)
        self.assertFalse(self.target.exists())

    def test_paths_must_be_disjoint_without_symlinks(self):
        expected = self.write()
        with self.assertRaises(ValueError):
            backup.restore(self.path, expected, self.root)
        if os.name == "posix":
            alias = self.root / "alias"
            alias.symlink_to(self.root, target_is_directory=True)
            with self.assertRaises(ValueError):
                backup.restore(alias / self.path.name, expected, self.target)
            with self.assertRaises(ValueError):
                backup.restore(self.path, expected, alias / self.target.name)
            with self.assertRaises(ValueError):
                backup.write_backup(alias / "out.json", _IMAGE, self.boot, self.controls, self.stages)
        self.assertFalse(self.target.exists())
