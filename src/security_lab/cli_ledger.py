"""Resolve a local ledger without moving any spending history or pilot evidence."""
from pathlib import Path

from .budget import BudgetLedger
from .contracts import BudgetExceeded
from .documents import reject_symlinks


LEDGER_FILENAME = "budget.json"
PILOT_DIRECTORY = "luna-clean-first"


def _present(path: Path) -> bool:
    # Treat a broken link as occupied and propagate permission failures.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _check_layout(root: Path, target: Path) -> None:
    from .pilot_backup import DEV_DIRECTORY

    if _present(root / DEV_DIRECTORY):
        raise ValueError("The DEV comparison has claimed this workspace. Preserve its ledger and original evidence.")
    legacy = root / LEDGER_FILENAME
    shared = root / "studies/budget.json"
    for path in (legacy, shared):
        reject_symlinks(path)
        if _present(path.with_name(path.name + ".lock")):
            raise ValueError("A budget ledger lock exists. Reconcile interrupted or concurrent work first.")
        if path != target and _present(path):
            raise ValueError("Another budget ledger exists. Reconcile both locations before continuing. "
                             "Use --ledger for an existing campaign ledger or --workspace for its pilot directory.")
    markers = {legacy: (PILOT_DIRECTORY,),
               shared: (PILOT_DIRECTORY, "clean-b-v1.attempt.json", "clean-b-v1")}
    for path, names in markers.items():
        if any(_present(path.parent / name) for name in names) and (path != target or not path.is_file()):
            raise ValueError("Study evidence requires its original ledger. Restore and reconcile it first.")


def _check_receipts(root: Path, target: Path, reservations: dict) -> None:
    # Deferred to avoid an import cycle through the frozen B plan and luna_pilot.
    from .clean_b_evidence import verify_paid_attempt, verify_pilot_directory
    from .clean_b_run import LEDGER, PLAN_V1

    from .pilot_backup import DEV_PLAN_SHA256

    if any(entry.get("metadata", {}).get("study_plan_sha256") == DEV_PLAN_SHA256 for entry in reservations.values()):
        raise ValueError("The ledger contains DEV comparison reservations. Reconcile the original attempt first.")
    if target == root / LEDGER:
        paid = verify_paid_attempt(root, expected_reservations=reservations)
        if paid is not None:
            # The B verifier also checks A17 against this same ledger snapshot.
            if paid["state"] != "completed" or paid["unindexed_campaign_files"] or paid["unpublished_writes"]:
                raise ValueError("Reconcile incomplete clean B evidence with the project ledger first.")
            return
    if any(entry.get("metadata", {}).get("study_plan_sha256") == PLAN_V1 for entry in reservations.values()):
        raise ValueError("The ledger records clean B requests without the original evidence.")
    verify_pilot_directory(target.parent / PILOT_DIRECTORY, reservations)


def local_ledger(default_workspace: Path, requested: Path | None, *, request_limit_eur: str = "1.0") -> BudgetLedger:
    """Check all known local locations and the selected history before reading a key."""
    default_workspace = default_workspace.absolute()
    standard = default_workspace / "studies/budget.json"
    target = reject_symlinks(requested or standard)
    directory = target.parent
    root = directory.parent if directory == directory.parent / "studies" else directory
    for workspace in dict.fromkeys((default_workspace, root)):
        _check_layout(workspace, target)
    ledger = BudgetLedger(target, request_limit_eur=request_limit_eur)
    if _present(ledger.lock_path):
        raise ValueError("A budget ledger lock exists. Reconcile interrupted or concurrent work first.")
    if not _present(target):
        if target != standard:
            raise ValueError("The selected ledger is missing. Only runs/studies/budget.json may be created.")
        return ledger
    try:
        reservations = ledger.review_local()
    except BudgetExceeded as error:
        raise ValueError(str(error)) from error
    _check_receipts(root, target, reservations)
    return ledger
