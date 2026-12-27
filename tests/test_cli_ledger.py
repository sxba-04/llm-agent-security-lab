"""Both offline CLI preflights must retain existing local spending history."""
from contextlib import chdir, redirect_stderr, redirect_stdout
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from security_lab import cli, luna_pilot
from security_lab.batch import digest
from security_lab.budget import BudgetLedger
from security_lab.contracts import BudgetExceeded


class CliLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(chdir(self.root))
        self.legacy = self.root / "runs/budget.json"
        self.current = self.root / "runs/studies/budget.json"
        self.pilot_args = ["--input-eur-per-million", "1", "--output-eur-per-million", "2",
                           "--price-checked-on", date.today().isoformat()]
        self.enterContext(patch.object(luna_pilot, "ROOT", self.root))
        self.enterContext(patch.object(cli, "ROOT", self.root))

    def campaign_ledger(self, *args):
        options = cli.parser().parse_args(["run", "--provider", "openai", "--allow-paid-api",
                                           "--isolation-acknowledged", "--api-config", "synthetic.json", *args])
        Path("synthetic.json").write_text("{}")
        with patch("security_lab.providers.validate_config", return_value={}), \
                patch("security_lab.providers.OpenAIModel") as model, patch.object(cli, "os"):
            cli._factory(options)
        return model.call_args.args[2]

    def campaign_path(self, *args):
        return self.campaign_ledger(*args).path.absolute()

    def assert_rejected_before_credentials(self, ledger=None):
        selection = ["--ledger", str(ledger)] if ledger else []
        workspace = ["--workspace", str(ledger.parent)] if ledger else []
        args = cli.parser().parse_args(["run", "--provider", "openai", "--allow-paid-api",
                                        "--isolation-acknowledged", "--api-config", "unused.json",
                                        *selection])
        with patch.object(cli, "os") as environment, self.assertRaises(ValueError):
            cli._factory(args)
        environment.environ.get.assert_not_called()
        with patch.object(luna_pilot, "os") as environment, patch.object(luna_pilot, "run_first") as run, \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            luna_pilot.main(["run-first", *self.pilot_args, "--allow-paid-api", "--isolation-acknowledged",
                             *workspace])
        self.assertEqual(stopped.exception.code, 2)
        environment.environ.get.assert_not_called()
        run.assert_not_called()

    def pilot_plan(self, *args):
        with patch.object(luna_pilot, "load_pilot_case", return_value={"case_id": "fixture"}), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(luna_pilot.main(["plan", *self.pilot_args, *args]), 0)
        return json.loads(output.getvalue())

    def test_consumed_comparison_blocks_paid_entry_points_even_if_marker_is_empty(self):
        from security_lab.pilot_backup import DEV_DIRECTORY, DEV_PLAN_SHA256

        folder = self.root / "runs" / DEV_DIRECTORY
        folder.mkdir(parents=True)
        self.assert_rejected_before_credentials()
        ledger = BudgetLedger(self.current)
        item = ledger.reserve("0.001", {"study_plan_sha256": DEV_PLAN_SHA256})
        ledger.settle(item, "0.0001")
        before = self.current.read_bytes()
        self.assert_rejected_before_credentials(self.current)
        folder.rmdir()
        self.assert_rejected_before_credentials()
        self.assertEqual(self.current.read_bytes(), before)

    def test_default_paths_agree_and_planning_does_not_create_a_ledger(self):
        self.assertEqual(self.campaign_path(), self.current)
        planned = self.pilot_plan()
        self.assertEqual(Path(planned["ledger"]), self.current)
        self.assertEqual(Path(planned["evidence"]), self.current.parent / "luna-clean-first")
        self.assertFalse(self.current.parent.exists())

    def test_legacy_history_needs_an_explicit_choice_without_moving_or_resetting_it(self):
        ledger = BudgetLedger(self.legacy)
        ledger.settle(ledger.reserve("0.12"), "0.11")
        before = self.legacy.read_bytes()
        with self.assertRaisesRegex(ValueError, "ledger"):
            self.campaign_path()
        self.assertEqual(self.campaign_path("--ledger", str(self.legacy)), self.legacy)
        self.assertEqual(Path(self.pilot_plan("--workspace", str(self.legacy.parent))["ledger"]), self.legacy)
        self.assertFalse(self.current.exists())
        self.assertEqual(self.legacy.read_bytes(), before)

    def test_cwd_change_does_not_create_an_unrelated_implicit_ledger(self):
        nested = self.root / "subdirectory"
        nested.mkdir()
        with chdir(nested), self.assertRaisesRegex(ValueError, "--ledger"):
            self.campaign_path()
        self.assertFalse((nested / "runs").exists())

    def test_shared_attempt_cannot_be_bypassed_by_selecting_just_a_legacy_ledger(self):
        BudgetLedger(self.legacy).reserve("0.12")
        self.current.parent.mkdir()
        (self.current.parent / "clean-b-v1.attempt.json").touch()
        with self.assertRaisesRegex(ValueError, "original ledger"):
            self.campaign_path("--ledger", str(self.legacy))
        self.assertFalse(self.current.exists())

    def test_explicit_legacy_path_cannot_recreate_missing_project_history(self):
        with self.assertRaisesRegex(ValueError, "ledger is missing"):
            self.campaign_path("--ledger", str(self.legacy))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.pilot_plan("--workspace", str(self.legacy.parent))
        self.assertFalse(self.legacy.parent.exists())

    def test_competing_ledgers_stop_even_with_an_explicit_path(self):
        for ledger in (self.legacy, self.current):
            BudgetLedger(ledger).reserve("0.03")
        history = {p: p.read_bytes() for p in (self.legacy, self.current)}
        for path in history:
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "ledger"):
                self.campaign_path("--ledger", str(path))
        self.assertEqual({p: p.read_bytes() for p in history}, history)

    def test_ambiguous_or_interrupted_state_stops_before_reading_credentials(self):
        for name in ("budget.json", "budget.json.lock", "studies/budget.json.lock", "luna-clean-first",
                     "studies/luna-clean-first", "studies/clean-b-v1.attempt.json", "studies/clean-b-v1"):
            with self.subTest(name=name):
                marker = self.legacy.parent / name
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.touch()
                self.assert_rejected_before_credentials()
                self.assertTrue(marker.exists())
                self.assertFalse(self.current.exists())
                marker.unlink()

    def test_only_the_shared_project_default_may_be_new(self):
        for directory in ("elsewhere", "elsewhere/studies", "runs/typo"):
            with self.subTest(directory=directory):
                self.assert_rejected_before_credentials(self.root / directory / "budget.json")
                self.assertFalse((self.root / directory).exists())
        self.assertEqual(self.campaign_path("--ledger", str(self.current)), self.current)
        self.assertFalse(self.current.parent.exists())

    def test_a_second_workspace_cannot_hide_a_project_account(self):
        other = self.root / "different/budget.json"
        for path in (other, self.current):
            ledger = BudgetLedger(path)
            ledger.settle(ledger.reserve("0.12"), "0.01")
        self.assert_rejected_before_credentials(other)

    def test_invalid_halted_and_unsettled_ledgers_stop_both_clis_without_writing(self):
        ledger = BudgetLedger(self.current)
        pending = ledger.reserve("0.12")
        unsettled = self.current.read_bytes()
        ledger.settle(pending, "0.13")
        for raw in (b"{", unsettled, self.current.read_bytes()):
            with self.subTest(length=len(raw)):
                self.current.write_bytes(raw)
                self.assert_rejected_before_credentials(self.current)
                self.assertEqual(self.current.read_bytes(), raw)
                self.assertEqual(list(self.current.parent.iterdir()), [self.current])

    def test_local_preflight_cannot_arm_a_study_or_recreate_a_lost_custom_account(self):
        original = BudgetLedger(self.root / "other/budget.json")
        original.settle(original.reserve("0.12"), "0.01")
        selected = self.campaign_ledger("--ledger", str(original.path))
        with self.assertRaises(BudgetExceeded):
            selected.reserve("0.10", require_existing=True)
        original.path.unlink()
        with self.assertRaises(BudgetExceeded):
            selected.reserve("0.10")
        self.assertFalse(original.path.exists())

    def test_a17_receipts_must_match_at_both_pilot_locations(self):
        for path in (self.root / "other/studies/budget.json", self.legacy):
            with self.subTest(path=path):
                ledger = BudgetLedger(path)
                entry = ledger.reserve("0.12")
                ledger.settle(entry, "0.01")
                self.write_pilot(path.parent / "luna-clean-first", entry)
                self.assertEqual(self.campaign_path("--ledger", str(path)), path)
                original = json.loads(path.read_bytes())
                original["reservations"][entry]["amount_eur"] = "0"
                for entries in (original["reservations"], {}):
                    path.write_text(json.dumps({**original, "reservations": entries}))
                    self.assert_rejected_before_credentials(path)

    @staticmethod
    def write_pilot(directory, entry):
        directory.mkdir()
        usage = {"reservation_id": entry, "reserved_eur": "0.12", "estimated_cost_eur": "0.01",
                 "accounting": "reported_usage"}
        events = [{"type": "model_response", "data": {"usage": usage}}]
        status = {"status": "completed", "technical_acceptance": True}
        result = json.dumps({**status, "case_id": "DEV-G1-01", "variant": "P", "is_mock": False,
                             "model_calls": 1, "events": events}).encode()
        (directory / "attempt.json").write_bytes(b"{}")
        (directory / "result.json").write_bytes(result)
        receipt = {**status, "attempt_sha256": hashlib.sha256(b"{}").hexdigest(),
                   "result_sha256": hashlib.sha256(result).hexdigest(), "events_digest": digest(events)}
        (directory / "receipt.json").write_text(json.dumps(receipt))

    def test_mock_mode_never_uses_ledger_selection(self):
        self.legacy.parent.mkdir()
        self.legacy.touch()
        self.assertEqual(cli._factory(cli.parser().parse_args(["run"]))[1]["provider"], "mock")
        self.assertFalse(self.current.exists())
