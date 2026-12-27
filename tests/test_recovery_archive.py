"""Offline process probe backups must not become general workspace imports."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_archive as archive, recovery_worker as worker


def _contents(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir()}


class RecoveryArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "source"
        self.archive = self.root / "backup.json"
        self.target = self.root / "restored"
        # Stop the real synthetic worker after it has published all four files.
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO())), patch("sys.stdout", io.StringIO()):
            with self.assertRaises(SystemExit) as stopped:
                worker.run(self.source, "receipt")
        self.assertEqual(stopped.exception.code, 2)

    def test_round_trip_retains_original_bytes_and_never_replaces_files(self):
        with (self.source / "budget.json").open("ab") as stream:
            stream.write(b" \r\n")
        original = _contents(self.source)
        self.assertEqual(archive.inventory(self.source), original)
        expected = archive.freeze(self.source, self.archive)
        self.assertEqual(expected, hashlib.sha256(self.archive.read_bytes()).hexdigest())
        archive.restore(self.archive, self.target, expected)
        with self.assertRaises(FileExistsError):
            archive.freeze(self.source, self.archive)
        with self.assertRaises(FileExistsError):
            archive.restore(self.archive, self.target, expected)
        self.assertEqual(_contents(self.source), original)
        self.assertEqual(_contents(self.target), original)

    def test_damaged_archive_never_creates_target(self):
        expected = archive.freeze(self.source, self.archive)
        with self.archive.open("ab") as stream:
            stream.write(b" ")
        with self.assertRaisesRegex(ValueError, "checksum"):
            archive.restore(self.archive, self.target, expected)
        self.assertFalse(self.target.exists())

    def test_detect_valid_json_changed_during_backup_and_restore(self):
        write_new = worker.write_new

        def mutate_after_copy(path, raw):
            write_new(path, raw)
            with (self.source / "budget.json").open("ab") as stream:
                stream.write(b" ")

        with patch.object(worker, "write_new", side_effect=mutate_after_copy), self.assertRaises(ValueError):
            archive.freeze(self.source, self.archive)
        replacement = self.root / "second.json"
        expected = archive.freeze(self.source, replacement)
        with patch.object(worker, "write_new", side_effect=lambda path, raw: write_new(path, raw + b" ")):
            with self.assertRaises(ValueError):
                archive.restore(replacement, self.target, expected)
        with self.assertRaises(FileExistsError):
            archive.restore(replacement, self.target, expected)

    def test_valid_hash_cannot_authorize_paths_or_missing_and_foreign_files(self):
        archive.freeze(self.source, self.archive)
        original = json.loads(self.archive.read_bytes())["files"]
        missing = {name: raw for name, raw in original.items() if name != "sent.json"}
        ledger = json.loads(original["budget.json"])
        row, = ledger["reservations"].values()
        row["metadata"]["study_plan_sha256"] = "0" * 64
        cases = [missing, {**original, "budget.json": json.dumps(ledger)},
                 {**original, "receipt.json": "{}"}, {**original, "start.json": "{}"},
                 {**original, "../outside.json": "{}"}, {**original, "START.json": "{}"},
                 {**original, "receipt.json": " " * 65536}]
        for index, files in enumerate(cases):
            obj = json.loads(self.archive.read_bytes())
            obj["files"] = files
            raw = json.dumps(obj).encode()
            self.archive.write_bytes(raw)
            checksum = hashlib.sha256(raw).hexdigest()
            with self.subTest(case=index), self.assertRaises(ValueError):
                archive.restore(self.archive, self.target, checksum)
            self.assertFalse(self.target.exists())
        self.assertFalse((self.root / "outside.json").exists())

    def test_archive_must_be_separate_and_source_must_be_exclusive(self):
        with self.assertRaises(ValueError):
            archive.freeze(self.source, self.source / "archive.json")
        (self.source / "budget.json.lock").touch()
        with self.assertRaises(ValueError):
            archive.freeze(self.source, self.archive)
        self.assertFalse(self.archive.exists())

    def test_reject_foreign_hard_link_when_supported(self):
        try:
            (self.root / "another.json").hardlink_to(self.source / "start.json")
        except OSError as error:
            self.skipTest(f"Hard links unavailable: {error.errno}")
        with self.assertRaises(ValueError):
            archive.freeze(self.source, self.archive)
        self.assertFalse(self.archive.exists())
