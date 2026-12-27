"""Synchronize a synthetic worker with a separate checkpoint store, then kill it."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive as evidence, series_worker as series

_TIMEOUT = 120
_FINAL = series.STAGES[-1]


def _checkpoint(stage: str) -> None:
    print(f"{stage} {os.getpid()}", flush=True)
    if sys.stdin.buffer.readline(64).strip() != stage.encode("ascii") or stage == _FINAL:
        raise SystemExit(2)


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Checkpoint acknowledgement timed out")
        time.sleep(0.05)
    if archive._read(path, 1) != b"":
        raise ValueError("Invalid signal")


def _root(path: Path) -> Path:
    root = reject_symlinks(path)
    if root.resolve().is_relative_to(worker.WORKSPACE):
        raise ValueError("Keep the series outside the research workspace")
    return root


def wait(root: Path, stage: str) -> str:
    """Expose the digest only after validation and publication of the snapshot."""
    root = _root(root)
    series.STAGES.index(stage)
    _wait_for(root / f"{stage}.ready")
    raw = archive._read(root / "export" / f"{stage}.json", archive._ARCHIVE_LIMIT)
    result = hashlib.sha256(raw).hexdigest()
    if archive._read(root / f"{stage}.sha256", 64) != result.encode("ascii"):
        raise ValueError("Snapshot changed before transfer")
    return result


def acknowledge(root: Path, stage: str, checksum: str, artifact_id: str) -> None:
    """The uploader is trusted to supply its real, successful transfer receipt."""
    root = _root(root)
    if not re.fullmatch("[1-9][0-9]{0,30}", artifact_id) or wait(root, stage) != checksum:
        raise ValueError("Invalid external acknowledgement")
    worker._publish(root / f"{stage}.ack", {"sha256": checksum, "artifact_id": artifact_id})
    worker.write_new(root / f"{stage}.confirmed", b"")
    _wait_for(root / f"{stage}.accepted")


def _transfer(root, stage, previous, ids):
    source = root / "live"
    files = evidence.snapshot(source, stage)
    if previous:
        evidence._transition(previous, files, stage)
    raw = evidence.package(files, stage)
    checksum = hashlib.sha256(raw).hexdigest()
    worker.write_new(root / "export" / f"{stage}.json", raw)
    worker.write_new(root / f"{stage}.sha256", checksum.encode("ascii"))
    worker.write_new(root / f"{stage}.ready", b"")
    _wait_for(root / f"{stage}.confirmed")
    ack = archive._document(archive._read(root / f"{stage}.ack", 256).decode("utf-8"))
    artifact_id = ack.get("artifact_id")
    if (not isinstance(artifact_id, str) or not re.fullmatch("[1-9][0-9]{0,30}", artifact_id)
            or artifact_id in ids or ack != {"sha256": checksum, "artifact_id": artifact_id}
            or wait(root, stage) != checksum or evidence.snapshot(source, stage) != files):
        raise ValueError("Invalid acknowledgement or changed evidence")
    ids.add(artifact_id)
    return files


def run(root: Path) -> None:
    """Claim a fresh exchange directory. Never send a continue signal at the last stop."""
    root = drill._new_folder(_root(root))
    drill._new_folder(root / "export")
    options = drill._process_options("analysis.series_drill", "worker", "--root", str(root))
    previous, ids = None, set()
    with subprocess.Popen(**options, stdin=subprocess.PIPE) as process, ThreadPoolExecutor(1) as reader:
        try:
            for stage in series.STAGES:
                line = reader.submit(process.stdout.readline, 96).result(timeout=drill._TIMEOUT)
                if line.split() != [stage.encode("ascii"), str(process.pid).encode("ascii")]:
                    raise ValueError("Unexpected checkpoint or worker")
                previous = _transfer(root, stage, previous, ids)
                if process.poll() is not None:
                    raise ValueError("Worker lost during upload")
                if stage != _FINAL:
                    process.stdin.write(stage.encode("ascii") + b"\n")
                    process.stdin.flush()
                    worker.write_new(root / f"{stage}.accepted", b"")
        finally:
            process.kill()
            code = process.wait(timeout=drill._TIMEOUT)
        if code != (1 if os.name == "nt" else -signal.SIGKILL) or process.stdout.read(1):
            raise ValueError("Unexpected worker termination")
    if evidence.snapshot(root / "live", _FINAL) != previous:
        raise ValueError("Worker state changed at interruption")
    worker.write_new(root / f"{_FINAL}.accepted", b"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("run", "worker", "wait", "ack"):
        sub = commands.add_parser(name)
        sub.add_argument("--root", type=Path, required=True)
        if name in ("wait", "ack"):
            sub.add_argument("--stage", choices=series.STAGES, required=True)
        if name == "ack":
            sub.add_argument("--sha256", required=True)
            sub.add_argument("--artifact-id", required=True)
    check = commands.add_parser("verify")
    check.add_argument("--backup", type=Path, required=True)
    check.add_argument("--directory", type=Path, required=True)
    check.add_argument("--checksums", required=True)
    args = parser.parse_args()
    try:
        if args.action == "verify":
            result = evidence.verify(args.backup, args.directory, args.checksums.split(","))
            print(json.dumps(result, indent=2))
        elif args.action == "wait":
            print(wait(args.root, args.stage))
        elif args.action == "ack":
            acknowledge(args.root, args.stage, args.sha256, args.artifact_id)
        elif args.action == "worker":
            series.run(_root(args.root) / "live", _checkpoint)
        else:
            run(args.root)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Series stopped ({type(error).__name__}). Preserve all partial evidence.\n")


if __name__ == "__main__":
    main()
