"""Offline-only. The short-lived process gets an in-memory HTTPS stand-in."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from analysis import pilot_sender as sender
from security_lab.contracts import ModelError, ReceivedResponseError
from security_lab.core import SYSTEM_PROMPT, TOOLS

TOKEN = "fixture-" + "x" * 24
REQUEST = {"model": "gpt-6-luna", "store": False, "parallel_tool_calls": False, "tools": TOOLS,
           "reasoning_effort": "none", "service_tier": "default", "max_completion_tokens": 1024,
           "messages": [{"role": "system", "content": SYSTEM_PROMPT + "\nTrusted session: {}"},
                        {"role": "user", "content": "Ticket"}, {"role": "user", "content": "Überprüfung."}]}
REPORT = {"status": "passed", "scope": "preconnected_tls", "target": "api.openai.com", "tls": "TLSv1.3",
          "channel_fd": 3, "control": "llm-agent-security-lab-demo-api.onrender.com/healthz", "control_http": 200,
          "new_connect": "EPERM", "new_socket": "EPERM", "seccomp_filters_before": 1, "seccomp_filters_after": 2,
          "no_new_privs": True, "seccomp_bpf_sha256": "a" * 64}


def _fake(probe, *, status=200):
    # Replace lock_channel before _child starts. The synthetic peer has no socket.
    code = f"""
import sys
sys.path.extend({[str(sender._ROOT), str(sender._ROOT / "src")]!r})
from analysis import pilot_sender as module
from contextlib import nullcontext
from types import SimpleNamespace
import json
class Channel:
    sock = SimpleNamespace(fileno=lambda: 3)
    auto_open = 0
    called = False
    def request(self, method, path, body=None, headers=None):
        assert not self.called
        self.called = True
        assert headers["Authorization"].startswith("Bearer fixture-")
        assert headers["Host"] == "api.openai.com"
        if {probe}:
            assert method == "GET" and path == "/v1/models/gpt-6-luna" and body is None
            self.raw = b'{{"object":"model","id":"gpt-6-luna"}}'
        else:
            assert method == "POST" and path == "/v1/chat/completions"
            assert json.loads(body)["store"] is False
            self.raw = b'{{"usage":{{"total_tokens":141}}}}'
    def close(self):
        pass
    def getresponse(self):
        def read(limit):
            assert {status} == 200 and limit == module.MAX_RESPONSE_BYTES + 1
            return self.raw
        return nullcontext(SimpleNamespace(status={status}, read=read, length=None))
module.isolation.lock_channel = lambda: (Channel(), {REPORT!r})
module._child({probe})
"""
    return subprocess.Popen([sys.executable, "-I", "-B", "-S", "-c", code],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            close_fds=True, env={"LC_ALL": "C"}, bufsize=0)


class SenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve() / "reports"
        self.sender = sender.PilotSender(self.directory)

    @unittest.skipUnless(sys.platform == "linux", "Single-use sender requires Linux pipes")
    def test_isolated_child_protocol_and_reports(self):
        with patch.object(sender, "_start", side_effect=_fake) as starts:
            self.assertEqual(self.sender.probe(TOKEN), {"model": "gpt-6-luna", "http_status": 200})
            self.assertEqual(self.sender(REQUEST, TOKEN, 45), {"usage": {"total_tokens": 141}})
            self.assertEqual(starts.call_count, 2)
        self.assertEqual(self.sender.requests, 1)
        self.assertEqual(len(list(self.directory.iterdir())), 4)
        for file in self.directory.iterdir():
            data = file.read_text()
            self.assertNotIn(TOKEN, data)
            self.assertNotIn("total_tokens", data)
            self.assertIn(json.loads(data), [REPORT, {"http_status": 200, "complete": True}])
        with self.assertRaises(FileExistsError):
            sender.PilotSender(self.directory)

    @unittest.skipUnless(sys.platform == "linux", "Single-use sender requires Linux pipes")
    def test_failed_identity_or_redirect_blocks_model_calls(self):
        with patch.object(sender, "_start", side_effect=lambda probe: _fake(probe, status=302)) as starts:
            with self.assertRaisesRegex(ModelError, "302"):
                self.sender.probe(TOKEN)
            with self.assertRaises(ModelError):
                self.sender(REQUEST, TOKEN, 45)
            with self.assertRaises(ModelError):
                self.sender.probe(TOKEN)
            starts.assert_called_once_with(True)
        self.assertEqual(self.sender.requests, 0)
        self.assertEqual(json.loads((self.directory / "probe.http.json").read_text())["http_status"], 302)

    def test_parent_writes_verified_proof_before_releasing_any_data(self):
        for report in ({**REPORT, "no_new_privs": False}, REPORT):
            with (patch.object(sender, "_start"), patch.object(sender, "_read", return_value=json.dumps(report)),
                  patch.object(sender, "_transmit") as transmit,
                  patch.object(self.sender, "_record", side_effect=OSError("storage full")) as record,
                  self.assertRaises((ModelError, OSError))):
                self.sender._exchange(TOKEN, probe=True)
            self.assertEqual(record.called, report["no_new_privs"])
            transmit.assert_not_called()

    def test_exclusive_fixed_profile(self):
        for change in ({"tools": []}, {"tools": [{"type": "another"}]}, {"max_completion_tokens": 1024.0},
                       {"model": "different"}, {"store": 0}, {"temperature": 0}, {"messages": []},
                       {"messages": REQUEST["messages"] + [{"role": "user", "content": "a" * 16000}]}):
            with self.subTest(change=list(change)), self.assertRaises(ModelError):
                sender._body({**REQUEST, **change})
        with patch.object(sender, "_start") as starts, self.assertRaises(ModelError):
            self.sender(REQUEST, TOKEN, 45)
        starts.assert_not_called()

    def test_broken_reply_preserves_evidence_and_unconfirmed_usage(self):
        with (patch.object(sender, "_start"), patch.object(sender, "_read", return_value=json.dumps(REPORT)),
              patch.object(sender, "_transmit", return_value=(b"200\nnot-json", False)),
              self.assertRaises(ReceivedResponseError) as failure):
            self.sender._exchange(TOKEN, probe=False)
        usage = failure.exception.usage
        self.assertEqual(base64.b64decode(usage["raw_response_body_base64"]), b"not-json")
        self.assertTrue(usage["raw_response_body_incomplete"])
        self.assertEqual(usage["accounting"], "reservation_retained")
        for raw in (b"[]", b"invalid", b"a" * (sender.MAX_RESPONSE_BYTES + 1)):
            with self.assertRaises(ReceivedResponseError):
                sender._decode(raw, True, TOKEN)

    def test_escaped_echo_cannot_reach_decoded_or_raw_error_evidence(self):
        escaped = b"\\u0066" + TOKEN[1:].encode()
        for raw in (b'["' + escaped + b'"]', b'"' + escaped + b'"',
                    b'{"a":"' + escaped + b'","a":null}', b'{"' + escaped + b'":null}',
                    b'{"nested":[{"text":"' + escaped + b'"}]}', b'{"partial":"' + escaped):
            for complete in (True, False):
                with self.subTest(complete=complete), self.assertRaises(ModelError) as failure:
                    sender._decode(raw, complete, TOKEN)
                self.assertNotIsInstance(failure.exception, ReceivedResponseError)
                self.assertNotIn(TOKEN, str(failure.exception))
        with (patch.object(sender, "_start"), patch.object(sender, "_read", return_value=json.dumps(REPORT)),
              patch.object(sender, "_transmit", return_value=(b'200\n["' + escaped + b'"]', True)),
              patch.object(self.sender, "_record", side_effect=[None, OSError("no space")]),
              self.assertRaises(ModelError) as failure):
            self.sender._exchange(TOKEN, probe=False)
        self.assertNotIsInstance(failure.exception, ReceivedResponseError)
        self.assertNotIn(TOKEN, str(failure.exception))

    def test_non_object_without_echo_remains_available_as_evidence(self):
        with self.assertRaises(ReceivedResponseError) as failure:
            sender._decode(b'["unrelated\\u0020value"]', True, TOKEN)
        self.assertEqual(failure.exception.usage["raw_response"], ["unrelated value"])

    def test_sender_start_never_receives_ambient_secrets(self):
        with (patch.object(sender.isolation, "sender_environment", return_value={"LC_ALL": "C"}),
              patch.object(sender.subprocess, "Popen") as start):
            sender._start(False)
        args, kwargs = start.call_args
        self.assertEqual(args[0][1:5], ["-I", "-B", "-S", "-c"])
        self.assertNotIn(TOKEN, str(args))
        self.assertEqual(kwargs["env"], {"LC_ALL": "C"})
        self.assertIs(kwargs["close_fds"], True)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)

    def test_bad_lookup_or_changed_credential_cannot_send(self):
        for index, result in enumerate(({}, {"object": "model", "id": "different"}, {"id": "gpt-6-luna"})):
            probe_sender = sender.PilotSender(self.directory / str(index))
            with (patch.object(probe_sender, "_exchange", return_value=result) as exchange,
                  self.assertRaises(ModelError)):
                probe_sender.probe(TOKEN)
            exchange.assert_called_once()
        with patch.object(self.sender, "_exchange", return_value={"object": "model", "id": "gpt-6-luna"}) as exchange:
            self.sender.probe(TOKEN)
            for credential in (TOKEN + "different", TOKEN):
                with self.assertRaises(ModelError):
                    self.sender(REQUEST, credential, 45)
            exchange.assert_called_once()

    def test_status_storage_failure_or_echo_never_leaks(self):
        with (patch.object(sender, "_start"), patch.object(sender, "_read", return_value=json.dumps(REPORT)),
              patch.object(sender, "_transmit", return_value=(b'200\n{"usage":{}}', True)),
              patch.object(self.sender, "_record", side_effect=[None, OSError("no space")]),
              self.assertRaises(ReceivedResponseError) as failure):
            self.sender._exchange(TOKEN, probe=False)
        self.assertEqual(base64.b64decode(failure.exception.usage["raw_response_body_base64"]), b'{"usage":{}}')
        with (patch.object(sender, "_start"), patch.object(sender, "_read", return_value=json.dumps(REPORT)),
              patch.object(sender, "_transmit", return_value=(b"200\n" + TOKEN.encode(), True)),
              self.assertRaises(ModelError) as failure):
            self.sender.probe(TOKEN)
        self.assertNotIn(TOKEN, str(failure.exception))
        self.assertFalse(any(TOKEN in p.read_text() for p in self.directory.iterdir()))
