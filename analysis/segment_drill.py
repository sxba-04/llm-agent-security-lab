"""Measure synchronous external checkpoints and restore after losing a synthetic worker."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from security_lab import archives, batch, study
from security_lab.budget import _sync_directory
from security_lab.documents import reject_symlinks

from . import delta_archive, live_drill, recovery_drill as drill, recovery_worker as writer
from . import segment_archive as archive, segment_runs, series_worker

_PROBE = 7
_LAST = _PROBE + len(series_worker.STAGES) - 1


def _outside(path):
    path = reject_symlinks(path)
    if path.resolve().is_relative_to(drill._ROOT):
        raise ValueError("Keep the load drill outside the checkout")
    return path


def _worker(directory):
    def pause(index):
        print(f"{index} {os.getpid()}", flush=True)
        if sys.stdin.buffer.readline(16) != f"{index}\n".encode() or index == _LAST:
            raise SystemExit(2)

    segment_runs.run(drill._new_folder(_outside(directory)), pause)


def _snapshot(root):
    files = {}
    total = 0

    def scan(folder):
        nonlocal total
        for path in folder.iterdir():
            if path.is_symlink() or path.is_junction():
                raise ValueError("Linked evidence")
            if path.is_dir():
                scan(path)
                continue
            if len(files) >= archive.MAX_FILES or path.lstat().st_nlink != 1:
                raise ValueError("Excessive or linked evidence")
            raw = study._read_bounded_input(path)
            total += len(raw)
            if total > archive.MAX_BYTES:
                raise ValueError("Excessive load evidence")
            files[path.relative_to(root).as_posix()] = raw

    scan(reject_symlinks(root))
    return files


def _unchanged(before, current, index):
    # During capture a new base must also preserve the preceding evidence.
    for name, raw in before.items():
        if name.startswith("probe/") or current.get(name) == raw:
            continue
        if index < _PROBE and name.endswith("/manifest.json") and name in current:
            old, new = archives._json(raw), archives._json(current[name])
            if (old["state"] == "running" and new["state"] == "completed"
                    and new["runs"][:len(old["runs"])] == old["runs"]
                    and {**old, "runs": new["runs"], "state": "completed",
                         "completed_runs": new["completed_runs"]} == new):
                continue
        raise ValueError("Previously confirmed evidence changed")


def _read_segment(folder, index, digest):
    previous = None
    volume = {}

    def inspect(position, files):
        nonlocal previous, volume
        current = {k: v for k, v in files.items() if k.startswith("volume/")}
        if position < _PROBE:
            _unchanged(volume, current, position)
            volume = current
            return
        if previous and current != volume:
            raise ValueError("Changes after volume completion")
        volume = current
        item = {area: {k.removeprefix(prefix): raw.decode() for k, raw in files.items() if k.startswith(prefix)}
                for area, prefix in (("bookings", "probe/live/"), ("runs", "probe/runs/"))}
        stage = series_worker.STAGES[position - _PROBE]
        previous = delta_archive._validated(item, previous, stage)

    return archive.recover(folder, index, digest, on_step=inspect)


def verify(backup: Path, sha256: str, directory: Path, index: int = _LAST) -> dict:
    """Check a fresh restore without a source tree of run data, a worker or any replay."""
    directory = _outside(directory)
    drill._separate(directory, backup)
    if directory.exists():
        raise FileExistsError(directory)
    files = _read_segment(backup, index, sha256)
    with TemporaryDirectory(dir=directory.parent, prefix=".segment-") as scratch:
        root = Path(scratch)
        for name, raw in files.items():
            dest = root / archives._safe_name(name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(raw)
        result = segment_runs.check(root, index)
        if _snapshot(root) != files or _read_segment(backup, index, sha256) != files:
            raise ValueError("Restore or segment changed during verification")
        # Never populate an existing destination. Publish the booking barrier first.
        target = drill._new_folder(directory)
        for name in ("probe", "volume"):
            if (root / name).exists():
                (root / name).rename(target / name)
        _sync_directory(target)
        if _snapshot(target) != files:
            raise ValueError("Published restore differs from returned files")
    return {**result, "restored_files": len(files), "sha256": sha256, "index": index}


def _checkpoint(folder, series, index, previous, prior):
    started = monotonic()
    root = folder / "source"
    files = _snapshot(root)
    _unchanged(previous, files, index)
    if index < _PROBE:
        checked = segment_runs.check(root, index)
    else:
        # The complete study was checked at step 6. Only the probe may grow now.
        if sum(name.startswith("volume/") for name in files) != prior["check"]["workspace_files"]:
            raise ValueError("Growth after volume completion")
        checked = {**prior["check"], "probe": segment_runs.check_probe(root, index)}
    packet, comparison, count = archive.create(index, series, files, previous, prior and prior["sha256"])
    name = archive.filename(index)
    original = folder / "outgoing" / name
    writer.write_new(original, packet)
    digest = hashlib.sha256(packet).hexdigest()
    base = archive.base(index)
    incoming = folder / f"incoming-{base:02d}"
    if base == index:
        drill._new_folder(incoming)
    ready = monotonic()
    live_drill._receive_copy(incoming / name, original, digest)
    returned = monotonic()
    if _read_segment(incoming, index, digest) != files or _snapshot(root) != files:
        raise ValueError("Unconfirmed evidence at checkpoint")
    verified = monotonic()
    row = {"index": index, "base": base, "file": name, "sha256": digest, "check": checked,
           "bytes": len(packet), "comparison_bytes": comparison, "members": count, "files": len(files),
           "prepare_seconds": ready - started, "wait_seconds": returned - ready,
           "verify_seconds": verified - returned, "verified_utc": live_drill._now()}
    writer._publish(folder / f"confirmed-{index:02d}.json", row)
    return files, row


def _capture(folder):
    series = uuid4().hex
    options = drill._process_options("analysis.segment_drill", "worker", "--directory", str(folder / "source"))
    rows = []
    previous = {}
    with subprocess.Popen(**options, stdin=subprocess.PIPE) as process, ThreadPoolExecutor(1) as reader:
        try:
            for index in range(1, _LAST + 1):
                line = reader.submit(process.stdout.readline, 96).result(timeout=300)
                if line != f"{index} {process.pid}\n".encode() or process.poll() is not None:
                    raise ValueError("Missing or unexpected worker barrier")
                previous, row = _checkpoint(folder, series, index, previous, rows[-1] if rows else None)
                rows.append(row)
                if index != _LAST:
                    process.stdin.write(f"{index}\n".encode())
                    process.stdin.flush()
        finally:
            process.kill()
            code = process.wait(timeout=30)
        if code != -signal.SIGKILL or process.stdout.read(1):
            raise ValueError("Unexpected worker termination")
    return rows


def run(directory: Path) -> dict:
    if not sys.platform.startswith("linux"):
        raise ValueError("Process-loss capture requires Linux")
    source = batch.provenance()
    if source["git_status"] != "" or not source["git_commit"]:
        raise ValueError("Use a clean checkout")
    folder = drill._new_folder(_outside(directory))
    drill._new_folder(folder / "outgoing")
    rows = _capture(folder)
    stopped = live_drill._now()
    start = monotonic()
    recovery = drill._new_folder(folder / "recovery")
    # Fetch only the final segment again. No earlier return can supply a missing member.
    for row in rows[archive.base(_LAST) - 1:]:
        path = recovery / row["file"]
        live_drill._receive_copy(path, folder / "outgoing" / path.name, row["sha256"])
    returned = monotonic()
    final = rows[-1]
    result = verify(recovery, final["sha256"], folder / "restored")
    end = monotonic()
    if (result != {**final["check"], "restored_files": final["files"], "sha256": final["sha256"], "index": _LAST}
            or result["source_commit"] != source["git_commit"] or batch.provenance() != source):
        raise ValueError("Changed checkout or different recovery")
    report = {"engineering_only": True, "model_api_requests": 0, "stop": "SIGKILL", "stopped_utc": stopped,
              "checkpoints": rows, "retrieval_seconds": returned - start, "restore_seconds": end - returned,
              "recovery": result}
    writer._publish(folder / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("worker", "run", "verify"):
        command = commands.add_parser(action)
        command.add_argument("--directory", type=Path, required=True)
        if action == "verify":
            command.add_argument("--backup", type=Path, required=True)
            command.add_argument("--sha256", required=True)
            command.add_argument("--index", type=int, default=_LAST)
    args = parser.parse_args()
    try:
        if args.action == "worker":
            _worker(args.directory)
            return
        if args.action == "run":
            report = run(args.directory)["recovery"]
        else:
            report = verify(args.backup, args.sha256, args.directory, args.index)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Load drill stopped ({type(error).__name__}). Preserve partial files.\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
