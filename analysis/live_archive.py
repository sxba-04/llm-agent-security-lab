"""Write-once cumulative snapshots for the offline series with full case evidence."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from security_lab import archives, batch
from security_lab.budget import BudgetLedger, _sync_directory
from security_lab.contracts import BudgetExceeded

from . import live_runs, recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive, series_worker as series, vm_backup, vm_evidence

_MARKER = {**worker.MARKER, "kind": "synthetic-live-backup", "model_api_requests": 0, "paid_run_authorized": False}
_LIMIT = 2 * 1024**2


def _extend(before, current, stage):
    """Only a receipt adds a record. All prior entries and the original plan must survive."""
    if not stage.startswith("receipt-"):
        if current != before:
            raise ValueError("Run evidence changed without a completed run")
        return
    for name, text in before.items():
        if name not in {batch.MANIFEST_FILE, "summary.json"} and current.get(name) != text:
            raise ValueError("Already confirmed file changed")
    old, new = (archives._json(files[batch.MANIFEST_FILE].encode()) for files in (before, current))
    expected = {**old, "completed_runs": old["completed_runs"] + 1, "runs": old["runs"] + new["runs"][-1:]}
    if batch.digest(new) != batch.digest(expected):
        raise ValueError("Campaign plan or confirmed manifest entries changed")


def _history(stages):
    if not isinstance(stages, dict) or not stages or tuple(stages) != series.STAGES[:len(stages)]:
        raise ValueError("Expected an ordered nonempty checkpoint prefix")
    history = {}
    previous = None
    for stage, item in stages.items():
        vm_evidence._fields(item, {"bookings", "runs"})
        bookings = vm_backup._files(item["bookings"], series_archive._names(stage), archive._MEMBER_LIMIT)
        runs = vm_backup._files(item["runs"], live_runs._names(stage), live_runs._MAX_BYTES)
        live_runs.check(runs, bookings, stage)
        if previous is None:
            series_archive._inspect(bookings, stage)
        else:
            series_archive._transition(previous["bookings"], bookings, stage)
            _extend(previous["runs"], runs, stage)
        history[stage] = previous = {"bookings": bookings, "runs": runs}
    return history


def _package(image_sha256, boot, stages):
    vm_evidence.check_boot(boot)
    return {**_MARKER, "image_sha256": vm_backup._digest(image_sha256),
            "boot": vm_backup._ordered(boot), "stages": _history(stages)}


def _encode(data):
    raw = (json.dumps(data, allow_nan=False, indent=2) + "\n").encode()
    if len(raw) > _LIMIT:
        raise ValueError("Oversized live backup")
    return raw


def _write_new(path, raw):
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(path.parent)
    if archive._read(path, _LIMIT) != raw:
        raise ValueError("Live backup changed during publication")
    return hashlib.sha256(raw).hexdigest()


def write(path: Path, image_sha256: str, boot: dict, stages: dict[str, dict]) -> str:
    """Publish a complete prefix to a fresh path. Keep the returned digest separately."""
    path = vm_backup._path(path)
    return _write_new(path, _encode(_package(image_sha256, boot, stages)))


def check(path: Path, sha256: str) -> dict:
    """Require the independently recorded digest, then validate every checkpoint in order."""
    raw = archive._read(vm_backup._path(path), _LIMIT)
    if hashlib.sha256(raw).hexdigest() != vm_backup._digest(sha256):
        raise ValueError("Live backup checksum mismatch")
    try:
        data = archives._json(raw)
        vm_evidence._fields(data, _MARKER.keys() | {"image_sha256", "boot", "stages"})
        package = _package(data["image_sha256"], data["boot"], data["stages"])
        if _encode(package) != raw:
            raise ValueError("Noncanonical or unsupported live backup")
        return package
    except (KeyError, IndexError, TypeError, AttributeError, RecursionError, OverflowError) as error:
        raise ValueError("Malformed live backup") from error


def _review(live, bookings):
    ledger = BudgetLedger(live / "budget.json")
    balance = ledger._load(require_existing=True)
    rows = balance["reservations"]
    pending = sum(entry["state"] == "reserved" for entry in rows.values())
    # Before the first reservation it is the existing start directory alone that blocks reuse.
    for plan, must_block in ((series.PLAN_SHA256, bool(rows)), (batch.digest("unrelated-plan"), bool(pending))):
        try:
            ledger.review_study(series._CONFIG["run_budget_eur"], study_plan_sha256=plan)
            blocked = False
        except BudgetExceeded:
            blocked = True
        if blocked != must_block:
            raise ValueError("Unexpected restart preflight")
    if not (live / "start.json").is_file() or balance != archive._document(bookings["budget.json"]):
        raise ValueError("Missing start marker or changed booking ledger")
    return {"open_reservations": pending, "accounted_test_eur": str(ledger._total(balance)),
            "restart_blocked": True, "other_plan_blocked": bool(pending)}


def _verify(root, item, stage, *, runs=live_runs, marker=_MARKER):
    bookings = series_archive.snapshot(root / "live", stage)
    files = runs.snapshot(root, stage)
    if item != {"bookings": bookings, "runs": files}:
        raise ValueError("Restored live evidence mismatch")
    return {**marker, "stage": stage, "attempt_id": archive._document(bookings["start.json"])["attempt_id"],
            "restored_files": len(bookings) + len(files),
            "simulated_sends": sum(n.startswith("sent-") for n in bookings),
            "receipts": sum(n.startswith("receipt-") for n in bookings),
            **_review(root / "live", bookings), **runs.check(files, bookings, stage)}


def _publish(package, directory, verify, recheck):
    """Check a staged copy, recheck the complete source and install the start barrier first."""
    stage, item = next(reversed(package["stages"].items()))
    with TemporaryDirectory(prefix=".live-", dir=directory.parent) as tmp:
        root = Path(tmp).resolve()
        for folder, files in (("live", item["bookings"]), ("runs", item["runs"])):
            base = drill._new_folder(root / folder)
            for name, text in files.items():
                target = base / archives._safe_name(name)
                if target.parent != base and not target.parent.exists():
                    drill._new_folder(target.parent)
                worker.write_new(target, text.encode())
        result = verify(root, item, stage)
        recheck()
        target = drill._new_folder(directory)
        # Install the start barrier first. A failed publication must never be reused.
        for folder in ("live", "runs"):
            (root / folder).rename(target / folder)
            _sync_directory(target)
        if verify(target, item, stage) != result:
            raise ValueError("Restored report changed during publication")
        return result


def restore(path: Path, sha256: str, directory: Path) -> dict:
    """Recover a verified prefix to a new directory without launching the VM or a model."""
    drill._separate(directory, path)
    package = check(path, sha256)

    def recheck():
        if archive._read(path, _LIMIT) != _encode(package):
            raise ValueError("Live backup changed during recovery")

    return _publish(package, directory, _verify, recheck)
