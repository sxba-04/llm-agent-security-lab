"""Verify the offline series against the files visible at each acknowledgement."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_worker, series_worker as worker
from security_lab.budget import BudgetLedger
from security_lab.contracts import BudgetExceeded, ModelError


def _read(directory):
    return {path.name: json.loads(path.read_bytes()) for path in directory.iterdir()}


class SeriesWorkerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "source"
        http = self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))
        self.addCleanup(http.assert_not_called)

    def test_final_acknowledgement_cannot_create_a_third_response(self):
        stages = []
        with self.assertRaises(SystemExit) as stopped:
            worker.run(self.source, stages.append)
        self.assertEqual(stopped.exception.code, 2)
        self.assertEqual(tuple(stages), worker.STAGES)
        files = _read(self.source)
        attempt = files["start.json"]["attempt_id"]
        self.assertNotEqual(worker.PLAN_SHA256, recovery_worker.PLAN_SHA256)
        self.assertEqual(files["start.json"], {**worker.MARKER, "attempt_id": attempt,
                                               "plan_sha256": worker.PLAN_SHA256})
        ledger = BudgetLedger(self.source / "budget.json")
        balance = ledger.snapshot()
        self.assertEqual(balance["accounted_eur"], "0.004598")
        with self.assertRaises(BudgetExceeded):
            ledger.review_study("0.01", study_plan_sha256=worker.PLAN_SHA256)
        for index, (key, entry) in enumerate(balance["reservations"].items(), 1):
            self.assertEqual(files[f"sent-{index}.json"],
                             {**worker.MARKER, "attempt_id": attempt, "reservation_id": key})
            metadata = entry["metadata"]
            self.assertEqual(metadata["study_request_index"], index)
            self.assertEqual(metadata["study_plan_sha256"], worker.PLAN_SHA256)
            self.assertEqual(metadata["study_attempt_id"], attempt)
            self.assertEqual(entry["reserved_eur"], "0.004562")
            if index < 3:
                usage = files[f"receipt-{index}.json"]["usage"]
                self.assertEqual(usage["reservation_id"], key)
                self.assertEqual(usage["response_id"], f"synthetic-{index}")
                self.assertEqual(usage["estimated_cost_eur"], "0.000018")
        self.assertNotIn("receipt-3.json", files)

    def test_lost_acknowledgement_stops_at_exactly_the_observed_boundary(self):
        # Stage, completed requests, open reservations, simulated sends.
        cases = (("started", 0, 0, 0), ("reserved-1", 0, 1, 0), ("receipt-1", 1, 0, 1),
                 ("reserved-2", 1, 1, 1), ("receipt-2", 2, 0, 2), ("reserved-3", 2, 1, 2),
                 ("sent-3", 2, 1, 3))
        self.assertEqual(tuple(case[0] for case in cases), worker.STAGES)
        for target, completed, pending, sent in cases:
            with self.subTest(stage=target):
                directory = self.root / target
                observed = {}

                def disconnect(stage):
                    if stage == target:
                        observed.update(_read(directory))
                        raise BrokenPipeError

                with self.assertRaises((BrokenPipeError, ModelError)):
                    worker.run(directory, disconnect)
                self.assertEqual(_read(directory), observed)
                self.assertEqual(set(observed), {"start.json", "budget.json",
                                                 *(f"sent-{i + 1}.json" for i in range(sent)),
                                                 *(f"receipt-{i + 1}.json" for i in range(completed))})
                entries = observed["budget.json"]["reservations"]
                self.assertEqual([entry["state"] for entry in entries.values()],
                                 ["settled"] * completed + ["reserved"] * pending)
                with self.assertRaises(SystemExit) as stopped:
                    worker.run(directory, self.fail)
                self.assertEqual(stopped.exception.code, 3)
                self.assertEqual(_read(directory), observed)

    def test_failed_settlement_never_advances_to_receipt_or_next_request(self):
        stages = []
        with (patch.object(BudgetLedger, "settle", side_effect=OSError) as settle,
              self.assertRaisesRegex(ValueError, "settlement failed")):
            worker.run(self.source, stages.append)
        settle.assert_called_once()
        self.assertEqual(stages, ["started", "reserved-1"])
        self.assertEqual(set(_read(self.source)), {"start.json", "budget.json", "sent-1.json"})

    def test_protect_research_workspace(self):
        with patch.object(recovery_worker, "WORKSPACE", self.root), self.assertRaises(ValueError):
            worker.run(self.source, self.fail)
        self.assertFalse(self.source.exists())
