"""Resolve a local ledger without moving any spending history or pilot evidence."""
from pathlib import Path

from .documents import reject_symlinks


def _present(path: Path) -> bool:
    # Treat a broken link as occupied and propagate permission failures.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def local_ledger(default_workspace: Path, requested: Path | None) -> Path:
    """Check both known layouts in the selected workspace before reading a key."""
    target = reject_symlinks(requested or default_workspace / "studies/budget.json")
    directory = target.parent
    root = directory.parent if directory == directory.parent / "studies" else directory
    legacy = root / "budget.json"
    shared = root / "studies/budget.json"
    for path in dict.fromkeys((legacy, shared, target)):
        reject_symlinks(path)
        if _present(path.with_name(path.name + ".lock")):
            raise ValueError("A budget ledger lock exists. Reconcile interrupted or concurrent work first.")
        if path != target and _present(path):
            raise ValueError("Another budget ledger exists. Reconcile both locations before continuing. "
                             "Use --ledger for an existing campaign ledger or --workspace for its pilot directory.")
    if target == default_workspace / "budget.json" and not _present(target):
        raise ValueError("The legacy ledger is missing. Reconcile history before using runs/studies/budget.json.")
    if _present(target) and not target.is_file():
        raise ValueError("The selected budget ledger is not a regular file.")
    # A missing or displaced ledger must not turn a consumed start into a fresh budget.
    markers = {legacy: ("luna-clean-first",),
               shared: ("luna-clean-first", "clean-b-v1.attempt.json", "clean-b-v1")}
    for path, names in markers.items():
        if any(_present(path.parent / name) for name in names) and (path != target or not path.is_file()):
            raise ValueError("Study evidence requires its original ledger. Restore and reconcile it first.")
    return target
