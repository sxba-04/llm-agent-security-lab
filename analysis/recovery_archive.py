"""Preserve stopped synthetic drills as small, byte-exact UTF-8 snapshots.

The controller checks the accounting before and after the round trip. This
format accepts only the drill's flat file inventory, never a lab workspace.
"""
import hashlib
import json
from pathlib import Path
import re

from security_lab import archives, study
from security_lab.batch import digest
from security_lab.budget import _sync_directory
from security_lab.documents import reject_symlinks

from . import recovery_worker as worker

_REQUIRED = {"start.json", "budget.json"}
_ALLOWED = _REQUIRED | {"sent.json", "receipt.json"}
_MEMBER_LIMIT = 16 * 1024
_ARCHIVE_LIMIT = 512 * 1024
_FORMAT = "synthetic-recovery-snapshot-v1"


def _read(path: Path, limit: int) -> bytes:
    info = reject_symlinks(path).lstat()
    if info.st_nlink != 1 or info.st_size > limit:
        raise ValueError("Expected a bounded drill file without hard links")
    return study._read_bounded_input(path)


def _document(text: str) -> dict:
    if not isinstance(text, str) or len(raw := text.encode("utf-8")) > _MEMBER_LIMIT:
        raise ValueError("Invalid drill member")
    value = archives._json(raw)
    if not isinstance(value, dict):
        raise ValueError("Expected a drill JSON object")
    return value


def _check_ledger(ledger: dict, attempt: str, checkpoint: str) -> None:
    rows = ledger.get("reservations")
    expected_count = 0 if checkpoint == "started" else 1
    if not isinstance(rows, dict) or len(rows) != expected_count:
        raise ValueError("Unexpected drill ledger size")
    for row in rows.values():
        meta = row.get("metadata") if isinstance(row, dict) else None
        if (not isinstance(meta, dict) or meta.get("study_plan_sha256") != worker.PLAN_SHA256
                or meta.get("study_attempt_id") != attempt):
            raise ValueError("Unrelated ledger in drill")


def _check(files: dict) -> None:
    if not isinstance(files, dict) or not _REQUIRED <= files.keys() <= _ALLOWED:
        raise ValueError("Unexpected drill inventory")
    marker = _document(files["start.json"])
    attempt, stage = marker.get("attempt_id"), marker.get("checkpoint")
    if (not isinstance(attempt, str) or not re.fullmatch("[a-f0-9]{32}", attempt)
            or stage not in worker.CHECKPOINTS or digest(marker) != digest(worker.start_marker(attempt, stage))):
        raise ValueError("Missing or invalid synthetic drill marker")
    _check_ledger(_document(files["budget.json"]), attempt, stage)
    expected = {"sent.json": stage in ("sent", "settled", "receipt"), "receipt.json": stage == "receipt"}
    for name, required in expected.items():
        if required != (name in files) or (required and _document(files[name]).get("engineering_only") is not True):
            raise ValueError("Missing or unexpected drill evidence")


def _snapshot(source: Path) -> dict[str, str]:
    names = {path.name for path in reject_symlinks(source).iterdir()}
    if not _REQUIRED <= names <= _ALLOWED:
        raise ValueError("Unexpected drill inventory")
    files = {name: _read(source / name, _MEMBER_LIMIT).decode("utf-8") for name in sorted(names)}
    _check(files)
    return files


def inventory(source: Path) -> dict[str, bytes]:
    """Return all checked drill files without normalizing whitespace or newlines."""
    return {name: text.encode("utf-8") for name, text in _snapshot(source).items()}


def freeze(source: Path, archive: Path) -> str:
    """Write once outside the stopped drill and return a detached SHA-256."""
    archive = reject_symlinks(archive)
    archives._safe_name(archive.name)
    if not archive.parent.is_dir() or archive.resolve().is_relative_to(reject_symlinks(source).resolve()):
        raise ValueError("Choose an existing directory outside the drill")
    package = {"kind": _FORMAT, "files": _snapshot(source)}
    raw = (json.dumps(package, allow_nan=False, indent=2) + "\n").encode("utf-8")
    worker.write_new(archive, raw)
    if _read(archive, _ARCHIVE_LIMIT) != raw or _snapshot(source) != package["files"]:
        raise ValueError("Source or snapshot changed during backup")
    return hashlib.sha256(raw).hexdigest()


def restore(archive: Path, target: Path, expected: str) -> None:
    """Validate all bytes before reserving a new, non-reusable directory."""
    raw = _read(archive, _ARCHIVE_LIMIT)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Drill snapshot checksum mismatch")
    package = archives._json(raw)
    if (not isinstance(package, dict) or package.keys() != {"kind", "files"} or package["kind"] != _FORMAT):
        raise ValueError("Unknown drill snapshot")
    files = package["files"]
    _check(files)
    target = reject_symlinks(target)
    archives._safe_name(target.name)
    target.mkdir(mode=0o700)
    _sync_directory(target.parent)
    for name, text in files.items():
        worker.write_new(target / name, text.encode("utf-8"))
    if _snapshot(target) != files or _read(archive, _ARCHIVE_LIMIT) != raw:
        raise ValueError("Restored bytes differ from the snapshot")
