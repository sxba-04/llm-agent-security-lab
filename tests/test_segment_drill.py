"""Small end-to-end checks for the same barriers, transfer rules and diagnostic restore."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from analysis import large_drill, segment_drill as drill, segment_runs
from security_lab import batch, study


class SegmentDrillTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        (self.root / "outgoing").mkdir()
        self.enterContext(patch.multiple(large_drill, _CASE_COUNT=3, _REPEATS=1, _PART_SIZE=8))
        provenance = batch.provenance()
        for module in (batch, study):
            self.enterContext(patch.object(module, "provenance", return_value=provenance))
        self.files = {}
        self.row = None

    def _confirm(self, index):
        self.files, self.row = drill._checkpoint(self.root, "a" * 32, index, self.files, self.row)

    def test_restore_with_no_old_returns_or_worker(self):
        with patch.object(drill.live_drill, "_receive_copy", lambda path, src, _: shutil.copyfile(src, path)):
            with self.assertRaises(SystemExit):
                segment_runs.run(self.source, self._confirm)
        self.assertEqual(self.row["index"], 13)
        store = self.root / "incoming-07"
        final = self.row["sha256"]
        self.assertEqual(len(list(store.iterdir())), 7)
        target = self.root / "restored"
        with patch.object(batch, "run_batch", side_effect=AssertionError):
            result = drill.verify(store, final, target)
            self.assertEqual(result["recorded_runs"], 24)
            self.assertEqual(result["probe"]["open_reservations"], 1)
            self.assertTrue(result["probe"]["restart_blocked"])
            self.assertEqual(drill._snapshot(target), self.files)
            with self.assertRaises(FileExistsError):
                drill.verify(store, final, target)
            (store / drill.archive.filename(8)).unlink()
            with self.assertRaises(ValueError):
                drill.verify(store, final, self.root / "missing")
            self.assertFalse((self.root / "missing").exists())

    def test_stale_return_stops_at_boundary(self):
        def transfer(path, src, _):
            returned = src if self.row is None else src.parent / self.row["file"]
            shutil.copyfile(returned, path)

        with patch.object(drill.live_drill, "_receive_copy", transfer):
            with self.assertRaisesRegex(ValueError, "checksum"):
                segment_runs.run(self.source, self._confirm)
        self.assertEqual(self.row["index"], 1)
        self.assertFalse((self.root / "confirmed-02.json").exists())
        self.assertEqual(len(list((self.source / "volume/campaigns").iterdir())), 1)

    def test_old_evidence_cannot_be_substituted_at_a_new_base(self):
        with self.assertRaises(ValueError):
            drill._unchanged({"volume/record.json": b"old"}, {"volume/record.json": b"other"}, 3)
        inside_checkout = Path(drill.__file__).resolve().parent / "runs"
        with self.assertRaises(ValueError):
            drill._outside(inside_checkout)
