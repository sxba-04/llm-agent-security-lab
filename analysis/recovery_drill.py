"""Exercise process loss and offline recovery at five synthetic request boundaries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

from security_lab import archives, study
from security_lab.batch import digest
from security_lab.budget import BudgetLedger, _sync_directory
from security_lab.contracts import BudgetExceeded
from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_worker as worker

_ROOT = Path(__file__).resolve().parents[1]
_TIMEOUT = 30
_INDEX = "recovery.json"
_RESERVED = "0.004562"
_SETTLED = "0.000018"


def _process_options(*args):
    # A Windows venv launcher spawns a second process. Kill the interpreter
    # itself and require its PID in the handshake on both operating systems.
    executable = sys._base_executable if os.name == "nt" else sys.executable
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    env["PYTHONPATH"] = str(_ROOT / "src")
    return {"args": [executable, "-S", "-B", "-m", *args],
            "cwd": _ROOT, "env": env, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL}


def _child(directory, stage):
    return _process_options("analysis.recovery_worker", "--directory", str(directory), "--checkpoint", stage)


def _interrupt(directory, stage):
    with subprocess.Popen(**_child(directory, stage), stdin=subprocess.PIPE) as process, \
            ThreadPoolExecutor(max_workers=1) as reader:
        try:
            line = reader.submit(process.stdout.readline, 96).result(timeout=_TIMEOUT)
            if line.split() != [stage.encode("ascii"), str(process.pid).encode("ascii")] or process.poll() is not None:
                raise ValueError("Worker did not reach the requested checkpoint")
        finally:
            process.kill()
            code = process.wait(timeout=_TIMEOUT)
        expected = 1 if os.name == "nt" else -signal.SIGKILL
        if code != expected or process.stdout.read(1):
            raise ValueError("Unexpected worker termination")


def _check_receipt(raw, reservation, identity, marker):
    tokens = {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}
    response = {"id": f"synthetic-{identity['study_request_index']}", "model": worker.MODEL, "service_tier": "default",
                "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                "usage": tokens}
    expected = {**identity, **tokens, "reservation_id": reservation, "model": worker.MODEL,
                "expected_returned_model": worker.MODEL, "model_version_changed": False,
                "response_id": response["id"], "raw_response": response, "accounting": "reported_usage",
                "estimated_cost_eur": _SETTLED, "reserved_eur": _RESERVED,
                "budget_overrun": False, "accounting_error": False}
    if digest(archives._json(raw)) != digest({**marker, "usage": expected}):
        raise ValueError("Unexpected synthetic response or accounting")


def _check_times(entry, settled):
    fields = {"state", "metadata", "created_at", "reserved_eur", "amount_eur"}
    if settled:
        fields.add("settled_at")
    if entry.keys() != fields:
        raise ValueError("Missing or unexpected booking fields")
    times = {}
    for key in fields & {"created_at", "settled_at"}:
        if not isinstance(entry[key], str):
            raise ValueError("Expected UTC booking timestamp")
        stamp = datetime.fromisoformat(entry[key])
        if stamp.tzinfo != timezone.utc or stamp.isoformat() != entry[key]:
            raise ValueError("Expected canonical UTC booking timestamp")
        times[key] = stamp
    if settled and times["settled_at"] < times["created_at"]:
        raise ValueError("Settlement predates reservation")


def _check_entry(files, stage, attempt, reservation, entry, *, plan=worker.PLAN_SHA256,
                 marker=worker.MARKER, index=1):
    settled = stage in ("settled", "receipt")
    _check_times(entry, settled)
    identity = {"study_attempt_id": attempt, "study_plan_sha256": plan, "study_request_index": index}
    expected = {**identity, "model": worker.MODEL, "input_bound": 4530, "max_completion_tokens": 16}
    state = "settled" if settled else "reserved"
    if (not re.fullmatch("[0-9a-f]{32}", reservation) or digest(entry["metadata"]) != digest(expected)
            or entry.get("state") != state or entry.get("reserved_eur") != _RESERVED
            or entry.get("amount_eur") != (_SETTLED if settled else _RESERVED)):
        raise ValueError("Unexpected synthetic reservation or settlement")
    if "sent.json" in files:
        sent = {**marker, "attempt_id": attempt, "reservation_id": reservation}
        if digest(archives._json(files["sent.json"])) != digest(sent):
            raise ValueError("Wrong simulated send")
    if "receipt.json" in files:
        _check_receipt(files["receipt.json"], reservation, identity, marker)
    return state


def _inspect(directory, stage):
    files = archive.inventory(directory)
    marker = archives._json(files["start.json"])
    if marker["checkpoint"] != stage:
        raise ValueError("Changed checkpoint")
    entries = archives._json(files["budget.json"])["reservations"]
    state = "empty"
    if entries:
        (reservation, entry), = entries.items()
        state = _check_entry(files, stage, marker["attempt_id"], reservation, entry)
    # An empty ledger cannot detect a consumed start. After reservation, even
    # a settled entry must prevent a new attempt with the same plan.
    ledger = BudgetLedger(directory / "budget.json")
    balance = ledger._load(require_existing=True)
    if digest(balance) != digest({"schema_version": 1, "currency": "EUR", "halted": False, "reservations": entries}):
        raise ValueError("Invalid synthetic ledger")
    try:
        ledger.review_study("0.01", study_plan_sha256=worker.PLAN_SHA256)
    except BudgetExceeded:
        if not entries:
            raise
    else:
        if entries:
            raise ValueError("Consumed plan accepted")
    return files, {"checkpoint": stage, "attempt_id": marker["attempt_id"], "ledger_state": state,
                   "simulated_sends": int("sent.json" in files), "receipts": int("receipt.json" in files)}


def _refuse_restart(directory, stage, before):
    stopped = subprocess.run(**_child(directory, stage), stdin=subprocess.DEVNULL, timeout=_TIMEOUT, check=False)
    if stopped.returncode != 3 or stopped.stdout or archive.inventory(directory) != before:
        raise ValueError("Restart was not refused cleanly")


def _exercise(directory, backup, stage):
    source, copy = directory / stage, directory / f"{stage}-restored"
    _interrupt(source, stage)
    before, row = _inspect(source, stage)
    checksum = archive.freeze(source, backup / f"{stage}.json")
    archive.restore(backup / f"{stage}.json", copy, checksum)
    if _inspect(copy, stage) != (before, row):
        raise ValueError("Restored ledger or records changed")
    for folder in (source, copy):
        _refuse_restart(folder, stage, before)
    return {**row, "archive_sha256": checksum}


def _new_folder(path):
    path = reject_symlinks(path)
    archives._safe_name(path.name)
    path.mkdir(mode=0o700)
    _sync_directory(path.parent)
    return path


def _separate(directory, backup):
    dest, store = (reject_symlinks(p).resolve() for p in (directory, backup))
    if (dest.is_relative_to(store) or store.is_relative_to(dest)
            or any(p.is_relative_to(worker.WORKSPACE) for p in (dest, store))):
        raise ValueError("Keep the drill, backup and project workspace separate")


def _report(rows):
    if len({row["attempt_id"] for row in rows}) != len(worker.CHECKPOINTS):
        raise ValueError("Non-unique drill attempts")
    return {**worker.MARKER, "plan_sha256": worker.PLAN_SHA256, "model_api_requests": 0,
            "paid_run_authorized": False, "checkpoints": rows}


def _check_backup(backup, rows):
    expected_names = {_INDEX, *(f"{stage}.json" for stage in worker.CHECKPOINTS)}
    if {p.name for p in backup.iterdir()} != expected_names:
        raise ValueError("Unexpected recovery backup inventory")
    for stage, row in zip(worker.CHECKPOINTS, rows, strict=True):
        path = reject_symlinks(backup / f"{stage}.json")
        study._read_json(path, expected_sha256=row["archive_sha256"])


def run(directory: Path, backup: Path) -> str:
    """Stop one new child per stage, preserve it and challenge both start barriers."""
    _separate(directory, backup)
    if not directory.parent.is_dir() or not backup.parent.is_dir() or directory.exists() or backup.exists():
        raise ValueError("Choose distinct new directories with existing parents")
    directory = _new_folder(directory)
    backup = _new_folder(backup)
    rows = [_exercise(directory, backup, stage) for stage in worker.CHECKPOINTS]
    raw = (json.dumps(_report(rows), indent=2) + "\n").encode("utf-8")
    worker.write_new(backup / _INDEX, raw)
    _check_backup(backup, rows)
    if study._read_bounded_input(backup / _INDEX) != raw:
        raise ValueError("Drill index changed")
    return hashlib.sha256(raw).hexdigest()


def verify(backup: Path, directory: Path, expected: str) -> dict:
    """Restore from the detached reference. Never start a worker during verification."""
    _separate(directory, backup)
    backup = reject_symlinks(backup)
    if not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("Invalid recovery index checksum")
    report = study._read_json(reject_symlinks(backup / _INDEX), expected_sha256=expected)
    rows = report["checkpoints"]
    if not isinstance(rows, list) or len(rows) != len(worker.CHECKPOINTS):
        raise ValueError("Incomplete recovery index")
    _check_backup(backup, rows)
    directory = _new_folder(directory)
    checked = []
    for stage, row in zip(worker.CHECKPOINTS, rows, strict=True):
        checksum = row["archive_sha256"]
        archive.restore(backup / f"{stage}.json", directory / stage, checksum)
        _, observed = _inspect(directory / stage, stage)
        checked.append({**observed, "archive_sha256": checksum})
    if digest(report) != digest(_report(checked)):
        raise ValueError("Recovery index disagrees with restored evidence")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--index-sha256")
    args = parser.parse_args()
    if (args.action == "verify") != (args.index_sha256 is not None):
        parser.error("Supply --index-sha256 only and always for verify")
    try:
        if args.action == "verify":
            result = verify(args.backup, args.directory, args.index_sha256)
        else:
            result = {**worker.MARKER, "model_api_requests": 0, "index_sha256": run(args.directory, args.backup)}
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Recovery drill stopped ({type(error).__name__}). Preserve all partial outputs.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
