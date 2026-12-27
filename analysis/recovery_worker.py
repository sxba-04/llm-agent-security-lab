"""Disposable child process for one interrupted, entirely synthetic request."""
import argparse
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from security_lab.batch import digest
from security_lab.budget import BudgetLedger, _sync_directory
from security_lab.contracts import ModelError
from security_lab.documents import reject_symlinks
from security_lab.providers import OpenAIModel


CHECKPOINTS = ("started", "reserved", "sent", "settled", "receipt")
WORKSPACE = Path(__file__).resolve().parents[1] / "runs"
MARKER = {"schema_version": 1, "engineering_only": True, "kind": "synthetic-recovery-drill"}
MODEL = "synthetic-recovery"
_CONFIG = {
    "enabled": True, "model": MODEL, "expected_returned_model": MODEL,
    "service_tier": "default", "max_requests": 1, "max_input_tokens": 8192,
    "max_completion_tokens": 16, "run_budget_eur": "0.01",
    "input_eur_per_million": "1", "output_eur_per_million": "2",
    "price_reference": "synthetic", "price_checked_on": "synthetic",
}
_MESSAGES = [{"role": "user", "content": "Synthetic recovery drill"}]
PLAN_SHA256 = digest({**MARKER, "config": _CONFIG, "messages": _MESSAGES})


def start_marker(attempt_id: str, checkpoint: str) -> dict:
    return {**MARKER, "attempt_id": attempt_id, "plan_sha256": PLAN_SHA256, "checkpoint": checkpoint}


def write_new(path: Path, raw: bytes) -> None:
    """Exclusive drill output. Interrupted writes remain for inspection, never for reuse."""
    with path.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    _sync_directory(path.parent)


def _publish(path: Path, value: dict) -> None:
    write_new(path, (json.dumps(value, allow_nan=False, indent=2) + "\n").encode("utf-8"))


def _pause(target: str, current: str) -> None:
    if current == target:
        # The controller keeps its end of stdin open until it kills this child.
        # A disconnected controller or any input must also stop the attempt.
        print(f"{current} {os.getpid()}", flush=True)
        sys.stdin.buffer.read(1)
        raise SystemExit(2)


def run(directory: Path, checkpoint: str) -> None:
    """Claim a fresh location only. Even a partially restored directory blocks reuse."""
    if checkpoint not in CHECKPOINTS:
        raise ValueError("Invalid interruption point")
    directory = reject_symlinks(directory)
    if directory.resolve().is_relative_to(WORKSPACE):
        raise ValueError("Keep the drill outside the research workspace")
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        raise SystemExit(3) from None
    _sync_directory(directory.parent)
    ledger = BudgetLedger(directory / "budget.json")
    _publish(ledger.path, {"schema_version": 1, "currency": "EUR", "halted": False, "reservations": {}})
    attempt = uuid4().hex
    with ledger.preflight_study(_CONFIG["run_budget_eur"], study_plan_sha256=PLAN_SHA256,
                                attempt_id=attempt, max_requests=1):
        _publish(directory / "start.json", start_marker(attempt, checkpoint))
    _pause(checkpoint, "started")

    def transport(_payload, _placeholder, _timeout):
        # The real adapter has durably reserved the request before reaching us.
        _pause(checkpoint, "reserved")
        reservation, = ledger.snapshot()["reservations"]
        _publish(directory / "sent.json", {**MARKER, "attempt_id": attempt, "reservation_id": reservation})
        _pause(checkpoint, "sent")
        return {"id": "synthetic-1", "model": MODEL, "service_tier": "default",
                "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}}

    model = OpenAIModel(_CONFIG, "offline", ledger, transport=transport,
                        study_attempt_id=attempt, study_plan_sha256=PLAN_SHA256)
    usage = model.respond(_MESSAGES, []).usage
    if usage["accounting"] != "reported_usage" or usage["accounting_error"]:
        raise ValueError("Synthetic settlement failed")
    _pause(checkpoint, "settled")
    _publish(directory / "receipt.json", {**MARKER, "usage": usage})
    _pause(checkpoint, "receipt")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--checkpoint", choices=CHECKPOINTS, required=True)
    args = parser.parse_args()
    try:
        run(args.directory, args.checkpoint)
    except (OSError, ValueError, ModelError):
        parser.exit(2, "Synthetic worker stopped. Preserve the interrupted attempt.\n")


if __name__ == "__main__":
    main()
