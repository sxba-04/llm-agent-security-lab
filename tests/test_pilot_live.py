"""Offline checks for serial accounting and launch boundaries. Never send a request."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import pilot_limits, pilot_live as live
from security_lab import batch
from security_lab.budget import BudgetLedger
from security_lab.contracts import BudgetExceeded


class LiveControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ledger = BudgetLedger(self.root / live.LEDGER)
        self.ledger.settle(self.ledger.reserve("0.03"), "0.01")
        self.attempt = "a" * 32
        self.pin = "1" * 64
        self.metadata = {"study_plan_sha256": self.pin, "study_attempt_id": self.attempt, "study_request_index": 1}

    def test_limit_is_enforced_even_with_money_left(self):
        for options in ({"attempt_id": "bad"}, {"max_requests": True}, {"max_requests": 0}):
            with self.assertRaises(ValueError), self.ledger.preflight_study("1", study_plan_sha256=self.pin, **options):
                self.fail("Invalid preflight")
        with self.ledger.preflight_study("1", study_plan_sha256=self.pin, max_requests=1, attempt_id=self.attempt):
            pass
        with self.assertRaises(BudgetExceeded):
            self.ledger.reserve("0.01", {**self.metadata, "study_attempt_id": "b" * 32}, require_existing=True)
        self.ledger.settle(self.ledger.reserve("0.01", self.metadata, require_existing=True), "0.001")
        pilot_limits._require_stop(self.ledger, lambda: self.ledger.reserve(
            "0.01", {**self.metadata, "study_request_index": 2}, require_existing=True))
        restored = BudgetLedger(self.ledger.path)
        with (self.assertRaises(BudgetExceeded),
              restored.preflight_study("1", study_plan_sha256="2" * 64, attempt_id=self.attempt)):
            self.fail("Attempt ID replay under changed plan")

    def test_rejected_plan_or_prior_attempt_cannot_read_the_credential(self):
        folder = self.root / live.ATTEMPT
        plan = {"name": "sample"}
        with (patch.object(live, "WORKSPACE", self.root), patch.object(live, "_key") as load,
              patch.object(live, "_plan", return_value=(plan, {}))):
            with self.assertRaises(ValueError):
                live.execute(Path("."), self.pin, self.pin)
            # Even an internally consistent plan on a fresh checkout cannot
            # replace the single externally pinned study identity.
            with self.assertRaises(ValueError):
                live.execute(Path("."), self.pin, batch.digest(plan))
            folder.mkdir()
            with patch.object(live, "DEV_PLAN_SHA256", batch.digest(plan)), self.assertRaises(ValueError):
                live.execute(Path("."), self.pin, batch.digest(plan))
            load.assert_not_called()

    def test_claim_can_never_be_replaced_or_reissued(self):
        folder = self.root / live.ATTEMPT
        folder.mkdir()
        plan = {"opening_ledger_sha256": "a" * 64}
        batch.write_json_new(folder / "plan.json", plan)
        report = {"plan_sha256": batch.digest(plan), "checks": dict.fromkeys(live.rehearsal.REQUIRED_CHECKS, True),
                  "status": "passed", "preflight_passed": True}
        for change in ({"preflight_passed": 1}, {"checks": {}}, {"status": "failed"}, {"plan_sha256": "b" * 64}):
            with self.assertRaises(ValueError):
                live._claim(folder, plan, self.ledger, self.attempt, {**report, **change})
        self.assertFalse((folder / "start.json").exists())
        with (patch.object(live, "WORKSPACE", self.root),
              patch.object(live.rehearsal, "check_history", return_value=plan["opening_ledger_sha256"])):
            live._claim(folder, plan, self.ledger, self.attempt, report)
            marker = (folder / "start.json").read_bytes()
            with self.assertRaises(FileExistsError):
                live._claim(folder, plan, BudgetLedger(self.ledger.path), "b" * 32, report)
            self.assertEqual((folder / "start.json").read_bytes(), marker)

    def test_source_change_after_handshake_blocks_first_reservation(self):
        plan = live.rehearsal.prepare_plan()
        plan["sender_sources"] = live._sender_sources()
        plan["opening_ledger_sha256"] = "0" * 64
        folder = self.root / live.ATTEMPT
        folder.mkdir()
        batch.write_json_new(folder / "plan.json", plan)
        with (patch.object(live, "WORKSPACE", self.root), patch.object(live, "PilotAudit"),
              patch.object(live, "OpenAIModel") as factory,
              patch.object(live.rehearsal, "check_history", return_value=plan["opening_ledger_sha256"])):
            series = live.Series(folder, plan, self.ledger, [], None, "synthetic")
            series.audit.complete = False
            series.start({"plan_sha256": batch.digest(plan), "checks": dict.fromkeys(live.rehearsal.REQUIRED_CHECKS, True),
                          "status": "passed", "preflight_passed": True})
            with patch.object(live, "_sender_sources", return_value={}), self.assertRaisesRegex(ValueError, "changed"):
                series.exchange({"kind": "request"})
            with self.assertRaisesRegex(ValueError, "No open"):
                series.exchange({"kind": "request"})
            factory.return_value.respond.assert_not_called()
