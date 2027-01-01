"""Small three-part study with the same barriers and real mock evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import large_drill, segment_runs
from security_lab import batch, study


class SegmentRunTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(large_drill, _CASE_COUNT=3, _REPEATS=1, _PART_SIZE=8))
        provenance = batch.provenance()
        for module in (batch, study):
            self.enterContext(patch.object(module, "provenance", return_value=provenance))

    def test_all_barriers_and_separate_incomplete_run(self):
        observed = []

        def confirm(index):
            with patch.object(batch, "run_batch", side_effect=AssertionError):
                if index > 6 and index < 13:
                    observed.append(segment_runs.check_probe(self.root, index)["stage"])
                    return
                result = segment_runs.check(self.root, index)
            runs = min(index, 6) * 4
            self.assertEqual(result["recorded_runs"], runs)
            self.assertEqual(result["synthetic_files"], runs * 36)
            self.assertEqual(result["model_api_requests"], 0)
            self.assertEqual(result["report_sha256"] is None, index < 6)
            if index <= 6:
                self.assertIsNone(result["probe"])
                observed.append(index)
                return
            probe = result["probe"]
            self.assertEqual((probe["simulated_sends"], probe["receipts"], probe["open_reservations"]), (3, 2, 1))
            self.assertEqual((probe["completed_runs"], probe["incomplete_runs"]), (1, 1))
            self.assertTrue(probe["restart_blocked"] and probe["other_plan_blocked"])
            observed.append(probe["stage"])

        with self.assertRaises(SystemExit) as stopped:
            segment_runs.run(self.root, confirm)
        self.assertEqual(stopped.exception.code, 2)
        self.assertEqual(observed, [1, 2, 3, 4, 5, 6, "started", "reserved-1", "receipt-1",
                                    "reserved-2", "receipt-2", "reserved-3", "sent-3"])

    def test_invalid_prefix_does_not_authorize_another_block(self):
        def reject(index):
            self.assertEqual(index, 1)
            with self.assertRaises(ValueError):
                segment_runs.check(self.root, 2)
            receipt = self.root / "volume/studies/synthetic-volume/receipt-0001.json"
            receipt.write_bytes(b"{}")
            segment_runs.check(self.root, index)

        with self.assertRaisesRegex(ValueError, "placeholder"):
            segment_runs.run(self.root, reject)
        self.assertFalse((self.root / "probe").exists())
        self.assertFalse((self.root / "volume/campaigns/part-01/records/run-00005.json").exists())
        with self.assertRaises(ValueError):
            segment_runs.run(self.root, reject)
