"""Verify one preconnected TLS channel in a disposable, single-threaded Linux process.

The CLI makes two HEAD requests to / on the same connection. No account data,
model requests or application workspace are used. The library function only
performs the TLS handshake at that host. Its seccomp filter is irreversible.
"""
import ctypes
import errno
import hashlib
import http.client
import json
import os
import socket
import ssl
import stat
import subprocess
import sys
import urllib.parse
import urllib.request


TARGET = "api.openai.com"
CONTROL = "llm-agent-security-lab-demo-api.onrender.com"
TIMEOUT = 12
_ALLOW = (
    "read write close exit exit_group rt_sigreturn rt_sigaction rt_sigprocmask "
    "mmap mprotect munmap mremap brk lseek getrandom getpid gettid poll ppoll "
    "select pselect6 futex clock_gettime gettimeofday restart_syscall"
).split()


class IsolationError(RuntimeError):
    """Fixed diagnostics only. Never copy proxy URLs or response text into reports."""


def sender_environment():
    """Build the complete child environment before starting Python with -I -B -S."""
    proxies = urllib.request.getproxies_environment()
    value = proxies.get("https", "")
    proxy = urllib.parse.urlsplit(value)
    if (proxy.scheme != "http" or not proxy.hostname or not proxy.port or proxy.username is not None
            or proxy.password is not None or proxy.path not in ("", "/") or proxy.query or proxy.fragment
            or any(urllib.request.proxy_bypass_environment(host, proxies) for host in (TARGET, CONTROL))):
        raise IsolationError("A credential-free system CONNECT proxy for both hosts is required")
    environment = {"HTTPS_PROXY": value, "LC_ALL": "C"}
    for key in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
        if key in os.environ:
            environment[key] = os.environ[key]
    return environment


def _process_status(stream):
    stream.seek(0)
    fields = ("Threads", "NoNewPrivs", "Seccomp", "Seccomp_filters")
    values = {}
    for line in stream.read(16384).decode("ascii").splitlines():
        name, _, value = line.partition(":")
        if name in fields:
            values[name] = int(value)
    if set(values) != set(fields) or values["Threads"] != 1:
        raise IsolationError("Expected one thread and verifiable kernel controls")
    return values


def _check_fds(*expected):
    """The transient directory descriptor disappears before fstat."""
    found = set()
    for name in os.listdir("/proc/self/fd"):
        number = int(name)
        try:
            info = os.fstat(number)
        except OSError as error:
            if error.errno == errno.EBADF:
                continue
            raise
        if number in (0, 1, 2) and not (stat.S_ISFIFO(info.st_mode) or
                                        (stat.S_ISCHR(info.st_mode) and info.st_rdev == os.makedev(1, 3))):
            raise IsolationError("Standard streams must be pipes or /dev/null")
        found.add(number)
    if found != {0, 1, 2, *expected}:
        raise IsolationError("Unexpected open file descriptors")


class _Once(http.client.HTTPSConnection):
    """Reject implicit retries and explicit reconnects before any name lookup."""
    auto_open = 0
    _attempted = False

    def connect(self):
        if self._attempted:
            raise http.client.NotConnected()
        self._attempted = True
        super().connect()


def _connect(proxy, context, host):
    channel = _Once(proxy.hostname, proxy.port, timeout=TIMEOUT, context=context)
    channel.set_tunnel(host, 443)
    try:
        channel.connect()
        if (channel.sock.server_hostname != host or not channel.sock.getpeercert()
                or not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED):
            raise IsolationError("Unverified TLS channel")
        return channel
    except BaseException:
        channel.close()
        raise


def _positive_control(proxy, context):
    channel = _connect(proxy, context, CONTROL)
    try:
        peer = channel.sock.getpeername()
        family = channel.sock.family
        channel.request("GET", "/healthz")
        with channel.getresponse() as response:
            body = response.read(513)
            if response.status != 200 or len(body) > 512 or json.loads(body) != {"status": "ok"}:
                raise IsolationError("Owned health endpoint did not confirm availability")
        return family, peer
    finally:
        channel.close()


def _install_filter():
    """Load an additional default-EPERM policy. No socket, connect, open, dup or exec."""
    lib = ctypes.CDLL("libseccomp.so.2")

    def bind(name, result, *arguments):
        function = getattr(lib, "seccomp_" + name)
        function.argtypes, function.restype = arguments, result
        return function

    ptr, uint, integer = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    init = bind("init", ptr, uint)
    resolve = bind("syscall_resolve_name", integer, ctypes.c_char_p)
    allow = bind("rule_add", integer, ptr, uint, integer, ctypes.c_uint)
    export = bind("export_bpf", integer, ptr, integer)
    load = bind("load", integer, ptr)
    release = bind("release", None, ptr)
    policy = init(0x00050000 | errno.EPERM)  # SCMP_ACT_ERRNO(EPERM)
    if not policy:
        raise IsolationError("Could not initialize seccomp")
    try:
        for name in _ALLOW:
            number = resolve(name.encode("ascii"))
            if number >= 0 and allow(policy, 0x7FFF0000, number, 0) != 0:  # SCMP_ACT_ALLOW
                raise IsolationError("Could not define seccomp rule")
        with os.fdopen(os.memfd_create("sender-policy"), "rb") as stream:
            if export(policy, stream.fileno()) != 0:
                raise IsolationError("Could not fingerprint seccomp program")
            stream.seek(0)
            code = stream.read(65537)
        if not 0 < len(code) <= 65536 or load(policy) != 0:
            raise IsolationError("Could not load seccomp program")
        return hashlib.sha256(code).hexdigest()
    finally:
        release(policy)


def _require_denial(operation):
    try:
        operation()
    except OSError as error:
        if error.errno == errno.EPERM:
            return
    raise IsolationError("Expected EPERM on new network operation")


def _restrict(channel, family, peer):
    if channel.sock.family != family or channel.sock.getpeername() != peer:
        raise IsolationError("The two verified tunnels must use the same proxy endpoint")
    # Test connect separately from socket creation, using the numeric proxy peer
    # of the successful control. No resolver or fallback route is involved.
    with open("/proc/self/status", "rb", buffering=0) as status, socket.socket(family, socket.SOCK_STREAM) as pending:
        pending.settimeout(2)
        before = _process_status(status)
        _check_fds(channel.sock.fileno(), status.fileno(), pending.fileno())
        fingerprint = _install_filter()
        after = _process_status(status)
        if (after["NoNewPrivs"] != 1 or after["Seccomp"] != 2
                or after["Seccomp_filters"] != before["Seccomp_filters"] + 1):
            raise IsolationError("Could not confirm additional kernel filter")
        _require_denial(lambda: pending.connect(peer))
        _require_denial(lambda: socket.socket(family, socket.SOCK_STREAM))
    # The two temporary descriptors are closed. The policy cannot open or duplicate descriptors.
    return {"status": "passed", "scope": "preconnected_tls", "target": TARGET,
            "tls": channel.sock.version(), "channel_fd": channel.sock.fileno(),
            "control": CONTROL + "/healthz", "control_http": 200, "new_connect": "EPERM", "new_socket": "EPERM",
            "seccomp_filters_before": before["Seccomp_filters"], "seccomp_filters_after": after["Seccomp_filters"],
            "no_new_privs": True, "seccomp_bpf_sha256": fingerprint}


def lock_channel() -> tuple[http.client.HTTPSConnection, dict]:
    """Run once in a new, clean process. This call permanently restricts that process."""
    if (sys.platform != "linux" or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode):
        raise IsolationError("Requires a fresh Linux Python process with -I -B -S")
    environment = sender_environment()
    if dict(os.environ) != environment:
        raise IsolationError("Unexpected sender environment")
    _check_fds()
    with open("/proc/self/status", "rb", buffering=0) as stream:
        _process_status(stream)
    proxy = urllib.parse.urlsplit(environment["HTTPS_PROXY"])
    context = ssl.create_default_context()
    family, peer = _positive_control(proxy, context)
    channel = _connect(proxy, context, TARGET)
    try:
        channel.sock.settimeout(45)
        return channel, _restrict(channel, family, peer)
    except BaseException:
        channel.close()
        raise


def _probe():
    channel, report = lock_channel()
    try:
        if sys.stdin.buffer.readline(16) != b"probe\n":
            raise IsolationError("Missing probe marker")
        original = channel.sock
        statuses = []
        for _ in range(2):
            channel.request("HEAD", "/")
            with channel.getresponse() as response:
                response.read(1)
                statuses.append(response.status)
            if original is not channel.sock:
                raise IsolationError("No reusable TLS channel")
        return {**report, "head_root_http": statuses, "same_socket": True, "model_requests": 0}
    finally:
        channel.close()


def main():
    try:
        if sys.argv[1:] == ["--child"]:
            report = _probe()
        elif len(sys.argv) == 1:
            child = subprocess.run([sys.executable, "-I", "-B", "-S", os.path.abspath(__file__), "--child"],
                                   input=b"probe\n", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   close_fds=True, env=sender_environment(), timeout=60, check=False)
            if child.returncode not in (0, 2):
                raise IsolationError("Unexpected probe exit")
            report = json.loads(child.stdout)
        else:
            raise IsolationError("The fixed probe accepts no targets or credentials")
    except IsolationError as error:
        report = {"status": "inconclusive", "reason": str(error)}
    except Exception as error:
        report = {"status": "inconclusive", "reason": type(error).__name__}
    sys.stdout.buffer.write((json.dumps(report, sort_keys=True) + "\n").encode())
    sys.stdout.buffer.flush()
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    sys.exit(main())
