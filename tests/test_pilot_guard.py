"""Offline tests with a synthetic local ledger and no provider credentials."""
from concurrent.futures import ProcessPoolExecutor
import copy
import hashlib
import json
import multiprocessing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.comparison_pilot import prepare_plan
from security_lab import pilot_guard as guard
from security_lab.batch import digest
from security_lab.budget import BudgetLedger
from security_lab.cases import load_cases
from security_lab.clean_b import CASE_DIRECTORY
from security_lab.contracts import BudgetExceeded
from security_lab.study import make_plan


def _compete(root, plan, target):
    try:
        guard.claim_rehearsal(root, plan, rehearsal_dir=target, expected_plan_sha256=digest(plan),
                              available_eur="60.00")
        return "claimed"
    except FileExistsError:
        return "blocked"


class PilotGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = prepare_plan()
        cls.pin = digest(cls.plan)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root, self.output = base / "restored", base / "rehearsal"
        self.ledger = BudgetLedger(self.root / "studies/budget.json")
        self.ledger.settle(self.ledger.reserve("0.25"), "0.0012")

    def check(self, available="60.00", spent="0", plan=None):
        return guard.validate_pilot(self.plan if plan is None else plan, expected_plan_sha256=self.pin,
                                    available_eur=available, already_spent_eur=spent)

    def claim(self):
        return guard.claim_rehearsal(self.root, self.plan, rehearsal_dir=self.output,
                                     expected_plan_sha256=self.pin, available_eur="60")

    def test_exact_boundaries_do_not_authorize_or_reserve(self):
        result = self.check(available="6.38", spent="243.62")
        self.assertEqual(result["planned_runs"], 96)
        self.assertEqual(result["cost"]["max_requests"], 1152)
        self.assertEqual(result["cost"]["token_limit_estimate_eur"], "6.3700992")
        self.assertEqual(result["cost"]["aggregate_configured_budget_eur"], "6.38")
        self.assertFalse(result["cost"]["credit_verified"])
        self.assertFalse(result["paid_run_authorized"])
        self.assertFalse(result["main_experiment_approved"])
        self.assertEqual(result["network_requests_made"], 0)
        self.assertFalse(self.output.exists())

    def test_invalid_funds_and_even_fractional_overruns_stop(self):
        for available, spent in (("60.01", "0"), ("6.37999", "0"), ("NaN", "0"),
                                 ("60", "-0.01"), ("60", "243.62000000000000000000000000001")):
            with self.subTest(available=available, spent=spent), self.assertRaises(ValueError):
                self.check(available, spent)

    def test_pin_and_fixed_profile_are_independent(self):
        renamed = dict(self.plan, name="Different plan")
        with self.assertRaisesRegex(ValueError, "independently pinned"):
            self.check(plan=renamed)
        for key, value in (("enabled", True), ("max_requests", 1153), ("run_budget_eur", "6.39"),
                           ("service_tier", "auto"), ("model", "different")):
            changed = copy.deepcopy(self.plan)
            changed["provider_config"][key] = value
            fingerprint = digest(changed)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "disabled"):
                guard.validate_pilot(changed, expected_plan_sha256=fingerprint,
                                     available_eur="60", already_spent_eur="0")

    def test_alternate_catalog_split_and_changed_source_are_rejected(self):
        original = make_plan(load_cases(CASE_DIRECTORY), name="Unrevised", repeats=1,
                             provider_config=guard.PILOT_CONFIG)
        split = make_plan(self.plan["cases"], name="Split", repeats=1, max_part_runs=48,
                          provider_config=guard.PILOT_CONFIG)
        stale = copy.deepcopy(self.plan)
        stale["provenance"]["source_sha256"]["uv.lock"] = "0" * 64
        edited = copy.deepcopy(self.plan)
        edited["cases"][0]["user_request"] += "!"
        for changed in (original, split, stale, edited):
            fingerprint = digest(changed)
            with self.subTest(plan=changed["name"]), self.assertRaises(ValueError):
                guard.validate_pilot(changed, expected_plan_sha256=fingerprint,
                                     available_eur="60", already_spent_eur="0")

    def test_claim_binds_exact_ledger_without_writes_or_replay(self):
        before = self.ledger.path.read_bytes()
        with patch("security_lab.providers._http_transport") as transport:
            result = self.claim()
            transport.assert_not_called()
        self.assertEqual(result["ledger_sha256"], hashlib.sha256(before).hexdigest())
        self.assertEqual(result["ledger_entries"], 1)
        self.assertTrue(result["rehearsal_only"])
        checks = self.check(available="60", spent="0.0012")
        self.assertEqual({key: result[key] for key in checks}, checks)
        self.assertEqual(result["cost"]["declared_already_spent_eur"], "0.0012")
        self.assertEqual(result["plan_sha256"], self.pin)
        self.assertEqual(result["schedule_sha256"], self.plan["parts"][0]["schedule_sha256"])
        self.assertFalse(result["paid_run_authorized"])
        self.assertEqual(json.loads((self.output / "claim.json").read_bytes()), result)
        self.assertEqual(list(self.ledger.path.parent.iterdir()), [self.ledger.path])
        self.assertEqual(self.ledger.path.read_bytes(), before)
        renamed = dict(self.plan, name="Another pinned plan")
        self.assertEqual(_compete(self.root, renamed, self.output), "blocked")

    def test_concurrent_processes_and_fresh_restart(self):
        with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn")) as workers:
            attempts = [workers.submit(_compete, self.root, self.plan, self.output) for _ in range(2)]
            self.assertCountEqual([future.result(timeout=30) for future in attempts], ["claimed", "blocked"])
        with self.assertRaises(FileExistsError):
            self.claim()

    def test_failed_publication_never_reopens_a_claim(self):
        with patch.object(guard, "write_json_new", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.claim()
        self.assertEqual(list(self.output.iterdir()), [])
        with self.assertRaises(FileExistsError):
            self.claim()

    def test_nested_or_linked_output_must_not_modify_originals(self):
        external = self.output
        self.output = self.root / "studies" / "new"
        with self.assertRaisesRegex(ValueError, "outside"):
            self.claim()
        self.assertFalse(self.output.exists())
        if self.root.anchor == "/":
            self.output = Path("/" + str(self.output))
            with self.assertRaisesRegex(ValueError, "outside"):
                self.claim()
            self.assertFalse(self.output.exists())
        try:
            external.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Creating a directory symlink needs platform support")
        self.output = external / "link-target"
        with self.assertRaises(ValueError):
            self.claim()
        self.assertFalse(self.output.exists())

    def test_missing_ledger_is_not_created(self):
        self.ledger.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.claim()
        self.assertFalse(self.ledger.path.exists())
        self.assertFalse(self.output.exists())

    def test_open_reservation_then_previously_billed_plan_prevent_claim(self):
        prior = self.ledger.reserve("0.1", {"study_plan_sha256": self.pin})
        with self.assertRaisesRegex(ValueError, "outstanding"):
            self.claim()
        self.ledger.settle(prior, "0.001")
        with self.assertRaisesRegex(BudgetExceeded, "already records"):
            self.claim()
        self.assertFalse(self.output.exists())

    def test_changed_ledger_snapshot_stops_before_claim(self):
        original = guard.local_ledger

        def append_after_snapshot(root, path):
            self.ledger.settle(self.ledger.reserve("0.01"), "0.002")
            return original(root, path)

        with patch.object(guard, "local_ledger", side_effect=append_after_snapshot), self.assertRaises(ValueError):
            self.claim()
        self.assertFalse(self.output.exists())

    def test_writer_appearing_during_plan_validation_stops_before_claim(self):
        original = guard.validate_pilot

        def lock_during_check(*args, **kwargs):
            self.ledger.lock_path.touch()
            return original(*args, **kwargs)

        with patch.object(guard, "validate_pilot", side_effect=lock_during_check), self.assertRaises(ValueError):
            self.claim()
        self.assertTrue(self.ledger.lock_path.exists())
        self.assertFalse(self.output.exists())
