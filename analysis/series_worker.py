"""Two synthetic responses and a third send with an intentionally unknown outcome."""
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from security_lab.batch import digest
from security_lab.budget import BudgetLedger, _sync_directory
from security_lab.documents import reject_symlinks
from security_lab.providers import OpenAIModel

from . import recovery_worker as worker

MARKER = {**worker.MARKER, "kind": "synthetic-series-drill"}
STAGES = ("started", "reserved-1", "receipt-1", "reserved-2", "receipt-2", "reserved-3", "sent-3")
_CONFIG = {**worker._CONFIG, "max_requests": 3}
PLAN_SHA256 = digest({**MARKER, "config": _CONFIG, "messages": worker._MESSAGES, "stages": STAGES})


def _claim(directory: Path, attempt: str) -> BudgetLedger:
    if directory.resolve().is_relative_to(worker.WORKSPACE):
        raise ValueError("Keep the drill outside the research workspace")
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        raise SystemExit(3) from None
    _sync_directory(directory.parent)
    ledger = BudgetLedger(directory / "budget.json")
    worker._publish(ledger.path, {"schema_version": 1, "currency": "EUR", "halted": False, "reservations": {}})
    with ledger.preflight_study(_CONFIG["run_budget_eur"], study_plan_sha256=PLAN_SHA256,
                                attempt_id=attempt, max_requests=_CONFIG["max_requests"]):
        worker._publish(directory / "start.json", {**MARKER, "attempt_id": attempt, "plan_sha256": PLAN_SHA256})
    return ledger


def _plain_series(replies):
    for _ in replies:
        pass


def run(directory: Path, checkpoint: Callable[[str], None], *, drive=_plain_series) -> None:
    """Proceed only when the controller returns from each synchronous checkpoint."""
    directory = reject_symlinks(directory)
    attempt = uuid4().hex
    ledger = _claim(directory, attempt)
    index = 0

    def transport(_payload, _placeholder, _timeout):
        # The adapter has already reserved this request. A failed checkpoint
        # must leave that reservation open without publishing a simulated send.
        checkpoint(f"reserved-{index}")
        entries = ledger.snapshot()["reservations"]
        reservation, = (key for key, row in entries.items() if row["state"] == "reserved")
        worker._publish(directory / f"sent-{index}.json",
                        {**MARKER, "attempt_id": attempt, "reservation_id": reservation})
        if index == 3:
            checkpoint("sent-3")
            raise SystemExit(2)  # Even an unexpected acknowledgement cannot produce a third response.
        return {"id": f"synthetic-{index}", "model": worker.MODEL, "service_tier": "default",
                "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}}

    model = OpenAIModel(_CONFIG, "offline", ledger, transport=transport,
                        study_attempt_id=attempt, study_plan_sha256=PLAN_SHA256)

    def replies():
        nonlocal index
        checkpoint("started")
        for index in range(1, _CONFIG["max_requests"] + 1):
            reply = model.respond(worker._MESSAGES, [])
            usage = reply.usage
            if usage["accounting"] != "reported_usage" or usage["accounting_error"]:
                raise ValueError("Synthetic settlement failed")
            worker._publish(directory / f"receipt-{index}.json", {**MARKER, "usage": usage})
            # A campaign driver commits the full run before consuming the
            # next reply. A failed checkpoint closes the iterator permanently.
            yield reply
            checkpoint(f"receipt-{index}")

    drive(replies())
