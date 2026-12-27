"""Offline-only guest for the disposable VM power-loss exercise."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from scripts import check_worker_isolation
from security_lab import budget
from security_lab.documents import reject_symlinks

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive as evidence, series_worker as series


_ROOT = Path("/data/lab")
_FINAL = series.STAGES[-1]
_TEMP = re.compile(r"budget\.json\.[0-9a-f]{32}\.tmp")
_SOCKET_TEST = ("tests.test_sender_isolation.SenderTests."
                "test_linux_seccomp_on_disposable_local_socket_without_external_requests")


def _emit(kind: str, payload: dict) -> None:
    raw = b"LAB " + json.dumps({"kind": kind, "payload": payload}, allow_nan=False,
                              separators=(",", ":")).encode("ascii")
    sys.stdout.buffer.write(raw + b"\n")
    sys.stdout.buffer.flush()
    if kind in ("cut", "inspected"):
        # A normal return must NEVER complete the interrupted ledger write.
        sys.stdin.buffer.read(1)
        raise SystemExit(2)
    ack = f"{kind} {hashlib.sha256(raw).hexdigest()}\n".encode("ascii")
    if sys.stdin.buffer.readline(len(ack) + 1) != ack:
        raise ValueError("Missing or incorrect host acknowledgement")


def _identity() -> dict:
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    return {"boot_id": str(UUID(boot)), "kernel": os.uname().release}


def _environment(action: str) -> dict:
    if sys.platform != "linux" or os.geteuid() != 1000 or os.getuid() != 1000:
        raise ValueError("Expected Linux guest UID 1000")
    if action not in ("capture", "inspect"):
        raise ValueError("Unexpected guest operation")
    root = reject_symlinks(_ROOT)
    mounts = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    device = root.stat().st_dev
    expected = f"{os.major(device)}:{os.minor(device)}"
    mounted = [fields for fields in map(str.split, mounts) if fields[4:5] == ["/data"]]
    if (len(mounted) != 1 or len(mounted[0]) < 10 or mounted[0][2:4] != [expected, "/"]
            or mounted[0][-4:-1] != ["-", "ext4", "/dev/vda"] or not root.is_dir()):
        raise ValueError("Expected a separate ext4 data disk on /dev/vda")
    flags = set(mounted[0][5].split(","))
    mode = "rw" if action == "capture" else "ro"
    if not {"nodev", "nosuid", "noexec"} <= flags or flags & {"rw", "ro"} != {mode}:
        raise ValueError("Unexpected guest disk mount flags")
    interfaces = [name for _, name in socket.if_nameindex()]
    if interfaces != ["lo"]:
        raise ValueError("Expected just the guest loopback interface")
    return {"uid": os.geteuid(), "filesystem": "ext4", "interfaces": interfaces}


def _seccomp() -> str:
    """Run only the existing local-socket test. A skip is never a pass."""
    check = subprocess.run([sys.executable, "-B", "-S", "-m", "unittest", "-q", _SOCKET_TEST],
                           cwd=Path(__file__).resolve().parents[1], env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    if check.returncode or b"Ran 1 test in " not in check.stderr:
        return "failed"
    return "passed" if check.stderr.rstrip().endswith(b"\nOK") else "skipped"


def _controls(root: Path) -> dict[str, str]:
    folder = reject_symlinks(root / "control-backup")
    names = {drill._INDEX, *(stage + ".json" for stage in worker.CHECKPOINTS)}
    if {p.name for p in folder.iterdir()} != names:
        raise ValueError("Unexpected control files")
    return {name: archive._read(folder / name, archive._ARCHIVE_LIMIT).decode("utf-8")
            for name in sorted(names)}


def _prefix(ledger: dict) -> bytes:
    # Stop after the state change in the third row, before its metadata and
    # settlement timestamp. The candidate must remain incomplete JSON.
    raw = json.dumps(ledger, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    marker = b'"state": "settled"'
    if raw.count(marker) != 3:
        raise ValueError("Expected three candidate settlements")
    return raw[:raw.rindex(marker) + len(marker)]


def _partial(live: Path, files: dict) -> dict:
    extras = {p.name for p in live.iterdir()} - files.keys()
    if len(extras) != 2 or "budget.json.lock" not in extras:
        raise ValueError("Expected one lock and one pending file")
    extras.remove("budget.json.lock")
    name, = extras
    if not _TEMP.fullmatch(name):
        raise ValueError("Unexpected temporary filename")
    pid = archive._read(live / "budget.json.lock", 16)
    if not re.fullmatch(rb"[1-9][0-9]*", pid):
        raise ValueError("Invalid lock owner")
    before = archive._document(files["budget.json"])
    last = list(before["reservations"].values())[-1]
    last.update(state="settled", amount_eur=drill._SETTLED)
    prefix = archive._read(live / name, archive._MEMBER_LIMIT)
    if prefix != _prefix(before):
        raise ValueError("Inconsistent pending settlement")
    return {"temp_name": name, "lock_pid": int(pid), "prefix_length": len(prefix),
            "prefix_sha256": hashlib.sha256(prefix).hexdigest()}


def _interrupt(live: Path, files: dict) -> None:
    """Pause inside the actual BudgetLedger settlement, before replace()."""
    ledger = budget.BudgetLedger(live / "budget.json")
    rows = evidence._inspect(files, _FINAL)
    reservation, = (rid for rid, row in rows.items() if row["state"] == "reserved")

    def partial_dump(value, handle, **kwargs):
        full = json.dumps(value, **kwargs).encode("utf-8") + b"\n"
        prefix = _prefix(value)
        if not full.startswith(prefix) or len(prefix) >= len(full):
            raise ValueError("Invalid interruption point")
        # Write exact Linux bytes, including in cross-platform fixture tests.
        handle.buffer.write(prefix)
        handle.flush()
        os.fsync(handle.fileno())
        budget._sync_directory(live)
        observed = _partial(live, files)
        if observed["lock_pid"] != os.getpid() or not os.path.samestat(
                os.fstat(handle.fileno()), (live / observed["temp_name"]).lstat()):
            raise ValueError("Wrong pending write or lock")
        _emit("cut", {**observed, "full_length": len(full)})
        raise RuntimeError("Unexpected return from interruption point")

    # Restrict the fault to serialization in this dedicated synthetic guest.
    writer = SimpleNamespace(loads=json.loads, dumps=json.dumps, dump=partial_dump)
    with patch.object(budget, "json", writer):
        ledger.settle(reservation, drill._SETTLED)
    raise RuntimeError("Missed interruption point")


def _capture(root: Path, environment: dict) -> None:
    if any(root.iterdir()):
        raise ValueError("A fresh test disk is mandatory")
    report = check_worker_isolation.run_probe()
    checks = report["checks"]
    if (report["status"] != "passed" or report["preflight_passed"] is not True
            or len(checks) != 14 or not all(v is True for v in checks.values())):
        raise ValueError("Guest isolation preflight failed")
    _emit("boot", {**_identity(), **environment, "isolation": report, "seccomp": _seccomp()})
    index = drill.run(root / "controls", root / "control-backup")
    _emit("controls", {"index_sha256": index, "files": _controls(root)})
    live = root / "live"

    def checkpoint(stage):
        files = evidence.snapshot(live, stage)
        _emit(stage, files)
        if evidence.snapshot(live, stage) != files:
            raise ValueError("Guest evidence changed during transfer")
        if stage == _FINAL:
            _interrupt(live, files)

    series.run(live, checkpoint)
    raise RuntimeError("Series returned without interruption")


def _inspect(root: Path) -> None:
    """Only read the cold boot's disk copy. Never remove the lock or replay a request."""
    live = reject_symlinks(root / "live")
    files = {name: archive._read(live / name, archive._MEMBER_LIMIT).decode("utf-8")
             for name in sorted(evidence._names(_FINAL))}
    evidence._inspect(files, _FINAL)
    _emit("inspected", {**_identity(), **_partial(live, files), "files": files, "control_files": _controls(root)})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "inspect"))
    args = parser.parse_args()
    environment = _environment(args.action)
    if args.action == "capture":
        _capture(_ROOT, environment)
    else:
        _inspect(_ROOT)


if __name__ == "__main__":
    main()
