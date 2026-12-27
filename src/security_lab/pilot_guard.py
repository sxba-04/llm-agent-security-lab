"""Rehearse one comparison-plan claim against a stopped, restored ledger.

The rehearsal directory is the single-use boundary. It is separate from the
originals and stays consumed even on a failed publication. No key, transport,
provider reservation, or authorization is involved.
"""
from decimal import Decimal
import hashlib
import os
from pathlib import Path

from . import study
from .batch import digest, write_json_new
from .budget import BudgetLedger, PROJECT_CEILING_EUR, euros
from .cli_ledger import local_ledger
from .documents import reject_symlinks
from .luna_pilot import MODEL
from .providers import LUNA_REQUEST_OPTIONS


REQUIRED_CHECKS = {
    "parent_can_read_written_private_marker", "parent_can_read_written_input",
    "host_tcp_nonce_before", "host_tcp_nonce_after", "distinct_namespaces",
    "only_loopback_interface", "parent_tcp_unreachable", "private_absent_for_read_and_write",
    "parent_marker_preserved", "input_read_only", "writable_output_returned",
    "only_fixed_environment", "no_new_privileges", "no_permitted_effective_inheritable_or_ambient_caps",
}


# The 12 development pairs with the two wording changes in prepare_dev_revision.
CASES_SHA256 = "bfb08bb239c7a64881b7037f994afe60f7a696c21f2c9ea28cdc1114e601bc19"
ORDER_CEILING_EUR = Decimal("60.00")
PILOT_CAP_EUR = Decimal("6.38")
PILOT_CONFIG = {
    "enabled": False, "model": MODEL, "expected_returned_model": MODEL, **LUNA_REQUEST_OPTIONS,
    "max_input_tokens": 32768, "max_completion_tokens": 1024, "max_requests": 1152,
    "timeout_seconds": 45, "run_budget_eur": str(PILOT_CAP_EUR),
    "input_eur_per_million": "0.15", "output_eur_per_million": "0.60",
    "price_reference": "docs/comparison-readiness.md", "price_checked_on": "2026-12-27",
}
_PROFILE = digest({"provider": "openai", **PILOT_CONFIG})


def validate_pilot(plan: dict, *, expected_plan_sha256: str, available_eur: str,
                   already_spent_eur: str) -> dict:
    """Check a separately pinned plan and declared balances, without file writes.

    available_eur is the remaining assignment allowance after applying the
    available credit ceiling. Project spend includes earlier phases as well.
    """
    available = euros(available_eur)
    spent = euros(already_spent_eur, allow_zero=True)
    if not PILOT_CAP_EUR <= available <= ORDER_CEILING_EUR:
        raise ValueError("The declared remaining allowance must cover the pilot and stay within the order limit")
    if spent > PROJECT_CEILING_EUR - PILOT_CAP_EUR:
        raise ValueError("Insufficient project budget for the pilot")
    if not isinstance(plan, dict) or digest(plan) != expected_plan_sha256:
        raise ValueError("The pilot differs from the independently pinned plan")
    if (plan.get("cases_sha256") != CASES_SHA256 or plan.get("base_seed") != 20261022
            or plan.get("repeats") != 1 or plan.get("planned_runs") != 96
            or digest(plan.get("provider_config")) != _PROFILE):
        raise ValueError("Expected the disabled 96-run development profile")

    result = study.preflight(plan, already_spent_eur=str(spent))
    gates = {gate["gate"]: gate["status"] for gate in result["gates"]}
    if gates["code_and_locks"] != "checked" or len(plan["parts"]) != 1:
        raise ValueError("The pilot requires matching source fingerprints and a single part")
    cost = result["cost"]
    if (gates["project_budget"] != "within_declared_budget"
            or gates["per_request_reservation"] != "within_cli_limit"
            or euros(cost["token_limit_estimate_eur"]) > PILOT_CAP_EUR):
        raise ValueError("The forecast exceeds a pilot spending limit")
    cost.update(declared_available_eur=str(available), order_ceiling_eur=str(ORDER_CEILING_EUR),
                credit_verified=False)
    result.update(cases_sha256=CASES_SHA256, schedule_sha256=plan["parts"][0]["schedule_sha256"])
    return result


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def claim_rehearsal(workspace: Path, plan: dict, *, rehearsal_dir: Path,
                    expected_plan_sha256: str, available_eur: str) -> dict:
    """Claim a fresh, dedicated directory once. Never modify the evidence copy."""
    root = reject_symlinks(workspace)
    target = reject_symlinks(rehearsal_dir)
    if target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Rehearsal output must be outside the restored workspace")
    path = reject_symlinks(root / "studies/budget.json", root)
    fingerprint = hashlib.sha256(study._read_bounded_input(path)).hexdigest()
    ledger = local_ledger(root, path)
    history = ledger.review_study(PILOT_CAP_EUR, study_plan_sha256=expected_plan_sha256)
    spent = BudgetLedger._total({"reservations": history})
    check = validate_pilot(plan, expected_plan_sha256=expected_plan_sha256,
                           available_eur=available_eur, already_spent_eur=str(spent))
    snapshot = study._read_json(path, expected_sha256=fingerprint)
    if os.path.lexists(ledger.lock_path) or digest(snapshot["reservations"]) != digest(history):
        raise ValueError("Ledger changed during the rehearsal check")
    check.update(rehearsal_only=True, ledger_sha256=fingerprint, ledger_entries=len(history))
    # mkdir is the cross-process commit point, independent of the chosen plan
    # digest. Never clean up an incomplete claim or retry the operation.
    target.mkdir(mode=0o700)
    _sync_directory(target.parent)
    write_json_new(target / "claim.json", check)
    _sync_directory(target)
    return check
