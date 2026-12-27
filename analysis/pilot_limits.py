"""Exercise the full DEV budget on a disposable ledger, with no model or transport."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import uuid4

from security_lab import study
from security_lab.batch import digest, write_json_new
from security_lab.budget import BudgetLedger, euros
from security_lab.clean_b_run import LEDGER
from security_lab.contracts import BudgetExceeded
from security_lab.documents import reject_symlinks
from security_lab.pilot_guard import PILOT_CAP_EUR, PILOT_CONFIG

from . import comparison_pilot as pilot


def _reserve(ledger, amount, attempt, plan_hash, index):
    return ledger.reserve(amount, {"model": PILOT_CONFIG["model"], "input_bound": PILOT_CONFIG["max_input_tokens"],
                                   "max_completion_tokens": PILOT_CONFIG["max_completion_tokens"],
                                   "study_attempt_id": attempt, "study_plan_sha256": plan_hash,
                                   "study_request_index": index, "simulation_only": True}, require_existing=True)


def _require_stop(ledger, action):
    before = study._read_bounded_input(ledger.path)
    try:
        action()
    except BudgetExceeded:
        if before == study._read_bounded_input(ledger.path):
            return
    raise ValueError("A negative control failed or changed the ledger")


def _exercise(path, original, claim):
    plan_hash = claim["plan_sha256"]
    attempt = uuid4().hex
    cost = claim["cost"]
    unit = euros(cost["per_request_estimate_eur"])
    count = cost["max_requests"]
    if count != PILOT_CONFIG["max_requests"] or count != 96 * 12:
        raise ValueError("Unexpected development pilot request count")
    write_json_new(path, original)
    ledger = BudgetLedger(path, request_limit_eur=unit)
    initial = original["reservations"]
    with ledger.preflight_study(PILOT_CAP_EUR, study_plan_sha256=plan_hash,
                                attempt_id=attempt, max_requests=count) as pinned:
        if digest(pinned) != digest(initial):
            raise ValueError("Restored ledger changed during simulation setup")

    def book(index):
        return _reserve(ledger, unit, attempt, plan_hash, index)

    first = book(1)
    # A transport with an unknown outcome must block both continuation and restart.
    _require_stop(ledger, lambda: book(2))
    _require_stop(ledger, lambda: BudgetLedger(path).review_local())
    if not ledger.settle(first, unit):
        raise ValueError("First simulated settlement failed")
    _require_stop(ledger, lambda: book(1))
    for index in range(2, count + 1):
        if not ledger.settle(book(index), unit):
            raise ValueError("Simulated settlement failed")
    _require_stop(ledger, lambda: book(count + 1))
    _require_stop(ledger, lambda: BudgetLedger(path).review_study(PILOT_CAP_EUR, study_plan_sha256=plan_hash))
    restored = BudgetLedger(path).review_local()
    history = {key: restored.pop(key) for key in initial}
    amount = BudgetLedger._total({"reservations": restored})
    if (digest(history) != digest(initial) or len(restored) != count
            or amount != euros(cost["token_limit_estimate_eur"]) or amount > PILOT_CAP_EUR):
        raise ValueError("Unexpected history, reservation count or settlement total after reload")
    return {"simulated_settlements": len(restored), "simulated_total_eur": str(amount),
            "controls": ["unsettled_continuation", "unsettled_restart", "replayed_index",
                         "request_limit", "settled_restart"]}


def stress(workspace, directory, plan_sha256, receipt_sha256):
    """Only use an already verified rehearsal; never add a reservation to that workspace."""
    folder = reject_symlinks(directory)
    source = reject_symlinks(workspace / LEDGER)
    _, claim = pilot.verified_claim(folder, plan_sha256, receipt_sha256)
    if pilot.check_history(workspace) != claim["ledger_sha256"]:
        raise ValueError("Rehearsal and restored balance differ")
    original = study._read_json(source, expected_sha256=claim["ledger_sha256"])
    with tempfile.TemporaryDirectory() as temporary:
        result = _exercise(Path(temporary) / "simulation.json", original, claim)
    if pilot.check_history(workspace) != claim["ledger_sha256"]:
        raise ValueError("Balance changed during the simulation")
    return {"kind": "offline_budget_stress", "model_api_requests": 0, "paid_run_authorized": False,
            "plan_sha256": plan_sha256, "receipt_sha256": receipt_sha256,
            "ledger_sha256": claim["ledger_sha256"], "opening_entries": len(original["reservations"]),
            "program_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    try:
        result = stress(args.workspace, args.directory, args.plan_sha256, args.receipt_sha256)
    except (ValueError, KeyError, TypeError, OSError, BudgetExceeded) as error:
        parser.exit(2, f"Budget simulation stopped: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
