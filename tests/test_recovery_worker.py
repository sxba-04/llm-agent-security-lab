"""In-process fault tests for the synthetic child, including controller loss."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import recovery_worker as worker
from security_lab.budget import BudgetLedger
from security_lab.contracts import BudgetExceeded


class RecoveryWorkerTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        http = self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))
        self.addCleanup(http.assert_not_called)

    def _disconnect(self, path, checkpoint, data=b""):
        output = StringIO()
        with (TextIOWrapper(BytesIO(data)) as pipe, patch("sys.stdin", pipe),
              redirect_stdout(output), self.assertRaises(SystemExit) as stopped):
            worker.run(path, checkpoint)
        self.assertEqual(stopped.exception.code, 2)
        self.assertEqual(output.getvalue(), f"{checkpoint} {os.getpid()}\n")
        return {p.name: json.loads(p.read_bytes()) for p in path.iterdir()}

    def test_controller_eof_never_advances_to_the_next_operation(self):
        stages = {"started": (None, False, False), "reserved": ("reserved", False, False),
                  "sent": ("reserved", True, False), "settled": ("settled", True, False),
                  "receipt": ("settled", True, True)}
        self.assertEqual(tuple(stages), worker.CHECKPOINTS)
        for stage, (state, sent, receipt) in stages.items():
            with self.subTest(stage=stage):
                path = self.root / stage
                files = self._disconnect(path, stage)
                self.assertIs(files["start.json"]["engineering_only"], True)
                self.assertEqual("sent.json" in files, sent)
                self.assertEqual("receipt.json" in files, receipt)
                entries = files["budget.json"]["reservations"]
                self.assertEqual([e["state"] for e in entries.values()], [state] if state else [])
                if entries:
                    # Check the durable ledger using a new instance with no in-memory claim.
                    ledger = BudgetLedger(path / "budget.json")
                    with self.assertRaises(BudgetExceeded):
                        ledger.review_study("0.01", study_plan_sha256=worker.PLAN_SHA256)

    def test_input_cannot_resume_a_paused_worker_and_another_stage_cannot_reuse_it(self):
        path = self.root / "claimed"
        files = self._disconnect(path, "reserved", b"continue\n")
        self.assertEqual(set(files), {"start.json", "budget.json"})
        with patch.object(worker, "OpenAIModel") as model, self.assertRaises(SystemExit) as stopped:
            worker.run(path, "receipt")
        self.assertEqual(stopped.exception.code, 3)
        model.assert_not_called()
        self.assertEqual(files, {p.name: json.loads(p.read_bytes()) for p in path.iterdir()})

    def test_settlement_failure_never_signals_a_settled_checkpoint(self):
        path = self.root / "fault"
        output = StringIO()
        with (patch.object(BudgetLedger, "settle", side_effect=OSError) as settle, redirect_stdout(output),
              self.assertRaisesRegex(ValueError, "settlement failed")):
            worker.run(path, "settled")
        settle.assert_called_once()
        self.assertEqual(output.getvalue(), "")
        self.assertTrue((path / "sent.json").is_file())
        self.assertFalse((path / "receipt.json").exists())
        entries = json.loads((path / "budget.json").read_bytes())["reservations"]
        self.assertEqual([e["state"] for e in entries.values()], ["reserved"])

    def test_interrupted_receipt_does_not_repeat_or_undo_a_settled_request(self):
        path = self.root / "torn"
        write = worker.write_new

        def partial_receipt(target, raw):
            if target.name == "receipt.json":
                write(target, raw[:1])
                raise OSError("Interrupted receipt")
            write(target, raw)

        with (patch.object(worker, "write_new", side_effect=partial_receipt) as publish,
              self.assertRaisesRegex(OSError, "Interrupted receipt")):
            worker.run(path, "receipt")
        self.assertEqual([call.args[0].name for call in publish.call_args_list],
                         ["budget.json", "start.json", "sent.json", "receipt.json"])
        with self.assertRaises(SystemExit) as stopped:
            worker.run(path, "receipt")
        self.assertEqual(stopped.exception.code, 3)
        self.assertEqual((path / "receipt.json").read_bytes(), b"{")
        entry, = BudgetLedger(path / "budget.json").review_local().values()
        self.assertEqual(entry["amount_eur"], "0.000018")

    def test_invalid_stage_and_exclusive_output(self):
        path = self.root / "new"
        with self.assertRaises(ValueError):
            worker.run(path, "unknown")
        self.assertFalse(path.exists())
        worker.write_new(path, b"original")
        with self.assertRaises(FileExistsError):
            worker.write_new(path, b"replacement")
        self.assertEqual(path.read_bytes(), b"original")
