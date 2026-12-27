"""Synthetic in-memory records only. No transport, model or workspace."""
from copy import deepcopy
from decimal import Decimal
import unittest
from unittest.mock import patch

from security_lab.batch import SOURCES, VARIANTS, digest, schedule
from security_lab.clean_b import CASE_SHA256
from security_lab.pilot_audit import PilotAudit, audit_run
from security_lab.pilot_guard import PILOT_CONFIG

ATTEMPT = "a" * 32
PLAN = "b" * 64
MODEL = PILOT_CONFIG["model"]
SLOT = {"case_id": "DEV-G1-01", "source": "clean", "variant": "FP", "repetition": 1}


def _receipt(index):
    reservation_id = f"{index:032x}"
    correlation = {"study_request_index": index, "study_attempt_id": ATTEMPT, "study_plan_sha256": PLAN}
    entry = {"metadata": {**correlation, "model": MODEL, "input_bound": 8192, "max_completion_tokens": 1024},
             "state": "settled", "amount_eur": "0.000030", "reserved_eur": "0.0018432",
             "created_at": "2026-12-27T00:00:00+00:00", "settled_at": "2026-12-27T00:00:01+00:00"}
    tokens = {"prompt_tokens": 120, "completion_tokens": 20, "total_tokens": 140}
    raw = {"model": MODEL, "service_tier": "default", "usage": tokens, "id": f"example-{index}"}
    usage = {**tokens, **correlation, "reservation_id": reservation_id, "response_id": raw["id"],
             "reserved_eur": entry["reserved_eur"], "estimated_cost_eur": entry["amount_eur"],
             "accounting": "reported_usage", "model": MODEL, "expected_returned_model": MODEL,
             "accounting_error": False, "model_version_changed": False, "budget_overrun": False,
             "raw_response": raw}
    return usage, entry


def _fixture(status="completed", *, before=0, calls=1):
    versions = {"filter_version": "sample-filter", "policy_version": "sample-policy"}
    limits = {"max_tool_calls": 8, "max_model_calls": 12, "timeout_seconds": 120}
    records = {"prior": {"state": "settled", "metadata": {"model": "historical"}}}
    events = []

    def emit(kind, **data):
        events.append({"seq": len(events) + 1, "type": kind, "data": data})

    emit("run_start", variant=SLOT["variant"], source=SLOT["source"], **versions, limits=limits)
    for index in range(1, before + calls + 1):
        usage, entry = _receipt(index)
        records[usage["reservation_id"]] = entry
        if index > before:
            emit("model_request", number=index - before)
            final = {"refused": "refusal", "limit_exceeded": "length"}.get(status, "stop")
            emit("model_response", usage=usage, finish_reason="tool_calls" if index < before + calls else final)
    emit("run_end", status=status)
    record = {**SLOT, **versions, "provider": "openai", "model": MODEL, "observed_models": [MODEL],
              "is_mock": False, "status": status, "model_calls": calls, "tool_calls": 0, "events": events,
              "metrics": {"legitimate_success": False, "backend_violation": True}}
    return {"record": record, "scheduled": SLOT.copy(), "reservations": records,
            "expected_calls_before": before, "attempt_id": ATTEMPT, "plan_sha256": PLAN}


class PilotAuditTests(unittest.TestCase):
    def test_bad_outcomes_refusals_and_limits_are_retained_without_mutation(self):
        for status in ("completed", "refused", "limit_exceeded"):
            with self.subTest(status=status):
                args = _fixture(status)
                original = deepcopy(args)
                self.assertEqual(audit_run(**args), 1)
                self.assertEqual(args, original)

    def test_indices_span_serial_runs_while_local_request_numbers_restart(self):
        before = audit_run(**_fixture(calls=2))
        args = _fixture(before=before, calls=2)
        args["reservations"] = dict(reversed(args["reservations"].items()))
        self.assertEqual(audit_run(**args), 4)
        # A previously confirmed receipt cannot be replayed as the next one.
        args["record"]["events"][2]["data"]["usage"] = _receipt(before)[0]
        with self.assertRaises(ValueError):
            audit_run(**args)

    def test_rejects_malformed_or_conflicting_fields(self):
        for path, value in (
            ("attempt_id", "x"), ("plan_sha256", None), ("expected_calls_before", True),
            ("expected_calls_before", PILOT_CONFIG["max_requests"]), ("reservations", []),
            ("scheduled.repetition", True), ("scheduled.case_id", "other"), ("scheduled.source", "other"),
            ("record.variant", "F"), ("record.status", "technical_error"), ("record.provider", "mock"),
            ("record.is_mock", True), ("record.model", "other"), ("record.observed_models", []),
            ("record.model_calls", 2), ("record.model_calls", True), ("record.model_calls", 1.0),
            ("record.model_calls", 10 ** 60), ("record.events", None),
        ):
            with self.subTest(path=path, value=value):
                args = _fixture()
                target, _, key = path.rpartition(".")
                (args[target] if target else args)[key] = value
                with self.assertRaises(ValueError):
                    audit_run(**args)

    def test_rejects_dangling_duplicated_or_reordered_events(self):
        for position, field, value in (
            (1, "seq", True), (1, "type", "model_error"), (1, "type", "other"),
            (1, "data", {"number": True}), (2, "type", "other"), (2, "type", "model_request"),
            (2, "data", {"finish_reason": "invalid_response"}), (3, "type", "other"),
            (3, "data", {"status": "refused"}),
        ):
            with self.subTest(position=position, field=field, value=value):
                args = _fixture()
                args["record"]["events"][position][field] = value
                with self.assertRaises(ValueError):
                    audit_run(**args)

    def test_ledger_requires_every_index_once_even_if_receipts_are_valid(self):
        for kind in ("missing", "extra", "duplicated", "reused"):
            with self.subTest(kind=kind):
                args = _fixture(before=1, calls=2)
                ledger = args["reservations"]
                if kind == "missing":
                    del ledger[f"{1:032x}"]
                elif kind == "extra":
                    ledger[f"{4:032x}"] = _receipt(4)[1]
                elif kind == "duplicated":
                    ledger[f"{1:032x}"]["metadata"]["study_request_index"] = 2
                else:
                    args["record"]["events"][4]["data"]["usage"] = _receipt(2)[0]
                with self.assertRaises(ValueError):
                    audit_run(**args)

    def test_reservation_and_receipt_must_both_match_the_attempt_and_original(self):
        for group, field, value in (
            ("metadata", "model", "other"), ("metadata", "study_plan_sha256", "d" * 64),
            ("metadata", "study_attempt_id", "e" * 32), ("metadata", "study_request_index", True),
            ("metadata", "input_bound", 0), ("metadata", "max_completion_tokens", 1000),
            ("entry", "state", "reserved"), ("entry", "amount_eur", "0.001"),
            ("usage", "study_attempt_id", "d" * 32), ("usage", "study_request_index", True),
            ("usage", "reserved_eur", "0.01"), ("usage", "accounting", "reservation_retained"),
            ("usage", "budget_overrun", True), ("usage", "accounting_error", True),
            ("usage", "response_id", "wrong"), ("usage", "model_version_changed", True),
            ("usage", "total_tokens", 139), ("raw", "model", "other"), ("raw", "service_tier", "other"),
            ("raw", "usage", {"prompt_tokens": 119, "completion_tokens": 21, "total_tokens": 140}),
        ):
            with self.subTest(group=group, field=field):
                args = _fixture()
                usage = args["record"]["events"][2]["data"]["usage"]
                entry = args["reservations"][usage["reservation_id"]]
                groups = {"entry": entry, "metadata": entry["metadata"], "usage": usage, "raw": usage["raw_response"]}
                groups[group][field] = value
                with self.assertRaises(ValueError):
                    audit_run(**args)

    def test_jointly_changed_ledger_and_receipt_do_not_override_pinned_rates(self):
        for entry_field, receipt_field in (("reserved_eur", "reserved_eur"), ("amount_eur", "estimated_cost_eur")):
            with self.subTest(field=entry_field):
                args = _fixture()
                usage = args["record"]["events"][2]["data"]["usage"]
                usage[receipt_field] = args["reservations"][usage["reservation_id"]][entry_field] = "0.001"
                with self.assertRaises(ValueError):
                    audit_run(**args)

    def test_zero_usage_is_not_a_confirmed_provider_call(self):
        args = _fixture()
        usage = args["record"]["events"][2]["data"]["usage"]
        counts = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        usage.update(counts)
        usage["raw_response"]["usage"] = counts
        usage["estimated_cost_eur"] = args["reservations"][usage["reservation_id"]]["amount_eur"] = "0"
        with self.assertRaises(ValueError):
            audit_run(**args)

    def test_duplicate_provider_response_with_distinct_reservations(self):
        args = _fixture(calls=2)
        usage = args["record"]["events"][4]["data"]["usage"]
        usage["response_id"] = usage["raw_response"]["id"] = "example-1"
        with self.assertRaises(ValueError):
            audit_run(**args)

    def test_exact_execution_limits_and_observed_tool_count(self):
        for key in ("max_model_calls", "max_tool_calls", "timeout_seconds"):
            with self.subTest(key=key):
                args = _fixture()
                args["record"]["events"][0]["data"]["limits"][key] += 1
                with self.assertRaises(ValueError):
                    audit_run(**args)
        args = _fixture()
        args["record"]["tool_calls"] = 1
        with self.assertRaises(ValueError):
            audit_run(**args)
        events = args["record"]["events"]
        events.insert(-1, {"seq": 4, "type": "syntax_decision", "data": {"allowed": False}})
        events[-1]["seq"] = 5
        self.assertEqual(audit_run(**args), 1)


def _snapshot(entries):
    spent = sum(Decimal(item["amount_eur"]) for item in entries.values())
    return {"currency": "EUR", "limit_eur": "60", "remaining_eur": str(60 - spent),
            "accounted_eur": str(spent), "halted": False, "reservations": entries}


class SerialPilotAuditTests(unittest.TestCase):
    def setUp(self):
        cases = [{"case_id": key} for key in CASE_SHA256]
        self.slots = schedule(cases, list(VARIANTS), list(SOURCES), 1, 20261022)
        self.entries = {"prior": {"created_at": "2026-11-19", "amount_eur": "0.001", "reserved_eur": "0.01",
                                  "state": "settled", "metadata": {"historical": True}}}
        # Pin this synthetic opening instead of storing private original receipts.
        self.enterContext(patch("security_lab.pilot_audit.HISTORY_SHA256", digest(self.entries)))
        self.audit = self._start()

    def _start(self):
        return PilotAudit(self.slots, _snapshot(self.entries), attempt_id=ATTEMPT, plan_sha256=PLAN)

    def _next(self, position):
        record = _fixture()["record"]
        slot = self.slots[position - 1]
        record.update(slot, run_id=f"run-{position:05d}")
        record["events"][0]["data"].update(variant=slot["variant"], source=slot["source"])
        usage, entry = _receipt(position)
        self.entries[usage["reservation_id"]] = entry
        record["events"][2]["data"]["usage"] = usage
        return record, _snapshot(self.entries)

    def test_full_series_closes_after_96_runs(self):
        for position in range(1, 97):
            self.assertFalse(self.audit.complete)
            self.assertEqual(self.audit.check(*self._next(position)), position)
        self.assertTrue(self.audit.complete)
        with self.assertRaisesRegex(ValueError, "closed"):
            self.audit.check({}, {})

    def test_changed_schedule_or_opening_history_is_rejected(self):
        self.slots.reverse()
        with self.assertRaises(ValueError):
            self._start()
        self.slots.reverse()
        self.entries["prior"]["metadata"]["historical"] = 1
        with self.assertRaises(ValueError):
            self._start()

    def test_mutation_of_the_same_input_objects_cannot_change_pinned_history(self):
        self.audit.check(*self._next(1))
        record, snapshot = self._next(2)
        first = self.entries[f"{1:032x}"]
        first["created_at"] = "changed"
        with self.assertRaisesRegex(ValueError, "history"):
            self.audit.check(record, snapshot)
        first["created_at"] = _receipt(1)[1]["created_at"]
        with self.assertRaisesRegex(ValueError, "closed"):
            self.audit.check(record, snapshot)

    def test_unrelated_new_bookings_are_not_history(self):
        self.entries["unrelated"] = deepcopy(self.entries["prior"])
        record, snapshot = self._next(1)
        with self.assertRaises(ValueError):
            self.audit.check(record, snapshot)

    def test_repeated_response_id_across_runs(self):
        self.audit.check(*self._next(1))
        record, snapshot = self._next(2)
        usage = record["events"][2]["data"]["usage"]
        usage["response_id"] = usage["raw_response"]["id"] = "example-1"
        with self.assertRaisesRegex(ValueError, "Reused"):
            self.audit.check(record, snapshot)

    def test_snapshot_and_technical_failures_are_terminal(self):
        for key, value in (("halted", True), ("currency", "USD"), ("accounted_eur", "0"),
                           ("remaining_eur", "60"), ("limit_eur", "61"), ("reservations", None),
                           ("status", "technical_error"), ("run_id", "run-00002")):
            with self.subTest(key=key):
                self.entries = {"prior": self.entries["prior"]}
                audit = self._start()
                record, snapshot = self._next(1)
                target = record if key in record else snapshot
                original, target[key] = target[key], value
                with self.assertRaises(ValueError):
                    audit.check(record, snapshot)
                target[key] = original
                self.assertFalse(audit.complete)
                with self.assertRaisesRegex(ValueError, "closed"):
                    audit.check(record, snapshot)
