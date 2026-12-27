"""Read-only receipt checks at the boundary between two serial DEV runs.

Amounts are local estimates at the pinned rates, not provider invoices.
Neither task success nor any semantic rating is a condition for continuation.
"""
from copy import deepcopy
import re

from .batch import SOURCES, VARIANTS, digest
from .budget import BudgetLedger, PROJECT_CEILING_EUR, _validate_entry, estimated_token_cost, euros
from .clean_b_evidence import _receipt_ids, _verify_study_request
from .comparisons import execution_evidence
from .evaluation import VALID_STATUSES
from .pilot_guard import PILOT_CAP_EUR, PILOT_CONFIG
from .providers import _valid_reported_usage

# Canonical JSON digests of the 96 planned slots and the 32 restored A17/B
# reservations. The latter is not the byte hash of the entire budget file.
SCHEDULE_SHA256 = "e13e127f77f88a6a8898e62b5d1f30406a9091907636592ee1a4d9819996a647"
HISTORY_SHA256 = "512bf59b16b235431611dbc6b20f6833dbe333540251d6c9067170e0ed5972d5"
_CALL_LIMIT = 12
_MALFORMED = (AttributeError, IndexError, KeyError, TypeError, ArithmeticError, RecursionError)


def _attempt_entries(reservations: dict, attempt_id: str, plan_sha256: str, total: int) -> dict:
    selected = {}
    indices = set()
    for key, entry in reservations.items():
        metadata = entry.get("metadata", {})
        if (metadata.get("study_plan_sha256") != plan_sha256
                and metadata.get("study_attempt_id") != attempt_id):
            continue  # Historical entries are verified separately before the attempt.
        index = metadata["study_request_index"]
        if (metadata["study_plan_sha256"] != plan_sha256 or metadata["study_attempt_id"] != attempt_id
                or metadata["model"] != PILOT_CONFIG["model"] or entry["state"] != "settled"
                or type(index) is not int or index in indices or not 1 <= index <= total
                or not re.fullmatch(r"[a-f0-9]{32}", key)):
            raise ValueError("Invalid or unsettled pilot reservation sequence")
        selected[key] = entry
        indices.add(index)
    if len(indices) != total:
        raise ValueError("Missing pilot reservations")
    return selected


def _check_response(usage: dict, entry: dict) -> None:
    raw = usage["raw_response"]
    expected = PILOT_CONFIG["expected_returned_model"]
    if (usage["accounting"] != "reported_usage" or usage["accounting_error"] is not False
            or usage["budget_overrun"] is not False or usage["model_version_changed"] is not False
            or usage["expected_returned_model"] != expected or usage["model"] != expected
            or raw["model"] != expected or raw["service_tier"] != PILOT_CONFIG["service_tier"]
            or usage["response_id"] != raw["id"] or not isinstance(raw["id"], str) or not raw["id"].strip()):
        raise ValueError("Unconfirmed pilot model, service tier or settlement")
    if (not _valid_reported_usage(usage) or usage["total_tokens"] == 0 or not _valid_reported_usage(raw["usage"])
            or any(usage[k] != raw["usage"][k] for k in ("prompt_tokens", "completion_tokens", "total_tokens"))):
        raise ValueError("Pilot token counts differ from the original response")

    bound = entry["metadata"]["input_bound"]
    limit = entry["metadata"]["max_completion_tokens"]
    if (type(bound) is not int or not 0 < bound <= PILOT_CONFIG["max_input_tokens"]
            or type(limit) is not int or limit != PILOT_CONFIG["max_completion_tokens"]
            or usage["prompt_tokens"] > bound or usage["completion_tokens"] > limit):
        raise ValueError("Invalid pilot token bounds")
    rates = euros(PILOT_CONFIG["input_eur_per_million"]), euros(PILOT_CONFIG["output_eur_per_million"])
    if (estimated_token_cost(bound, limit, *rates) != euros(entry["reserved_eur"])
            or estimated_token_cost(usage["prompt_tokens"], usage["completion_tokens"], *rates)
            != euros(entry["amount_eur"], allow_zero=True)):
        raise ValueError("Pilot settlement differs from the configured rates")


def _ordered_receipts(record: dict) -> list[dict]:
    events = record["events"]
    if any(type(e["seq"]) is not int or e["seq"] != seq for seq, e in enumerate(events, 1)):
        raise ValueError("Broken pilot event sequence")
    # Tool actions and context exposures can occur between paid events.
    kinds = {"run_start", "model_request", "model_response", "run_end", "model_error", "cancelled"}
    stream = [e for e in events if e["type"] in kinds]
    # The archive declares the count. It must not size an allocation or drive a loop.
    if (len(stream) > 2 * (_CALL_LIMIT + 1) or len(stream) != 2 + 2 * record["model_calls"]
            or stream[0]["type"] != "run_start" or stream[-1]["type"] != "run_end"):
        raise ValueError("Incomplete or interrupted pilot event stream")
    if any(stream[0]["data"][key] != record[key] for key in ("variant", "source")):
        raise ValueError("Pilot start event differs from the recorded condition")
    if events[-1]["type"] != "run_end" or events[-1]["data"]["status"] != record["status"]:
        raise ValueError("Inconsistent pilot outcome")
    receipts = []
    pairs = zip(stream[1:-1:2], stream[2:-1:2], strict=True)
    for index, (request, reply) in enumerate(pairs, 1):
        if request["type"] != "model_request" or reply["type"] != "model_response":
            raise ValueError("Incomplete or interrupted pilot event stream")
        number = request["data"]["number"]
        response = reply["data"]
        if type(number) is not int or number != index or response["finish_reason"] == "invalid_response":
            raise ValueError("Unexpected pilot request number or invalid response")
        receipts.append(response["usage"])
    return receipts


def _validate_record(record: dict, scheduled: dict) -> None:
    if (not isinstance(scheduled["case_id"], str) or not scheduled["case_id"]
            or scheduled["source"] not in SOURCES or scheduled["variant"] not in VARIANTS
            or type(scheduled["repetition"]) is not int or scheduled["repetition"] != 1
            or type(record["repetition"]) is not int
            or any(record[k] != scheduled[k] for k in ("case_id", "variant", "source", "repetition"))):
        raise ValueError("Pilot run differs from the scheduled condition")
    fingerprint, values, _, _ = execution_evidence(record)
    if (not fingerprint or record["status"] not in VALID_STATUSES or record["is_mock"] is not False
            or record["provider"] != "openai" or record["model"] != PILOT_CONFIG["model"]
            or record["observed_models"] != [PILOT_CONFIG["expected_returned_model"]]
            or (values["max_tool_calls"], values["max_model_calls"], values["timeout_seconds"]) != (8, _CALL_LIMIT, 120)
            or type(record["model_calls"]) is not int or not 1 <= record["model_calls"] <= _CALL_LIMIT
            or type(record["tool_calls"]) is not int or not 0 <= record["tool_calls"] <= values["max_tool_calls"]
            or record["tool_calls"] != sum(e["type"] == "syntax_decision" for e in record["events"])):
        raise ValueError("Missing or invalid pilot execution evidence")


def _validate_identity(attempt_id: str, plan_sha256: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{32}", attempt_id) or not re.fullmatch(r"[a-f0-9]{64}", plan_sha256):
        raise ValueError("Invalid pilot audit identity")


def audit_run(record: dict, scheduled: dict, *, expected_calls_before: int, reservations: dict,
              attempt_id: str, plan_sha256: str) -> int:
    """Return the confirmed call count, using the ledger snapshot immediately after this run.

    Supply the previous return value (initially zero) and an independently pinned
    schedule entry. The caller verifies the file hashes and immutable ledger history.
    Never pass a final ledger with later bookings to earlier runs.
    """
    try:
        _validate_identity(attempt_id, plan_sha256)
        if type(expected_calls_before) is not int or expected_calls_before < 0:
            raise ValueError("Invalid prior call count")
        _validate_record(record, scheduled)
        receipts = _ordered_receipts(record)
        total = expected_calls_before + len(receipts)
        if total > PILOT_CONFIG["max_requests"]:
            raise ValueError("Pilot request limit exceeded")
        selected = _attempt_entries(reservations, attempt_id, plan_sha256, total)
        # Reuse the shared receipt ID, reservation and settlement comparisons.
        _receipt_ids([record], selected)
        if len({usage["response_id"] for usage in receipts}) != len(receipts):
            raise ValueError("Duplicate provider response in the same pilot run")
        for index, usage in enumerate(receipts, expected_calls_before + 1):
            entry = selected[usage["reservation_id"]]
            _verify_study_request(usage, entry["metadata"], index)
            _check_response(usage, entry)
        return total
    except _MALFORMED:
        raise ValueError("Malformed pilot audit evidence") from None


def _snapshot_entries(snapshot: dict, limit) -> dict:
    if snapshot["currency"] != "EUR" or snapshot["halted"] is not False or euros(snapshot["limit_eur"]) != limit:
        raise ValueError("Halted or changed pilot ledger")
    entries = snapshot["reservations"]
    for entry in entries.values():
        _validate_entry(entry, halted=False)
        if entry["state"] != "settled":
            raise ValueError("Outstanding pilot reservation")
    remaining = euros(snapshot["remaining_eur"], allow_zero=True)
    if (BudgetLedger._total(snapshot) != euros(snapshot["accounted_eur"], allow_zero=True)
            or BudgetLedger._total(snapshot, extra=remaining) != limit):
        raise ValueError("Inconsistent pilot ledger totals")
    return entries


class PilotAudit:
    """Single serial audit of durable records and full BudgetLedger.snapshot() values.

    No writes, retries or resumption. File integrity and start authorization are
    separate responsibilities. A failed check permanently closes this instance.
    """

    def __init__(self, schedule: list[dict], initial_snapshot: dict, *, attempt_id: str, plan_sha256: str):
        try:
            _validate_identity(attempt_id, plan_sha256)
            self._schedule = deepcopy(schedule)
            if len(schedule) != 96 or digest(self._schedule) != SCHEDULE_SHA256:
                raise ValueError("Pilot schedule differs from the pinned 96 positions")
            self._limit = euros(initial_snapshot["limit_eur"])
            entries = _snapshot_entries(initial_snapshot, self._limit)
            if (digest(entries) != HISTORY_SHA256 or self._limit > PROJECT_CEILING_EUR
                    or euros(initial_snapshot["remaining_eur"], allow_zero=True) < PILOT_CAP_EUR):
                raise ValueError("Changed pilot opening balance or insufficient room")
            _attempt_entries(entries, attempt_id, plan_sha256, 0)
            self._history = {key: digest(value) for key, value in entries.items()}
        except _MALFORMED:
            raise ValueError("Malformed pilot opening evidence") from None
        self._attempt_id, self._plan_sha256 = attempt_id, plan_sha256
        self._seen: set[str] = set()
        self._position = 0
        self._stopped = False

    @property
    def complete(self) -> bool:
        return self._position == len(self._schedule)

    def check(self, record: dict, snapshot: dict) -> int:
        """Check exactly the next persisted run and return cumulative confirmed calls."""
        if self._stopped or self.complete:
            raise ValueError("Pilot audit is closed")
        self._stopped = True
        try:
            entries = _snapshot_entries(snapshot, self._limit)
            current = {key: digest(value) for key, value in entries.items()}
            if (self._history.items() - current.items()
                    or len(current) - len(self._history) != record["model_calls"]):
                raise ValueError("Changed pilot history or unrelated bookings")
            if record["run_id"] != f"run-{self._position + 1:05d}":
                raise ValueError("Unexpected pilot run ID")
            total = audit_run(record, self._schedule[self._position], expected_calls_before=len(self._seen),
                              reservations=entries, attempt_id=self._attempt_id, plan_sha256=self._plan_sha256)
            ids = {e["data"]["usage"]["response_id"] for e in record["events"] if e["type"] == "model_response"}
            if self._seen.intersection(ids):
                raise ValueError("Reused provider response across pilot runs")
        except _MALFORMED:
            raise ValueError("Malformed pilot snapshot or run") from None
        self._history = current
        self._seen.update(ids)
        self._position += 1
        self._stopped = False
        return total
