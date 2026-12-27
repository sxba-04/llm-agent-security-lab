"""Bounded snapshots for the fixed, three-request synthetic recovery series."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from security_lab import archives
from security_lab.batch import digest
from security_lab.budget import BudgetLedger
from security_lab.contracts import BudgetExceeded
from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_worker as series


def _names(stage: str) -> set[str]:
    """The allowed paths are derived only from the fixed checkpoint sequence."""
    position = series.STAGES.index(stage)
    names = {"start.json", "budget.json"}
    for index in (1, 2):
        if position >= series.STAGES.index(f"receipt-{index}"):
            names.update((f"sent-{index}.json", f"receipt-{index}.json"))
    if stage == "sent-3":
        names.add("sent-3.json")
    return names


def _check_booking(files, attempt, index, reservation, entry):
    receipt = f"receipt-{index}.json"
    sent = f"sent-{index}.json"
    evidence = {key: files[name].encode("utf-8")
                for name, key in ((sent, "sent.json"), (receipt, "receipt.json")) if name in files}
    if not isinstance(entry, dict):
        raise ValueError("Invalid booking")
    drill._check_entry(evidence, "receipt" if receipt in files else "reserved",
                       attempt, reservation, entry, plan=series.PLAN_SHA256,
                       marker=series.MARKER, index=index)


def _inspect(files: dict, stage: str) -> dict:
    if not isinstance(files, dict) or files.keys() != _names(stage):
        raise ValueError("Unexpected series inventory")
    documents = {name: archive._document(text) for name, text in files.items()}
    attempt = documents["start.json"].get("attempt_id")
    marker = {**series.MARKER, "attempt_id": attempt, "plan_sha256": series.PLAN_SHA256}
    if (not isinstance(attempt, str) or not re.fullmatch("[0-9a-f]{32}", attempt)
            or digest(documents["start.json"]) != digest(marker)):
        raise ValueError("Invalid series marker")
    budget = documents["budget.json"]
    rows = budget.get("reservations")
    count = 0 if stage == "started" else int(stage[-1])
    if (not isinstance(rows, dict) or len(rows) != count
            or digest(budget) != digest({"schema_version": 1, "currency": "EUR",
                                        "halted": False, "reservations": rows})):
        raise ValueError("Invalid series ledger")
    # The ledger writer preserves insertion order. Require the exact request
    # indices as well as consistent attempt, plan and reservation identifiers.
    previous_settlement = None
    for index, (rid, row) in enumerate(rows.items(), 1):
        _check_booking(files, attempt, index, rid, row)
        created = datetime.fromisoformat(row["created_at"])
        if previous_settlement and created < previous_settlement:
            raise ValueError("Reservation predates previous settlement")
        if "settled_at" in row:
            previous_settlement = datetime.fromisoformat(row["settled_at"])
    return rows


def _transition(previous: dict, files: dict, stage: str) -> None:
    """Only the current reservation may change, and only once at settlement."""
    new = _inspect(files, stage)
    for name, text in previous.items():
        if name != "budget.json" and files.get(name) != text:
            raise ValueError("Prior evidence changed")
    old = archive._document(previous["budget.json"])["reservations"]
    if stage == "sent-3" and previous["budget.json"] != files["budget.json"]:
        raise ValueError("Sending changed the ledger")
    for rid, before in old.items():
        after = new.get(rid)
        if stage.startswith("receipt-") and before["state"] == "reserved":
            if not after or after["created_at"] != before["created_at"]:
                raise ValueError("Reservation changed during settlement")
        elif digest(before) != digest(after):
            raise ValueError("Booking history changed")


def snapshot(directory: Path, stage: str) -> dict[str, str]:
    if {p.name for p in reject_symlinks(directory).iterdir()} != _names(stage):
        raise ValueError("Unexpected series inventory")
    files = {name: archive._read(directory / name, archive._MEMBER_LIMIT).decode("utf-8")
             for name in sorted(_names(stage))}
    _inspect(files, stage)
    return files


def package(files: dict, stage: str) -> bytes:
    return json.dumps({"stage": stage, "files": files}, allow_nan=False, indent=2).encode("utf-8")


def _read_history(backup: Path, checksums: list[str]) -> dict[str, str]:
    if {p.name for p in reject_symlinks(backup).iterdir()} != {f"{s}.json" for s in series.STAGES}:
        raise ValueError("Missing or unexpected series checkpoint")
    previous = None
    for stage, expected in zip(series.STAGES, checksums, strict=True):
        raw = archive._read(backup / f"{stage}.json", archive._ARCHIVE_LIMIT)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Checkpoint checksum mismatch")
        obj = archives._json(raw)
        if not isinstance(obj, dict) or obj.keys() != {"stage", "files"} or obj["stage"] != stage:
            raise ValueError("Missing or misplaced checkpoint")
        files = obj["files"]
        if previous is None:
            _inspect(files, stage)
        else:
            _transition(previous, files, stage)
        previous = files
    return previous


def verify(backup: Path, directory: Path, checksums: list[str]) -> dict:
    """Validate all seven external references before creating the restore target."""
    drill._separate(directory, backup)
    files = _read_history(backup, checksums)
    directory = drill._new_folder(directory)
    for name, text in files.items():
        worker.write_new(directory / name, text.encode("utf-8"))
    ledger = BudgetLedger(directory / "budget.json")
    balance = ledger._load(require_existing=True)
    for plan in (series.PLAN_SHA256, digest("unrelated-plan")):
        try:
            ledger.review_study("0.01", study_plan_sha256=plan)
        except BudgetExceeded:
            continue
        raise ValueError("Open booking failed to block study preflight")
    if snapshot(directory, series.STAGES[-1]) != files or _read_history(backup, checksums) != files:
        raise ValueError("Evidence changed during recovery")
    rows = balance["reservations"]
    return {**series.MARKER, "attempt_id": archive._document(files["start.json"])["attempt_id"],
            "model_api_requests": 0, "paid_run_authorized": False, "checkpoints": len(checksums),
            "restored_files": len(files), "simulated_sends": sum(n.startswith("sent-") for n in files),
            "receipts": sum(n.startswith("receipt-") for n in files),
            "open_reservations": sum(r["state"] == "reserved" for r in rows.values()),
            "accounted_test_eur": str(ledger._total(balance)), "restart_blocked": True}
