"""Stop only a new offline test VM. Inspect a disk copy and recover separately."""
import argparse
from contextlib import contextmanager
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import select
import shutil
import signal
import stat
import subprocess
import sys
import time

from security_lab import archives
from security_lab.budget import _sync_directory
from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive, series_worker, vm_backup, vm_evidence

_DISK = "disk.raw"
_SIZE = 96 * 1024**2
_ENV = {"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}


def _hash(path):
    info = reject_symlinks(path).lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= _SIZE:
        raise ValueError("Invalid VM file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _image(image, expected):
    raw = archive._read(image / "image.json", 1024)
    if (hashlib.sha256(raw).hexdigest() != expected
            or archives._json(raw) != {n: _hash(image / n) for n in ("vmlinuz", "initramfs.gz")}):
        raise ValueError("Unexpected kernel, initramfs or image manifest")


def _tool(name):
    exe = shutil.which(name)
    if not exe or not Path(exe).is_absolute():
        raise ValueError("Missing VM prerequisite or relative executable")
    return exe


def _disk(directory):
    path = directory / _DISK
    with path.open("xb") as stream:
        stream.truncate(_SIZE)
    subprocess.run([_tool("mke2fs"), "-q", "-t", "ext4", "-E", "lazy_itable_init=0,lazy_journal_init=0",
                    str(path)], env=_ENV, stdin=subprocess.DEVNULL, check=True, timeout=60)
    _sync_directory(directory)
    return path


def _command(image, mode):
    if mode not in ("capture", "inspect", "live-capture", "live-inspect", "multi-capture", "multi-inspect"):
        raise ValueError("Unexpected VM mode")
    return [_tool("qemu-system-x86_64"), "-nodefaults", "-machine", "pc,accel=tcg", "-cpu", "max",
            "-smp", "2", "-m", "512", "-nic", "none", "-display", "none", "-monitor", "none",
            "-no-reboot", "-serial", "stdio", "-kernel", str(image / "vmlinuz"),
            "-initrd", str(image / "initramfs.gz"), "-append", "console=ttyS0,115200 quiet loglevel=3 panic=1 lab=" + mode,
            "-drive", "file=disk.raw,format=raw,if=virtio,cache=writethrough"]


@contextmanager
def _machine(image, expected, folder, mode):
    _image(image, expected)
    with subprocess.Popen(_command(image, mode), cwd=folder, env=_ENV, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, bufsize=0) as process:
        try:
            yield process
            if process.poll() is not None:
                raise ValueError("Guest exited before controlled stop")
        finally:
            process.kill()
            code = process.wait(timeout=30)
        if code != -signal.SIGKILL or process.stdout.read(1):
            raise ValueError("Unexpected shutdown or unconsumed evidence")


def _line(stream):
    deadline = time.monotonic() + 180
    raw = bytearray()
    while len(raw) <= archive._ARCHIVE_LIMIT:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
            raise TimeoutError("Guest did not reach checkpoint")
        chunk = os.read(stream.fileno(), 8192)
        if not chunk:
            break
        raw.extend(chunk)
        if b"\n" in chunk:
            if len(raw) <= archive._ARCHIVE_LIMIT and raw.count(b"\n") == 1 and raw.endswith(b"\n"):
                return bytes(raw[:-1])
            break
    raise ValueError("Invalid or incomplete guest transmission")


def _receive(process, kind):
    raw = _line(process.stdout)
    if not raw.startswith(b"LAB "):
        raise ValueError("Unexpected guest output before " + kind)
    frame = archives._json(raw[4:])
    vm_evidence._fields(frame, {"kind", "payload"})
    if frame["kind"] != kind or not isinstance(frame["payload"], dict):
        raise ValueError("Guest checkpoint out of order")
    return frame["payload"], raw


def _ack(process, folder, kind, raw):
    worker.write_new(folder / (kind + ".frame"), raw + b"\n")
    ack = (kind + " " + hashlib.sha256(raw).hexdigest() + "\n").encode("ascii")
    if process.stdin.write(ack) != len(ack):
        raise ValueError("Incomplete checkpoint acknowledgement")


def _confirm(backup, copy, digest, folder):
    print("backup_sha256=" + digest, flush=True)
    if copy is not None:
        deadline = time.monotonic() + 900
        while not copy.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("No second backup copy received")
            time.sleep(1)
        if copy.samefile(backup):
            raise ValueError("Expected an independent copy")
    vm_backup.restore(copy or backup, digest, folder / "precheck")


def _capture(process, folder, backup, copy, expected):
    history = drill._new_folder(folder / "checkpoints")
    boot, raw = _receive(process, "boot")
    vm_evidence.check_boot(boot)
    _ack(process, history, "boot", raw)
    controls, raw = _receive(process, "controls")
    vm_backup.check_controls(controls)
    _ack(process, history, "controls", raw)
    stages = {}
    previous = None
    for stage in series_worker.STAGES:
        files, raw = _receive(process, stage)
        if previous is None:
            series_archive._inspect(files, stage)
        else:
            series_archive._transition(previous, files, stage)
        stages[stage] = previous = files
        if stage == series_worker.STAGES[-1]:
            digest = vm_backup.write_backup(backup, expected, boot, controls, stages)
            _confirm(backup, copy, digest, folder)
        _ack(process, history, stage, raw)
    cut, _ = _receive(process, "cut")
    vm_evidence.check_cut(cut, previous)
    return boot, controls, previous, cut, digest


def _clone(original, directory):
    digest = _hash(original)
    target = directory / _DISK
    with original.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
        dst.flush()
        os.fsync(dst.fileno())
    _sync_directory(directory)
    if target.stat().st_size != _SIZE or _hash(target) != digest:
        raise ValueError("Disk copy mismatch")
    return digest


def run(image, expected, directory, backup, copy=None):
    if sys.platform != "linux" or not os.geteuid():
        raise ValueError("Use an unprivileged Linux host")
    image = reject_symlinks(image)
    for left, right in combinations(filter(None, (image, directory, backup, copy)), 2):
        drill._separate(left, right)
    if backup.exists() or (copy is not None and copy.exists()):
        raise FileExistsError("Fresh backup paths required")
    _image(image, expected)
    folder = drill._new_folder(directory)
    disk = _disk(folder)
    with _machine(image, expected, folder, "capture") as process:
        boot, controls, files, cut, digest = _capture(process, folder, backup, copy, expected)
    clone = drill._new_folder(folder / "inspect")
    disk_hash = _clone(disk, clone)
    with _machine(image, expected, clone, "inspect") as process:
        inspected, _ = _receive(process, "inspected")
        vm_evidence.check_restart(boot, cut, inspected, files, controls["files"])
    result = vm_backup.restore(copy or backup, digest, folder / "restored")
    if _hash(disk) != disk_hash or _hash(backup) != digest:
        raise ValueError("Original evidence changed")
    report = {"engineering_only": True, "model_api_requests": 0, "paid_run_authorized": False,
              "image_sha256": expected, "backup_sha256": digest, "second_copy_checked": copy is not None,
              "disk_sha256": disk_hash, "stop": "SIGKILL", "boot": boot, "cut": cut,
              "inspected": inspected, "recovery": result}
    worker._publish(folder / "report.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    execute = commands.add_parser("run")
    execute.add_argument("--image", required=True, type=Path)
    execute.add_argument("--image-sha256", required=True)
    execute.add_argument("--wait-for-copy", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--sha256", required=True)
    for command in (execute, verify):
        command.add_argument("--directory", required=True, type=Path)
        command.add_argument("--backup", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "run":
        outcome = run(args.image, args.image_sha256, args.directory, args.backup, args.wait_for_copy)["recovery"]
    else:
        outcome = vm_backup.restore(args.backup, args.sha256, args.directory)
    print(json.dumps(outcome, indent=2))
