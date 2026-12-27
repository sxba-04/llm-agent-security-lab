"""Portable integration tests. A stand-in launch never certifies the real OS boundary."""
from contextlib import redirect_stdout
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import comparison_pilot as pilot
from scripts import check_worker_isolation as isolation
from security_lab import pilot_rehearsal as worker
from security_lab.batch import digest, write_json_new
from security_lab.budget import BudgetLedger


class ComparisonPilotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.workspace = base / "restored"
        self.out = base / "offline"
        self.ledger = self.workspace / "studies/budget.json"
        ledger = BudgetLedger(self.ledger)
        ledger.settle(ledger.reserve("0.15"), "0.001")
        self.plan = pilot.prepare_plan()
        self.pin = digest(self.plan)

    def test_missing_pilots_and_unaccounted_reservations_stop_before_claim(self):
        complete = {"state": "completed", "recorded_runs": 12, "reservations": 1,
                    "unpublished_writes": [], "unindexed_campaign_files": []}
        for a17, series in ((set(), complete), ({"a"}, None), ({"a"}, complete)):
            with (patch.object(pilot, "verify_pilot_ledger", return_value=a17),
                  patch.object(pilot, "verify_paid_attempt", return_value=series),
                  self.assertRaisesRegex(ValueError, "Both original pilots")):
                pilot.rehearse(self.workspace, self.out, self.pin, "60")
            self.assertFalse(self.out.exists())

    def test_changed_ledger_between_history_and_claim_never_launches(self):
        with (patch.object(pilot, "check_history", return_value="0" * 64),
              patch.object(isolation, "run_probe") as launch,
              self.assertRaisesRegex(ValueError, "Ledger changed")):
            pilot.rehearse(self.workspace, self.out, self.pin, "60")
        launch.assert_not_called()

    def use_fixture_history(self):
        return patch.object(pilot, "check_history", return_value=hashlib.sha256(self.ledger.read_bytes()).hexdigest())

    def simulate_launch(self, *, rehearsal_dir):
        mounts = isolation._mock_mounts(rehearsal_dir)
        self.assertNotIn(str(self.workspace), mounts)
        self.assertEqual(mounts[-3:], ["--bind", str(rehearsal_dir / "worker"), "/output"])
        with (patch.object(worker, "INPUT", rehearsal_dir / "mock.json"),
              patch.object(worker, "CAMPAIGN", rehearsal_dir / "worker/campaign")):
            worker.run_mock()
        return {"status": "passed", "preflight_passed": True, "checks": dict.fromkeys(pilot.REQUIRED_CHECKS, True)}

    def test_round_trip_restart_and_changed_evidence(self):
        previous = self.ledger.read_bytes()
        with self.use_fixture_history(), patch.object(isolation, "run_probe", side_effect=self.simulate_launch) as launch:
            receipt = pilot.rehearse(self.workspace, self.out, self.pin, "60")
            with self.assertRaises(FileExistsError):
                pilot.rehearse(self.workspace, self.out, self.pin, "60")
            launch.assert_called_once()
        self.assertEqual(self.ledger.read_bytes(), previous)
        self.assertFalse(receipt["paid_run_authorized"])
        self.assertEqual(receipt["recorded_mock_runs"], 96)
        self.assertEqual(receipt["model_api_requests"], 0)
        moved = self.out.rename(self.out.with_name("copy"))
        expected = receipt["receipt_sha256"]
        self.assertEqual(pilot.verify(moved, self.pin, expected), receipt)
        with self.assertRaisesRegex(ValueError, "external receipt"):
            pilot.verify(moved, self.pin, "0" * 64)
        packet = next((moved / "worker/campaign/records").glob("*.json"))
        packet.write_bytes(packet.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            pilot.verify(moved, self.pin, expected)

    def test_failed_or_changed_isolation_never_confirms_report(self):
        mock = pilot.offline_plan(self.plan)
        observation = {"status": "passed", "preflight_passed": True, "program_sha256": self.plan["program_sha256"],
                       "mock_plan_sha256": digest(mock), "checks": dict.fromkeys(pilot.REQUIRED_CHECKS, True)}
        for replacement in ({"preflight_passed": 1}, {"preflight_passed": False}, {"checks": {}}, {"checks": sorted(pilot.REQUIRED_CHECKS)},
                            {"program_sha256": {}}, {"mock_plan_sha256": self.pin},
                            {"checks": {**observation["checks"], "parent_tcp_unreachable": 1}}):
            with self.subTest(field=next(iter(replacement))), self.assertRaises(ValueError):
                pilot._check_observation({**observation, **replacement}, self.plan, mock)
        with self.use_fixture_history(), patch.object(isolation, "run_probe", return_value={"status": "failed", "checks": {}}):
            with self.assertRaisesRegex(ValueError, "isolation"):
                pilot.rehearse(self.workspace, self.out, self.pin, "60")
        self.assertTrue((self.out / "claim.json").is_file())
        self.assertFalse((self.out / "report.json").exists())

    def test_child_rejects_non_mock_or_unpinned_program(self):
        mock = pilot.offline_plan(self.plan)
        changed = copy.deepcopy(mock)
        hashes = changed["provenance"]["source_sha256"]
        hashes["uv.lock"] = "0" * 64
        for index, value in enumerate((self.plan, changed)):
            mock_input = self.workspace / f"mock-{index}.json"
            write_json_new(mock_input, value)
            with (patch.object(worker, "INPUT", mock_input), patch.object(worker, "run_batch") as run,
                  self.assertRaisesRegex(ValueError, "Worker requires")):
                worker.run_mock()
            run.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Missing offline plan"):
            isolation._mock_mounts(self.out)

    def test_incomplete_child_and_invalid_cli_arguments(self):
        mock_input = self.workspace / "mock.json"
        write_json_new(mock_input, pilot.offline_plan(self.plan))
        with (patch.object(worker, "INPUT", mock_input), patch.object(worker, "run_batch", return_value={"state": "stopped"}),
              self.assertRaisesRegex(ValueError, "Incomplete")):
            worker.run_mock()
        with redirect_stdout(io.StringIO()) as stream:
            pilot.main(["plan"])
        self.assertEqual(json.loads(stream.getvalue())["plan_sha256"], self.pin)
        with self.use_fixture_history(), patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as stopped:
            pilot.main(["rehearse", "--workspace", str(self.workspace), "--directory", str(self.out),
                        "--available-eur", "60.01", "--plan-sha256", self.pin])
        self.assertEqual(stopped.exception.code, 2)
        self.assertFalse(self.out.exists())
