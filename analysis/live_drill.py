"""Synchronously back up an active synthetic campaign before cutting power to a disposable VM."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

from security_lab.documents import reject_symlinks

from . import live_archive, recovery_drill as drill, recovery_worker as writer
from . import series_worker as series, vm_drill as vm, vm_evidence

_FINAL = series.STAGES[-1]
_AFTER = "08-recovery.json"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _receive_copy(path, original, digest):
    """Only a separate returned file can release the guest. The courier proves its remote origin."""
    if path.exists() or path.is_symlink():
        raise FileExistsError("Premature return")
    print(json.dumps({"return": path.name, "source": original.name, "sha256": digest,
                      "directory": path.parent.name}), flush=True)
    deadline = time.monotonic() + 900
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Missing backup return")
        time.sleep(0.25)
    if reject_symlinks(path).samefile(original):
        raise ValueError("Expected a separate return")


class FullSnapshots:
    """Each cumulative file can be restored on its own."""
    mode = "live"
    archive = live_archive

    @staticmethod
    def backup(returned):
        return returned

    @staticmethod
    def recovery_paths(folder, confirmations):
        return [(folder / "incoming" / _AFTER, confirmations[-1])]


def _confirm(copy, digest, image_hash, boot, stages, target, protocol=FullSnapshots):
    package = protocol.archive.check(copy, digest)
    if (package["image_sha256"] != image_hash or package["boot"] != boot
            or package["stages"] != stages or tuple(package["stages"]) != tuple(stages)):
        raise ValueError("Return does not match the observed series")
    result = protocol.archive.restore(copy, digest, target)
    if result["stage"] != next(reversed(stages)) or result["restart_blocked"] is not True:
        raise ValueError("Restored checkpoint was not locked")
    return result


def _capture(process, folder, expected, protocol=FullSnapshots):
    history = drill._new_folder(folder / "frames")
    boot, raw = vm._receive(process, "boot")
    vm_evidence.check_boot(boot)
    vm._ack(process, history, "boot", raw)
    stages = {}
    confirmations = []
    for index, stage in enumerate(series.STAGES, 1):
        payload, raw = vm._receive(process, stage)
        stages[stage] = payload
        name = f"{index:02d}-{stage}.json"
        source = folder / "outgoing" / name
        returned = folder / "incoming" / name
        digest = protocol.archive.write(source, expected, boot, stages)
        _receive_copy(returned, source, digest)
        report = _confirm(protocol.backup(returned), digest, expected, boot, stages,
                          folder / f"checked-{index}", protocol)
        # No retry of a partial acknowledgement. The guest cannot advance on an incomplete message.
        row = {"file": name, "sha256": digest, "verified_utc": _now(), "recovery": report}
        writer._publish(history / (stage + ".verified.json"), row)
        vm._ack(process, history, stage, raw)
        confirmations.append(row)

    cut, _ = vm._receive(process, "cut")
    vm_evidence.check_cut(cut, stages[_FINAL]["bookings"])
    return boot, stages, confirmations, cut


def _recover(folder, original, captured, image_hash, image, protocol=FullSnapshots):
    boot, stages, confirmations, cut = captured
    stopped = _now()
    final = confirmations[-1]
    returns = protocol.recovery_paths(folder, confirmations)
    # Only copies returned after SIGKILL may feed the independent restore.
    for path, row in returns:
        _receive_copy(path, folder / "outgoing" / row["file"], row["sha256"])
        if path.samefile(folder / "incoming" / row["file"]) or vm._hash(path) != row["sha256"]:
            raise ValueError("Reused or inconsistent post-failure return")
    backup = protocol.backup(returns[-1][0])
    recovered = _confirm(backup, final["sha256"], image_hash, boot, stages, folder / "restored", protocol)
    if recovered != final["recovery"]:
        raise ValueError("Post-failure recovery differs from the previous check")
    restored_at = _now()

    # Forensics are separate. Never boot or repair the original disk.
    clone = drill._new_folder(folder / "inspect")
    disk_hash = vm._clone(original, clone)
    with vm._machine(image, image_hash, clone, protocol.mode + "-inspect") as process:
        inspected, _ = vm._receive(process, "inspected")
        last = stages[_FINAL]
        vm_evidence.check_cold_copy(boot, cut, inspected, last["bookings"], "runs", last["runs"])
    if vm._hash(original) != disk_hash:
        raise ValueError("Original disk changed")
    for row in confirmations:
        if any(vm._hash(folder / part / row["file"]) != row["sha256"] for part in ("outgoing", "incoming")):
            raise ValueError("A confirmed checkpoint changed")
    if any(vm._hash(path) != row["sha256"] for path, row in returns):
        raise ValueError("Post-failure return changed")
    report = {"engineering_only": True, "model_api_requests": 0, "paid_run_authorized": False,
              "image_sha256": image_hash, "disk_sha256": disk_hash, "boot": boot, "cut": cut,
              "stop": "SIGKILL", "stopped_utc": stopped, "checkpoints": confirmations,
              "restored_utc": restored_at, "recovery": recovered, "inspected": inspected}
    writer._publish(folder / "report.json", report)
    return report


def run(image: Path, expected: str, directory: Path, *, protocol=FullSnapshots) -> dict:
    if sys.platform != "linux" or not os.geteuid():
        raise ValueError("Use an unprivileged Linux host")
    image = reject_symlinks(image)
    drill._separate(image, directory)
    vm._image(image, expected)
    folder = drill._new_folder(directory)
    for part in ("outgoing", "incoming"):
        drill._new_folder(folder / part)
    disk = vm._disk(folder)
    with vm._machine(image, expected, folder, protocol.mode + "-capture") as process:
        captured = _capture(process, folder, expected, protocol)
    return _recover(folder, disk, captured, expected, image, protocol)


def main(protocol=FullSnapshots, description=__doc__):
    parser = argparse.ArgumentParser(description=description)
    commands = parser.add_subparsers(dest="action", required=True)
    execution = commands.add_parser("run")
    execution.add_argument("--image", required=True, type=Path)
    execution.add_argument("--image-sha256", required=True)
    recovery = commands.add_parser("verify")
    recovery.add_argument("--backup", required=True, type=Path)
    recovery.add_argument("--sha256", required=True)
    for command in (execution, recovery):
        command.add_argument("--directory", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "run":
        outcome = run(args.image, args.image_sha256, args.directory, protocol=protocol)["recovery"]
    else:
        outcome = protocol.archive.restore(args.backup, args.sha256, args.directory)
    print(json.dumps(outcome, indent=2))


if __name__ == "__main__":
    main()
