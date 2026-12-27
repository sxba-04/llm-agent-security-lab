"""Incremental, write-once checkpoints for the two-run synthetic VM drill."""
import hashlib
from itertools import islice
from pathlib import Path

from security_lab import archives

from . import live_archive, multi_runs, recovery_archive as archive, recovery_drill as drill
from . import series_archive, series_worker as series, vm_backup, vm_evidence

_MARKER = {**live_archive._MARKER, "kind": "synthetic-multi-delta"}
_LIMIT = live_archive._LIMIT
_AREAS = ("bookings", "runs")


def filename(stage: str) -> str:
    return f"{series.STAGES.index(stage) + 1:02d}-{stage}.json"


def _validated(item, previous, stage):
    vm_evidence._fields(item, set(_AREAS))
    bookings = vm_backup._files(item["bookings"], series_archive._names(stage), archive._MEMBER_LIMIT)
    runs = vm_backup._files(item["runs"], multi_runs._names(stage), multi_runs._MAX_BYTES)
    multi_runs.check(runs, bookings, stage)
    if previous:
        series_archive._transition(previous["bookings"], bookings, stage)
        # Only the first receipt closes a run. The second adds a separate
        # partial record and cannot change any previously committed file.
        before = previous["runs"]
        if stage == "receipt-1":
            live_archive._extend(before, runs, stage)
        elif any(runs.get(name) != text for name, text in before.items()):
            raise ValueError("Previous run evidence changed")
    return {"bookings": bookings, "runs": runs}


def _packets(image_sha256, boot, stages):
    """Derive the only valid byte sequence for an observed history."""
    if not isinstance(stages, dict) or not stages or tuple(stages) != series.STAGES[:len(stages)]:
        raise ValueError("Expected an ordered nonempty checkpoint prefix")
    vm_evidence.check_boot(boot)
    header = {"image_sha256": vm_backup._digest(image_sha256), "boot": vm_backup._ordered(boot)}
    previous, packets = {}, []
    for stage, item in stages.items():
        current = _validated(item, previous, stage)
        changes = {area: {name: text for name, text in files.items() if previous.get(area, {}).get(name) != text}
                   for area, files in current.items()}
        prior = hashlib.sha256(packets[-1]).hexdigest() if packets else None
        packets.append(live_archive._encode({**_MARKER, **header, "stage": stage,
                                             "previous_sha256": prior, "changes": changes}))
        previous, header = current, {}
    return packets


def _read(folder):
    folder = vm_backup._path(folder)
    names = {path.name for path in islice(folder.iterdir(), len(series.STAGES) + 1)}
    stages = series.STAGES[:len(names)]
    if names != {filename(stage) for stage in stages}:
        raise ValueError("Unexpected checkpoint inventory")
    return [archive._read(folder / filename(stage), _LIMIT) for stage in stages]


def write(path: Path, image_sha256: str, boot: dict, stages: dict[str, dict]) -> str:
    """Verify every predecessor and publish only the next changes, exactly once."""
    path = vm_backup._path(path)
    packets = _packets(image_sha256, boot, stages)
    if path.name != filename(next(reversed(stages))):
        raise ValueError("Unexpected checkpoint filename")
    if path.exists():
        raise FileExistsError(path)
    if _read(path.parent) != packets[:-1]:
        raise ValueError("Previous checkpoints differ from the observed series")
    digest = live_archive._write_new(path, packets[-1])
    if _read(path.parent) != packets:
        raise ValueError("Checkpoint changed during publication")
    return digest


def _unpack(packets, sha256):
    # Walk back from the trusted tip before interpreting any file contents.
    links = []
    for raw in reversed(packets):
        if hashlib.sha256(raw).hexdigest() != vm_backup._digest(sha256):
            raise ValueError("Incorrect checkpoint checksum")
        data = archives._json(raw)
        sha256 = data["previous_sha256"]
        links.append(data)
    if not links or sha256 is not None:
        raise ValueError("Missing initial checkpoint")
    image, boot = links[-1]["image_sha256"], links[-1]["boot"]
    stages, previous = {}, {}
    for stage, data in zip(series.STAGES[:len(links)], reversed(links), strict=True):
        changes = data["changes"]
        vm_evidence._fields(changes, set(_AREAS))
        stages[stage] = previous = {area: {**previous.get(area, {}), **changes[area]} for area in _AREAS}
    # Re-encoding enforces the exact changed-file inventory, including
    # omission of unchanged members and repeated headers.
    if _packets(image, boot, stages) != packets:
        raise ValueError("Inconsistent or noncanonical checkpoint chain")
    return {**_MARKER, "image_sha256": image, "boot": boot, "stages": stages}


def check(folder: Path, sha256: str) -> dict:
    """Reconstruct a complete prefix against its independently retained last digest."""
    try:
        return _unpack(_read(folder), sha256)
    except (AttributeError, IndexError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError("Malformed checkpoint chain") from error


def restore(folder: Path, sha256: str, directory: Path) -> dict:
    """Restore a prefix to a fresh directory without running the campaign."""
    drill._separate(directory, folder)
    package = check(folder, sha256)

    def verify(root, item, stage):
        return live_archive._verify(root, item, stage, runs=multi_runs, marker=_MARKER)

    def recheck():
        if check(folder, sha256) != package:
            raise ValueError("Checkpoint chain changed during recovery")

    return live_archive._publish(package, directory, verify, recheck)
