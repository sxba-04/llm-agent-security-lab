"""Offline tests. Only the disposable Linux child loads an actual seccomp policy."""
import ctypes.util
import errno
import http.client
import io
import json
import os
from pathlib import Path
import socket
import ssl
import stat
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from scripts import check_sender_isolation as sender


ENV = {"LC_ALL": "C", "HTTPS_PROXY": "http://proxy.invalid:8080"}
FLAGS = SimpleNamespace(isolated=1, no_site=1, dont_write_bytecode=1)
STATUS = b"Threads:\t1\nNoNewPrivs:\t1\nSeccomp:\t2\nSeccomp_filters:\t1\n"
PEER = ("127.0.0.1", 8080)


class SenderTests(unittest.TestCase):
    def test_environment_is_minimal_and_never_uses_direct_fallback(self):
        with patch.dict(os.environ, {**ENV, "UNRELATED": "synthetic", "SSL_CERT_FILE": "/fixture"}, clear=True):
            self.assertEqual(sender.sender_environment(), {**ENV, "SSL_CERT_FILE": "/fixture"})
        for scenario in ({}, {"HTTPS_PROXY": "http://user@proxy.invalid:8080"},
                         {"HTTPS_PROXY": "http://proxy.invalid:8080/path"},
                         {**ENV, "NO_PROXY": sender.TARGET}, {**ENV, "NO_PROXY": sender.CONTROL}):
            with (self.subTest(scenario=scenario), patch.dict(os.environ, scenario, clear=True),
                  self.assertRaises(sender.IsolationError)):
                sender.sender_environment()

    def test_wrong_process_and_extra_descriptors_fail_before_network_access(self):
        with (patch.object(sender.sys, "platform", "linux"), patch.object(sender.sys, "flags", FLAGS),
              patch.dict(os.environ, {**ENV, "UNEXPECTED": "synthetic"}, clear=True),
              patch.object(sender, "_connect") as connect, self.assertRaises(sender.IsolationError)):
            sender.lock_channel()
        connect.assert_not_called()
        for fds, mode in ((["0", "1", "2", "4"], stat.S_IFIFO), (["0", "1", "2"], stat.S_IFSOCK)):
            with (self.subTest(fds=fds), patch.object(sender.os, "listdir", return_value=fds),
                  patch.object(sender.os, "fstat", return_value=SimpleNamespace(st_mode=mode)),
                  self.assertRaises(sender.IsolationError)):
                sender._check_fds()
        for status in (STATUS.replace(b"Threads:\t1", b"Threads:\t2"), b""):
            with self.assertRaises(sender.IsolationError):
                sender._process_status(io.BytesIO(status))

    def test_implicit_and_explicit_reconnect_cannot_trigger_dns(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client = sender._Once("proxy.invalid", 8080, context=context)
        with (patch.object(http.client.HTTPSConnection, "connect") as establish,
              patch.object(socket, "getaddrinfo", side_effect=AssertionError("unexpected DNS"))):
            client.connect()
            client.close()
            with self.assertRaises(http.client.NotConnected):
                client.request("HEAD", "/")
            with self.assertRaises(http.client.NotConnected):
                client.connect()
            establish.assert_called_once()

    def test_control_requires_positive_bounded_response_and_verified_tunnel(self):
        proxy = SimpleNamespace(hostname="proxy.invalid", port=8080)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        for code, body, valid in ((200, b'{"status":"ok"}', True), (200, b'{"status":"ok"}' + b" " * 512, False),
                                  (200, b'{"status":"other"}', False), (302, b"", False)):
            with self.subTest(code=code, valid=valid), patch.object(sender, "_Once") as factory:
                channel = factory.return_value
                channel.sock.server_hostname = sender.CONTROL
                channel.sock.getpeername.return_value = PEER
                channel.sock.family = socket.AF_INET
                response = channel.getresponse.return_value.__enter__.return_value
                response.read.return_value = body
                response.status = code
                if valid:
                    self.assertEqual(sender._positive_control(proxy, context), (socket.AF_INET, PEER))
                else:
                    with self.assertRaises(sender.IsolationError):
                        sender._positive_control(proxy, context)
                channel.set_tunnel.assert_called_once_with(sender.CONTROL, 443)
                channel.request.assert_called_once_with("GET", "/healthz")
                response.read.assert_called_once_with(513)
                channel.close.assert_called_once()
        with patch.object(sender, "_Once") as factory, self.assertRaises(sender.IsolationError):
            factory.return_value.sock.server_hostname = "wrong.invalid"
            sender._connect(proxy, context, sender.TARGET)
        factory.return_value.close.assert_called_once()

    def test_failed_kernel_checks_close_the_channel_without_http(self):
        with (patch.object(sender.sys, "platform", "linux"), patch.object(sender.sys, "flags", FLAGS),
              patch.dict(os.environ, ENV, clear=True), patch.object(sender, "_check_fds"),
              patch("builtins.open", return_value=io.BytesIO(STATUS)), patch.object(sender.ssl, "create_default_context"),
              patch.object(sender, "_positive_control", return_value=(socket.AF_INET, PEER)),
              patch.object(sender, "_connect") as connect,
              patch.object(sender, "_restrict", side_effect=sender.IsolationError("unconfirmed")),
              self.assertRaises(sender.IsolationError)):
            sender.lock_channel()
        self.assertEqual(connect.call_args.args[-1], sender.TARGET)
        connect.return_value.sock.settimeout.assert_called_once_with(45)
        connect.return_value.request.assert_not_called()
        connect.return_value.close.assert_called_once()

    def test_denial_requires_eperm_and_excludes_other_network_failures(self):
        sender._require_denial(MagicMock(side_effect=PermissionError(errno.EPERM, "denied")))
        for failure in (None, OSError(errno.ENETUNREACH, "no route"), TimeoutError()):
            with self.subTest(failure=failure), self.assertRaises(sender.IsolationError):
                sender._require_denial(MagicMock(side_effect=failure))

    def test_probe_reports_http_status_separately_and_rejects_replaced_channel(self):
        for replaced in (False, True):
            channel = MagicMock()
            response = channel.getresponse.return_value.__enter__.return_value
            response.status = 421
            if replaced:
                response.read.side_effect = lambda _: setattr(channel, "sock", MagicMock())
            with (patch.object(sender, "lock_channel", return_value=(channel, {"status": "passed"})),
                  patch.object(sender.sys, "stdin") as stdin):
                stdin.buffer = io.BytesIO(b"probe\n")
                if replaced:
                    with self.assertRaises(sender.IsolationError):
                        sender._probe()
                else:
                    report = sender._probe()
                    self.assertEqual(report["head_root_http"], [421, 421])
                    self.assertEqual(report["model_requests"], 0)
                    self.assertTrue(report["same_socket"])
                    self.assertEqual([entry.args for entry in channel.request.call_args_list], [("HEAD", "/")] * 2)
            channel.close.assert_called_once()

    @unittest.skipUnless(sys.platform == "linux", "The actual sender filter requires Linux")
    def test_linux_seccomp_on_disposable_local_socket_without_external_requests(self):
        if not ctypes.util.find_library("seccomp"):
            self.skipTest("libseccomp unavailable")
        # No proxy, DNS, HTTP or TLS here. A local socket stands in for the existing channel.
        code = """
import json, os, socket, sys, time
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
from scripts import check_sender_isolation as sender
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)
    sock = socket.create_connection(listener.getsockname(), timeout=1)
    other, _ = listener.accept()
    other.close()
channel = SimpleNamespace(sock=SimpleNamespace(family=sock.family, getpeername=sock.getpeername,
                                              fileno=sock.fileno, version=lambda: 'synthetic'))
result = sender._restrict(channel, sock.family, sock.getpeername())
assert time.monotonic() > 0 and sys.stdin.buffer.readline(16) == b'fixture\\n'
for operation in (lambda: os.open('/dev/null', os.O_RDONLY), lambda: os.dup(0),
                  lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM)):
    sender._require_denial(operation)
sys.stdout.buffer.write(json.dumps(result).encode())
sys.stdout.buffer.flush()
sock.close()
"""
        child = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", code, str(Path(__file__).resolve().parents[1])],
                               input=b"fixture\n", capture_output=True, env={"LC_ALL": "C"}, timeout=10)
        self.assertEqual(child.returncode, 0, child.stderr)
        report = json.loads(child.stdout)
        self.assertEqual(report["seccomp_filters_before"] + 1, report["seccomp_filters_after"])
        self.assertRegex(report["seccomp_bpf_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual((report["new_connect"], report["new_socket"]), ("EPERM", "EPERM"))
