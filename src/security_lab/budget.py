"""Conservative local EUR accounting, not a provider-side invoice guarantee.

Use one persistent ledger on one execution machine. Independent copies on other
machines or requests made outside this application are not covered. Unknown
request outcomes keep their reservation until manually reconciled with billing.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Context, Decimal, DivisionByZero, Inexact, InvalidOperation, Overflow, localcontext
import json
import os
from pathlib import Path
import re
from typing import Any, Iterator
from uuid import uuid4

from .contracts import BudgetExceeded

PROJECT_CEILING_EUR = Decimal("250")

# Bound both sides of the decimal point. The extra 32 places cover the
# carry from summing even a container of sys.maxsize entries. Never inherit
# a caller's rounding precision for a spending decision.
_PLACES = 4096
_MONEY = Context(prec=2 * _PLACES + 32, traps=[InvalidOperation, DivisionByZero, Overflow, Inexact])


def estimated_token_cost(input_tokens: int, output_tokens: int, input_rate: Decimal,
                         output_rate: Decimal) -> Decimal:
    """Local EUR estimate at the configured rates per million tokens."""
    if any(type(n) is not int or n < 0 for n in (input_tokens, output_tokens)):
        raise ValueError("Token counts must be nonnegative integers")
    with localcontext(_MONEY):
        cost = (input_tokens * euros(input_rate) + output_tokens * euros(output_rate)) / Decimal(1_000_000)
    return euros(cost, allow_zero=True)


def euros(value: Any, *, allow_zero: bool = False) -> Decimal:
    if type(value) not in (str, Decimal, int, float):
        raise ValueError("EUR amount must be a finite number")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("EUR amount must be a finite number") from None
    if not amount.is_finite() or amount < 0 or (not allow_zero and amount == 0):
        raise ValueError("EUR amount must be positive" if not allow_zero else "EUR amount must be nonnegative")
    if amount.adjusted() >= _PLACES or amount.as_tuple().exponent < -_PLACES:
        raise ValueError("EUR amount outside supported decimal range")
    return amount


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate ledger field")
    return result


def _history(reservations: dict) -> str:
    # A detached, typed snapshot also distinguishes JSON true from 1.
    return json.dumps(reservations, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _validate_entry(entry: dict, halted: bool) -> None:
    if (not isinstance(entry, dict) or entry.get("state") not in {"reserved", "settled"}
            or not isinstance(entry.get("created_at"), str)):
        raise ValueError
    # All writers store money as text. Never round a JSON number through
    # a binary float when restoring an old balance.
    if not isinstance(entry["amount_eur"], str) or not isinstance(entry["reserved_eur"], str):
        raise ValueError
    amount = euros(entry["amount_eur"], allow_zero=True)
    reserved = euros(entry["reserved_eur"])
    if (entry["state"] == "reserved" and amount != reserved) or (amount > reserved and not halted):
        raise ValueError


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


class BudgetLedger:
    """Atomic reservations protected by a cross-process exclusive lock file.

    A stale lock is never silently removed: inspect/reconcile after a process
    crash. Every pending reservation counts fully against the configured cap.
    """

    def __init__(self, path: str | Path, limit_eur: Any = 250,
                 request_limit_eur: Any = 1.0):
        self.path = Path(path)
        self.limit = euros(limit_eur)
        self.request_limit = euros(request_limit_eur)
        if self.limit > PROJECT_CEILING_EUR:
            raise ValueError("Project budget must not exceed EUR 250")
        if self.request_limit > self.limit:
            raise ValueError("Per-request limit exceeds project limit")
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._verified_history: str | None = None
        self._study_plan: str | None = None
        self._study_attempt: str | None = None
        self._study_max_requests: int | None = None
        self._study_ceiling = self.limit

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise BudgetExceeded("Budget ledger is locked; inspect concurrent or interrupted execution") from None
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(str(os.getpid()))
                handle.flush()
                os.fsync(handle.fileno())
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def _load(self, *, require_existing: bool = False) -> dict[str, Any]:
        require_existing = require_existing or self._verified_history is not None
        if require_existing and (self.path.is_symlink() or not self.path.is_file()):
            raise BudgetExceeded("The study needs the existing project ledger")
        if not require_existing and not self.path.exists():
            return {"schema_version": 1, "currency": "EUR", "halted": False, "reservations": {}}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
            if (not isinstance(value, dict) or type(value.get("schema_version")) is not int or value["schema_version"] != 1
                    or value.get("currency") != "EUR" or type(value.get("halted")) is not bool
                    or not isinstance(value.get("reservations"), dict)):
                raise ValueError
            for entry in value["reservations"].values():
                _validate_entry(entry, value["halted"])
            if self._verified_history is not None and _history(value["reservations"]) != self._verified_history:
                raise BudgetExceeded("Verified ledger entries changed; reconcile before continuing")
            return value
        except (OSError, ValueError, KeyError, TypeError):
            raise BudgetExceeded("Budget ledger is unreadable or invalid; reconcile it before further requests") from None

    def _save(self, value: dict[str, Any]) -> None:
        temporary = self.path.with_name(self.path.name + "." + uuid4().hex + ".tmp")
        history = _history(value["reservations"]) if self._verified_history is not None else None
        try:
            descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            _sync_directory(self.path.parent)
            self._verified_history = history
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _total(value: dict[str, Any], *, extra: Decimal = Decimal("0")) -> Decimal:
        with localcontext(_MONEY):
            return sum((euros(item["amount_eur"], allow_zero=True)
                        for item in value["reservations"].values()), extra)

    def _review_existing(self, cap: Decimal) -> dict[str, dict]:
        value = self._load(require_existing=True)
        if value["halted"] or self._total(value, extra=cap) > self.limit:
            raise BudgetExceeded("Project ledger is halted or lacks room for the requested budget")
        for entry in value["reservations"].values():
            if entry["state"] != "settled" or not isinstance(entry.get("metadata", {}), dict):
                raise BudgetExceeded("Reconcile outstanding or unreadable ledger reservations before continuing")
        return value["reservations"]

    def review_local(self) -> dict[str, dict]:
        """Pin a published ledger for local use, without writes or a study authorization."""
        reservations = self._review_existing(Decimal("0"))
        self._verified_history = _history(reservations)
        return reservations

    def review_study(self, run_budget_eur: Any, *, study_plan_sha256: str) -> dict[str, dict]:
        """Check one published ledger snapshot without creating files or reserving funds."""
        cap = euros(run_budget_eur)
        if not isinstance(study_plan_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", study_plan_sha256):
            raise ValueError("Study billing requires a SHA-256 plan digest")
        reservations = self._review_existing(cap)
        if any(entry.get("metadata", {}).get("study_plan_sha256") == study_plan_sha256 for entry in reservations.values()):
            raise BudgetExceeded("The ledger already records a request for this study plan")
        return reservations

    @contextmanager
    def preflight_study(self, run_budget_eur: Any, *, study_plan_sha256: str,
                        attempt_id: str | None = None, max_requests: int | None = None) -> Iterator[dict[str, dict]]:
        """Expose validated reservations under lock and pin them after a successful claim."""
        if attempt_id is not None and (not isinstance(attempt_id, str) or not re.fullmatch(r"[a-f0-9]{32}", attempt_id)):
            raise ValueError("Invalid study attempt ID")
        if max_requests is not None and (type(max_requests) is not int or max_requests < 1):
            raise ValueError("Invalid study request limit")
        with self._locked():
            if self._study_plan is not None:
                raise BudgetExceeded("This ledger instance already has a study claim")
            cap = euros(run_budget_eur)
            reservations = self.review_study(cap, study_plan_sha256=study_plan_sha256)
            if attempt_id and any(e.get("metadata", {}).get("study_attempt_id") == attempt_id for e in reservations.values()):
                raise BudgetExceeded("The ledger already records this study attempt")
            yield deepcopy(reservations)
            self._verified_history = _history(reservations)
            self._study_ceiling = self._total({"reservations": reservations}, extra=cap)
            self._study_plan = study_plan_sha256
            self._study_attempt = attempt_id
            self._study_max_requests = max_requests

    def _check_study(self, reservations: dict, metadata: dict | None, require_existing: bool) -> None:
        if self._study_plan is None:
            if require_existing:
                raise BudgetExceeded("Study ledger has not passed its start preflight")
            return
        if not require_existing or not isinstance(metadata, dict) or metadata.get("study_plan_sha256") != self._study_plan:
            raise BudgetExceeded("Reservation differs from the approved study plan")
        attempt = metadata.get("study_attempt_id")
        index = metadata.get("study_request_index")
        if self._study_max_requests is not None and (type(index) is not int or index > self._study_max_requests):
            raise BudgetExceeded("Study request limit exceeded")
        if self._study_attempt is not None and attempt != self._study_attempt:
            raise BudgetExceeded("Reservation belongs to a different study attempt")
        prior = [entry["metadata"] for entry in reservations.values()
                 if entry.get("metadata", {}).get("study_plan_sha256") == self._study_plan]
        if (not isinstance(attempt, str) or not re.fullmatch(r"[0-9a-f]{32}", attempt)
                or type(index) is not int or index != len(prior) + 1
                or (prior and prior[0]["study_attempt_id"] != attempt)):
            raise BudgetExceeded("Reservation differs from the approved study attempt or request order")

    def reserve(self, amount_eur: Any, metadata: dict[str, Any] | None = None, *, require_existing: bool = False) -> str:
        amount = euros(amount_eur)
        if amount > self.request_limit:
            raise BudgetExceeded("Request reservation exceeds the per-request EUR limit")
        with self._locked():
            value = self._load(require_existing=require_existing)
            self._check_study(value["reservations"], metadata, require_existing)
            if value["halted"]:
                raise BudgetExceeded("Budget ledger is halted after an accounting overrun; reconcile first")
            if self._verified_history is not None and any(entry["state"] != "settled" for entry in value["reservations"].values()):
                raise BudgetExceeded("Reconcile outstanding reservations before another request")
            if self._total(value, extra=amount) > self._study_ceiling:
                raise BudgetExceeded("Request reservation would exceed the configured project or study budget")
            reservation_id = uuid4().hex
            if reservation_id in value["reservations"]:
                raise BudgetExceeded("Duplicate reservation identifier")
            value["reservations"][reservation_id] = {
                "amount_eur": str(amount), "reserved_eur": str(amount), "state": "reserved",
                "created_at": datetime.now(timezone.utc).isoformat(), "metadata": metadata or {},
            }
            self._save(value)
            return reservation_id

    def settle(self, reservation_id: str, actual_eur: Any) -> bool:
        """Record known usage; an overrun is preserved and halts future requests."""
        actual = euros(actual_eur, allow_zero=True)
        with self._locked():
            value = self._load()
            entry = value["reservations"].get(reservation_id)
            if entry is None or entry["state"] != "reserved":
                raise BudgetExceeded("Unknown or already settled budget reservation")
            within = actual <= euros(entry["reserved_eur"])
            entry["amount_eur"] = str(actual)
            entry["state"] = "settled"
            entry["settled_at"] = datetime.now(timezone.utc).isoformat()
            if not within or self._total(value) > self._study_ceiling:
                value["halted"] = True
                within = False
            self._save(value)
            return within

    def snapshot(self) -> dict[str, Any]:
        with self._locked(), localcontext(_MONEY):
            value = self._load()
            total = self._total(value)
            return {
                "currency": "EUR", "limit_eur": str(self.limit), "accounted_eur": str(total),
                "remaining_eur": str(max(Decimal("0"), self.limit - total)),
                "halted": value["halted"], "reservations": value["reservations"],
            }
