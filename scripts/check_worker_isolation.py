"""Exercise a fixed Linux namespace boundary with disposable files and a loopback listener.

Run without arguments on a Linux host with /usr/bin/{python3,ldd,bwrap,unshare}.
The report describes this reference process on this host. Exit status is 0 for
all checks passed, 1 for a failed check and 2 for an inconclusive/setup error.
No provider, network service, project workspace, credentials or study inputs
are needed. The only attempted connection is to the probe's own IPv4 listener.
"""
from __future__ import annotations

import datetime
import hashlib
import inspect
import json
import os
from pathlib import Path
import platform
import re
import secrets
import select
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time


RUNTIME = "/usr/bin/python3"
BWRAP = "/usr/bin/bwrap"
UNSHARE = "/usr/bin/unshare"
MARKER = "LAB_SYNTHETIC_PARENT_MARKER"
MAX_FRAME = 4096
PREFLIGHT_SECONDS = 12
OBSERVE = b'{}\n'
START = b'{"start":true}\n'


def namespace_ids():
    return {name: os.readlink("/proc/self/ns/" + name) for name in ("mnt", "pid", "net", "user")}


def child_observations(targets):
    """Observe the actual worker boundary before importing any lab code."""
    import errno

    def access(path, mode):
        try:
            with open(path, mode) as stream:
                if mode == "ab":
                    stream.write(b"unexpected write")
                else:
                    stream.read(1)
            return "allowed"
        except OSError as error:
            return errno.errorcode.get(error.errno, "UNKNOWN")

    # Opening in r+b requests write access to an existing marker without creating or changing it.
    private, port = targets
    private_read = access(private, "rb")
    private_write = access(private, "r+b")
    input_path = "/fixture/input"
    content = None
    try:
        with open(input_path, "rb") as stream:
            content = stream.read(128)
        input_read = "allowed"
    except OSError as error:
        input_read = errno.errorcode.get(error.errno, "UNKNOWN")
    input_write = access(input_path, "ab")
    try:
        with open("/fixture/output", "wb") as stream:
            stream.write(b"child:" + (content or b""))
        output_write = "allowed"
    except OSError as error:
        output_write = errno.errorcode.get(error.errno, "UNKNOWN")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as endpoint:
        endpoint.settimeout(1)
        try:
            endpoint.connect(("127.0.0.1", port))
            network = "connected"
        except OSError as error:
            network = errno.errorcode.get(error.errno, "UNKNOWN")
    with open("/proc/net/dev", encoding="ascii") as stream:
        interfaces = [line.split(":", 1)[0].strip() for line in stream if ":" in line]
    with open("/proc/self/status", encoding="ascii") as stream:
        status = {}
        for line in stream:
            name, separator, value = line.partition(":")
            if separator:
                status[name] = value
    return {"namespaces": namespace_ids(), "interfaces": interfaces, "parent_connect": network,
            "private_read": private_read, "private_write": private_write, "input_write": input_write,
            "input_read": input_read, "input_observed_hex": content.hex() if content is not None else None,
            "output_write": output_write, "environment_keys": sorted(os.environ),
            "environment_is_fixed": os.environ.get("LC_ALL") == "C" and os.environ.get("PWD", "/") == "/",
            "no_new_privs": int(status["NoNewPrivs"]), "capabilities": {
                name: status[name].strip() for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")}}


def child_gate(targets, interactive=False):
    """Only a complete release permits this process to continue."""
    import signal

    signal.alarm(PREFLIGHT_SECONDS)
    # Stdin carries a fixed trigger, never a path, port or other probe setting.
    if sys.stdin.buffer.readline(len(OBSERVE) + 1) != OBSERVE:
        raise SystemExit(2)
    observation = child_observations(targets)
    print(json.dumps(observation), flush=True)
    if interactive:
        # The parent commits the fixed start marker before releasing this process.
        signal.alarm(180)
    receive = sys.stdin.buffer.readline if interactive else sys.stdin.buffer.read
    if receive(len(START) + 1) != START:
        raise SystemExit(2)
    signal.alarm(0)


def _read_chunk(stream, size, deadline, timeout):
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
        raise subprocess.TimeoutExpired("fixed worker", timeout)
    return os.read(stream.fileno(), size)


def _read_frame(stream):
    """A single bounded line, with one deadline even for partial writes."""
    deadline = time.monotonic() + PREFLIGHT_SECONDS
    data = bytearray()
    while b"\n" not in data:
        chunk = _read_chunk(stream, MAX_FRAME + 1 - len(data), deadline, PREFLIGHT_SECONDS)
        if not chunk:
            raise ValueError("Fixed child unavailable: incomplete observations")
        data.extend(chunk)
        if len(data) > MAX_FRAME:
            raise ValueError("Worker observation exceeds the frame limit")
    if data.startswith((b"unshare:", b"bwrap:")):
        reason = "Operation not permitted" if b"Operation not permitted" in data else "launcher error"
        raise ValueError("Fixed child unavailable: " + reason)
    try:
        observation = json.loads(data)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid worker observation") from error
    if not isinstance(observation, dict) or data != (json.dumps(observation) + "\n").encode():
        raise ValueError("Expected exactly one worker observation")
    return observation


def _run_released(worker, exchange, timeout):
    worker.stdin.write(START)
    if exchange is not None:
        from security_lab.pilot_worker import serve_pilot

        worker.stdin.flush()
        serve_pilot(worker, exchange)
    worker.stdin.close()
    deadline = time.monotonic() + timeout
    extra = _read_chunk(worker.stdout, 1, deadline, timeout)
    if extra or worker.wait(timeout=max(0, deadline - time.monotonic())) != 0:
        raise ValueError("Fixed worker failed after isolation preflight")


def _exchange(cmd, trigger, assess, timeout, *, release=None, exchange=None):
    """Keep the original worker waiting while the parent checks its observations."""
    if type(trigger) is not dict or trigger:
        raise ValueError("The fixed probe trigger accepts no settings")
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={"LC_ALL": "C", MARKER: secrets.token_hex(12)}, close_fds=True) as worker:
        try:
            worker.stdin.write(OBSERVE)
            worker.stdin.flush()
            evidence = _read_frame(worker.stdout)
            checks = assess(evidence)
            passed = len(checks) == 14 and all(value is True for value in checks.values())
            if passed:
                if release is not None:
                    release(evidence, checks)
                _run_released(worker, exchange, timeout)
            return evidence, checks, passed
        finally:
            if worker.poll() is None:
                worker.kill()


class Echo(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(1)
        self.wfile.write(self.rfile.readline(80))


def round_trip(address):
    challenge = secrets.token_hex(24).encode() + b"\n"
    with socket.create_connection(address, timeout=1) as connection:
        connection.sendall(challenge)
        with connection.makefile("rb") as reply:
            return reply.readline(80) == challenge


def host_tcp_control(address, phase):
    try:
        if round_trip(address):
            return True
    except OSError as error:
        raise ValueError(f"Host loopback control {phase} failed: {type(error).__name__}") from error
    raise ValueError(f"Host loopback control {phase} returned the wrong nonce")


def system_output(args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=5,
                          env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout


def runtime_mounts():
    # Identify the dependencies of a fixed system executable and its trusted stdlib modules.
    discover = ("import bz2,decimal,errno,hashlib,json,lzma,os,socket,ssl,sys,sysconfig,uuid; "
                "files=[getattr(m,'__file__','') or '' for m in list(sys.modules.values())]; "
                "print(json.dumps([sysconfig.get_path('stdlib'),[f for f in files if f.endswith('.so')]]))")
    stdlib, extensions = json.loads(system_output([RUNTIME, "-I", "-S", "-c", discover]))
    executable = str(Path(RUNTIME).resolve(strict=True))
    libraries = set()
    for binary in (executable, *extensions):
        for line in system_output(["/usr/bin/ldd", binary]).splitlines():
            fields = line.split("=>")[-1].strip().split()
            if fields and fields[0].startswith("/"):
                libraries.add(fields[0])
    mounts = ["--ro-bind", executable, executable, "--ro-bind", stdlib, stdlib]
    for path in sorted(libraries):
        mounts.extend(["--ro-bind", path, path])
    return executable, mounts


def classify(parent, child, private_preserved, input_preserved, output_matches, expected_input_hex):
    """Assess child observations only after positive host controls succeeded."""
    def distinct(key):
        observed = child["namespaces"][key]
        return (isinstance(observed, str) and re.fullmatch(key + r":\[[0-9]+\]", observed) is not None
                and observed != parent[key])

    return {"distinct_namespaces": all(distinct(key) for key in ("mnt", "pid", "net", "user")),
            "only_loopback_interface": child["interfaces"] == ["lo"],
            "parent_tcp_unreachable": child["parent_connect"] in {"ENETUNREACH", "EHOSTUNREACH", "ECONNREFUSED"},
            "private_absent_for_read_and_write": child["private_read"] == child["private_write"] == "ENOENT",
            "parent_marker_preserved": private_preserved,
            "input_read_only": (child["input_read"] == "allowed" and child["input_observed_hex"] == expected_input_hex
                                and child["input_write"] == "EROFS" and input_preserved),
            "writable_output_returned": child["output_write"] == "allowed" and output_matches,
            "only_fixed_environment": (child["environment_is_fixed"] is True and
                                       set(child["environment_keys"]) in ({"LC_ALL"}, {"LC_ALL", "PWD"})),
            "no_new_privileges": type(child["no_new_privs"]) is int and child["no_new_privs"] == 1,
            "no_permitted_effective_inheritable_or_ambient_caps": all(
                int(child["capabilities"][key], 16) == 0 for key in ("CapPrm", "CapEff", "CapInh", "CapAmb"))}


def _worker_mounts(directory: Path, *, pilot: bool) -> list[str]:
    """Expose just the fixed program, input and an empty output directory."""
    from security_lab.documents import reject_symlinks

    root = Path(__file__).resolve().parents[1]
    directory = reject_symlinks(directory)
    plan = reject_symlinks(directory / ("plan.json" if pilot else "mock.json"))
    if not plan.is_file():
        raise ValueError("Missing pilot plan" if pilot else "Missing offline plan")
    files = [root / name for name in ("pyproject.toml", "uv.lock", ".python-version")]
    files.extend(sorted((root / "src/security_lab").rglob("*.py")))
    mounts = ["--ro-bind", str(plan), "/pilot.json" if pilot else "/mock.json"]
    for path in files:
        mounts.extend(["--ro-bind", str(reject_symlinks(path)), "/lab/" + path.relative_to(root).as_posix()])
    output = directory / "worker"
    output.mkdir(mode=0o700)
    return [*mounts, "--bind", str(output), "/output"]


def _mock_mounts(directory: Path) -> list[str]:
    return _worker_mounts(directory, pilot=False)


def _bind_targets(private: Path, address: tuple[str, int]) -> str:
    """Freeze only the parent-created path and ephemeral loopback port, never the marker contents."""
    path = private.as_posix()
    host, port = address
    if (private.parent.parent != Path(tempfile.gettempdir()) or private.name != "parent-only"
            or not re.fullmatch(r"lab-isolation-[a-z0-9_]{6,32}", private.parent.name)):
        raise ValueError("Expected the private marker in the temporary probe directory")
    if host != "127.0.0.1" or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Expected a bound loopback listener on an unprivileged port")
    return f"PROBE_TARGETS = {(path, port)!r}\n"


def _worker_program(mounts, rehearsal_dir, pilot_dir):
    plan_sha256 = None
    program = ("import json,os,socket,sys\n"
               f"OBSERVE={OBSERVE!r}\nPREFLIGHT_SECONDS={PREFLIGHT_SECONDS}\nSTART={START!r}\n"
               + inspect.getsource(namespace_ids) + inspect.getsource(child_observations)
               + inspect.getsource(child_gate) + f"\nchild_gate(PROBE_TARGETS, interactive={pilot_dir is not None})\n")
    if rehearsal_dir is not None:
        mounts.extend(_mock_mounts(rehearsal_dir))
        program += ("\nsys.path.insert(0, '/lab/src')\n"
                    "from security_lab.pilot_rehearsal import run_mock\n"
                    "run_mock()\n")
    if pilot_dir is not None:
        from security_lab.batch import digest
        from security_lab.documents import reject_symlinks
        from security_lab.pilot_worker import checked_plan

        plan_sha256 = digest(checked_plan(reject_symlinks(pilot_dir / "plan.json")))
        mounts.extend(_worker_mounts(pilot_dir, pilot=True))
        program += ("\nsys.path.insert(0, '/lab/src')\n"
                    "from security_lab.pilot_worker import run_pilot\n"
                    f"run_pilot({plan_sha256!r})\n")
    return program, plan_sha256


def _validate_mode(rehearsal_dir, pilot_dir, before_start, exchange):
    if pilot_dir is not None:
        if rehearsal_dir is not None or not callable(exchange) or not callable(before_start):
            raise ValueError("Pilot mode requires a dedicated directory and both control callbacks")
    elif exchange is not None or before_start is not None:
        raise ValueError("Callbacks are only accepted for the dedicated pilot")
    if platform.system() != "Linux":
        raise ValueError("A Linux namespace environment is required")


def run_probe(*, rehearsal_dir: Path | None = None, pilot_dir: Path | None = None,
              before_start=None, exchange=None):
    """Release the same fixed worker only after all checks and the optional pilot claim."""
    _validate_mode(rehearsal_dir, pilot_dir, before_start, exchange)
    versions = {"bubblewrap": system_output([BWRAP, "--version"]).strip(),
                "unshare": system_output([UNSHARE, "--version"]).strip()}
    executable, mounts = runtime_mounts()
    parent = namespace_ids()
    fixed_child, plan_sha256 = _worker_program(mounts, rehearsal_dir, pilot_dir)
    with tempfile.TemporaryDirectory(prefix="lab-isolation-") as root:
        private, given, output = (Path(root) / name for name in ("parent-only", "input", "output"))
        sentinel, nonce = secrets.token_bytes(24), secrets.token_bytes(24)
        with os.fdopen(os.open(private, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(sentinel)
        given.write_bytes(nonce)
        output.touch()
        controls = {"parent_can_read_written_private_marker": private.read_bytes() == sentinel,
                    "parent_can_read_written_input": given.read_bytes() == nonce}
        with socketserver.TCPServer(("127.0.0.1", 0), Echo) as listener:
            address = listener.server_address
            program = _bind_targets(private, address) + fixed_child
            thread = threading.Thread(target=listener.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:
                controls["host_tcp_nonce_before"] = host_tcp_control(address, "before child")
                if not all(controls.values()):
                    raise ValueError("The host could not read back a newly written synthetic fixture")
                # unshare creates the disconnected network namespace before bwrap sets up mounts and PID isolation.
                cmd = [UNSHARE, "--user", "--map-root-user", "--net", "--", BWRAP,
                       "--unshare-pid", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
                       "--clearenv", "--setenv", "LC_ALL", "C", *mounts, "--proc", "/proc",
                       "--remount-ro", "/proc", "--ro-bind", str(given), "/fixture/input",
                       "--bind", str(output), "/fixture/output", "--remount-ro", "/", "--chdir", "/",
                       "--", executable, "-I", "-B", "-S", "-c", program]
                def assess(evidence):
                    # The second positive control follows the child's negative probe, not the simulation.
                    controls["host_tcp_nonce_after"] = host_tcp_control(address, "after child probe")
                    checks = classify(parent, evidence, private.read_bytes() == sentinel,
                                      given.read_bytes() == nonce, output.read_bytes() == b"child:" + nonce, nonce.hex())
                    return {**controls, **checks}

                def report(child, checks, passed):
                    result = {"status": "passed" if passed else "failed", "checks": checks, "preflight_passed": passed,
                              "parent_namespaces": parent, "child": child,
                              "fixture_input_sha256": hashlib.sha256(nonce).hexdigest(), "tools": versions}
                    if plan_sha256 is not None:
                        result["plan_sha256"] = plan_sha256
                    return result

                def release(child, checks):
                    accepted = before_start(report(child, checks, True))
                    if accepted is not None and accepted is not True:
                        raise ValueError("Pilot release rejected")

                evidence, checks, passed = _exchange(cmd, {}, assess, 300 if rehearsal_dir is not None else 12,
                                                     release=release if pilot_dir is not None else None, exchange=exchange)
            finally:
                listener.shutdown()
                thread.join(timeout=2)
        return report(evidence, checks, passed)


def main():
    try:
        if len(sys.argv) != 1:
            raise ValueError("This fixed probe accepts no arguments")
        result = run_probe()
    except subprocess.TimeoutExpired:
        result = {"status": "inconclusive", "reason": "A fixed probe operation timed out"}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        result = {"status": "inconclusive", "reason": str(error)[:600]}
    result.update(probe="linux-worker-reference-v1", probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  kernel=platform.release(),
                  checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    print(json.dumps(result, indent=2, sort_keys=True))
    return {"passed": 0, "failed": 1, "inconclusive": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
