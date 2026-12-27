"""One private host-side backup of the synthetic controls and ordered VM snapshots."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from security_lab import archives, study
from security_lab.budget import _sync_directory
from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive, series_worker as series, vm_evidence

_MARKER = {**worker.MARKER, "kind": "synthetic-vm-backup", "model_api_requests": 0, "paid_run_authorized": False}
_FIELDS = _MARKER.keys() | {"image_sha256", "boot", "controls", "stages"}
_LIMIT = 1024 * 1024
_CONTROLS = {drill._INDEX, *(stage + ".json" for stage in worker.CHECKPOINTS)}


def _digest(value):
    if not isinstance(value, str) or not study.SHA256.fullmatch(value):
        raise ValueError("Invalid VM checksum")
    return value


def _files(files, names, limit):
    vm_evidence._fields(files, names)
    if any(not isinstance(text, str) or len(text.encode("utf-8")) > limit for text in files.values()):
        raise ValueError("Invalid VM member")
    return {name: files[name] for name in sorted(names)}


def _controls(controls):
    vm_evidence._fields(controls, {"index_sha256", "files"})
    return {"index_sha256": _digest(controls["index_sha256"]),
            "files": _files(controls["files"], _CONTROLS, archive._ARCHIVE_LIMIT)}


def _control_input(root, controls):
    source = drill._new_folder(root / "control-input")
    for name in _CONTROLS:
        worker.write_new(source / name, controls["files"][name].encode("utf-8"))
    return source


def check_controls(controls: dict) -> None:
    """Require a complete verified recovery of all five controls before host acknowledgement."""
    controls = _controls(controls)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        drill.verify(_control_input(root, controls), root / "checked", controls["index_sha256"])


def _ordered(value):
    if isinstance(value, dict):
        return {key: _ordered(value[key]) for key in sorted(value)}
    return value


def _package(image_sha256, boot, controls, stages):
    vm_evidence.check_boot(boot)
    if not isinstance(stages, dict) or tuple(stages) != series.STAGES:
        raise ValueError("Expected the seven VM snapshots in order")
    history = {stage: _files(stages[stage], series_archive._names(stage), archive._MEMBER_LIMIT)
               for stage in series.STAGES}
    return {**_MARKER, "image_sha256": _digest(image_sha256), "boot": _ordered(boot),
            "controls": _controls(controls), "stages": history}


def _encode(package):
    raw = (json.dumps(package, allow_nan=False, indent=2) + "\n").encode("utf-8")
    if len(raw) > _LIMIT:
        raise ValueError("Oversized VM backup")
    return raw


def _verify(package, target=None):
    """Reuse both offline verifiers. Reject bad histories before creating the final target."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        controls = package["controls"]
        control_input = _control_input(root, controls)
        snapshots = drill._new_folder(root / "series-input")
        checksums = []
        for stage in series.STAGES:
            raw = series_archive.package(package["stages"][stage], stage)
            worker.write_new(snapshots / f"{stage}.json", raw)
            checksums.append(hashlib.sha256(raw).hexdigest())

        def unpack(directory):
            return {"series": series_archive.verify(snapshots, directory / "series", checksums),
                    "controls": drill.verify(control_input, directory / "controls", controls["index_sha256"])}

        checked = unpack(root)
        if target is not None and unpack(drill._new_folder(target)) != checked:
            raise ValueError("Restored VM reports changed")
        return checked


def _path(path):
    path = reject_symlinks(path)
    archives._safe_name(path.name)
    if path.resolve().is_relative_to(worker.WORKSPACE):
        raise ValueError("Keep VM backups outside the research workspace")
    return path


def write_backup(path: Path, image_sha256: str, boot: dict, controls: dict,
                 stages: dict[str, dict[str, str]]) -> str:
    """Publish a verified, write-once JSON file and return its detached SHA-256."""
    path = _path(path)
    package = _package(image_sha256, boot, controls, stages)
    raw = _encode(package)
    _verify(package)
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(path.parent)
    if archive._read(path, _LIMIT) != raw:
        raise ValueError("VM backup changed during publication")
    return hashlib.sha256(raw).hexdigest()


def restore(path: Path, expected: str, directory: Path) -> dict:
    """Reconstruct both drills from the detached reference without a VM, worker or disk."""
    path = _path(path)
    drill._separate(directory, path)
    raw = archive._read(path, _LIMIT)
    if hashlib.sha256(raw).hexdigest() != _digest(expected):
        raise ValueError("VM backup checksum mismatch")
    data = archives._json(raw)
    vm_evidence._fields(data, _FIELDS)
    package = _package(data["image_sha256"], data["boot"], data["controls"], data["stages"])
    if _encode(package) != raw:
        raise ValueError("Noncanonical or unsupported VM backup")
    result = _verify(package, directory)
    if archive._read(path, _LIMIT) != raw:
        raise ValueError("VM backup changed during recovery")
    return result
