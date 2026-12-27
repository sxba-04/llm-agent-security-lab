"""One fixed HTTPS request per single-use sandbox. No credentials in argv, env or reports."""
import http.client
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

from scripts import check_sender_isolation as isolation
from security_lab.batch import write_json_new
from security_lab.contracts import ModelError, ReceivedResponseError
from security_lab.core import SYSTEM_PROMPT, TOOLS
from security_lab.documents import reject_symlinks
from security_lab.pilot_guard import PILOT_CONFIG, _sync_directory
from security_lab.providers import MAX_RESPONSE_BYTES, _received_body_error, _response_evidence, _strict_json


_ROOT = Path(__file__).resolve().parents[1]
_MODEL = PILOT_CONFIG["model"]
_MAX_BODY = (PILOT_CONFIG["max_input_tokens"] - 4096) // 2
_MAX_KEY = 1024
_FIXED = {"model": _MODEL, "store": False, "parallel_tool_calls": False, "tools": TOOLS,
          "reasoning_effort": "none", "service_tier": "default", "max_completion_tokens": 1024}


def _body(payload):
    messages = payload.get("messages") if isinstance(payload, dict) else None
    if (not isinstance(messages, list) or len(messages) < 3
            or any(not isinstance(m, dict) or m.get("role") not in {"system", "user", "assistant", "tool"}
                   or (m.get("content") is not None and not isinstance(m["content"], str)) for m in messages)
            or messages[0]["role"] != "system"
            or not (messages[0]["content"] or "").startswith(SYSTEM_PROMPT + "\nTrusted session: ")
            or [m["role"] for m in messages[1:3]] != ["user", "user"]
            or any(m["role"] == "system" for m in messages[1:])):
        raise ModelError("Expected the text-only ticket protocol")
    fixed = {k: v for k, v in payload.items() if k != "messages"}
    if json.dumps(fixed, sort_keys=True) != json.dumps(_FIXED, sort_keys=True):
        raise ModelError("Unexpected pilot request settings or tools")
    data = _strict_json(payload)
    if len(data) > _MAX_BODY:
        raise ModelError("Unbounded pilot request")
    return data


def _validate(report):
    expected = {"status": "passed", "scope": "preconnected_tls", "target": "api.openai.com",
                "control": isolation.CONTROL + "/healthz", "control_http": 200,
                "new_socket": "EPERM", "new_connect": "EPERM"}
    fields = {"no_new_privs", "tls", "channel_fd", "seccomp_filters_before", "seccomp_filters_after", "seccomp_bpf_sha256"}
    if not isinstance(report, dict) or set(report) != fields.union(expected):
        raise ModelError("Unexpected sender isolation report")
    before = report.get("seccomp_filters_before")
    if (any(report.get(k) != v for k, v in expected.items()) or report.get("no_new_privs") is not True
            or report.get("tls") not in {"TLSv1.2", "TLSv1.3"}
            or type(report.get("channel_fd")) is not int or report["channel_fd"] < 3
            or type(before) is not int or before < 0 or type(report["seccomp_filters_after"]) is not int
            or report["seccomp_filters_after"] != before + 1
            or not re.fullmatch("[0-9a-f]{64}", report.get("seccomp_bpf_sha256", ""))):
        raise ModelError("Sender isolation was not confirmed")


def _child(probe):
    """The first information sent by the parent is released only after the handshake."""
    channel, report = isolation.lock_channel()
    try:
        _validate(report)
        if channel.sock.fileno() != report["channel_fd"] or channel.auto_open != 0:
            raise ModelError("Unexpected TLS channel")
        print(json.dumps(report), flush=True)
        packet = sys.stdin.buffer.read(_MAX_BODY + _MAX_KEY + 2)
        key, separator, body = packet.partition(b"\n")
        if not separator or not re.fullmatch(rb"[!-~]{1,1024}", key) or (probe and body):
            raise ModelError("Invalid sender envelope")
        headers = {"Host": isolation.TARGET, "Authorization": "Bearer " + key.decode("ascii")}
        if probe:
            channel.request("GET", "/v1/models/" + _MODEL, headers=headers)
        else:
            if len(body) > _MAX_BODY or body != _body(json.loads(body)):
                raise ModelError("Invalid request body")
            headers["Content-Type"] = "application/json"
            channel.request("POST", "/v1/chat/completions", body=body, headers=headers)
        with channel.getresponse() as response:
            print(response.status, flush=True)
            if response.status == 200:
                try:
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                except http.client.IncompleteRead as error:
                    sys.stdout.buffer.write(error.partial[:MAX_RESPONSE_BYTES])
                    raise
                sys.stdout.buffer.write(raw)
                sys.stdout.buffer.flush()
                if response.length:
                    raise ModelError("Incomplete HTTP body")
    finally:
        channel.close()


def _start(probe):
    code = (f"import sys; sys.path.extend({[str(_ROOT), str(_ROOT / 'src')]!r}); "
            f"from analysis.pilot_sender import _child; _child({probe!r})")
    return subprocess.Popen([sys.executable, "-I", "-B", "-S", "-c", code], close_fds=True,
                            env=isolation.sender_environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0)


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _read(stream, limit, deadline, *, line=False):
    data = bytearray()
    while len(data) <= limit:
        if not select.select([stream], [], [], _remaining(deadline))[0]:
            raise TimeoutError
        block = os.read(stream.fileno(), min(limit + 1 - len(data), 65536))
        if not block:
            break
        data.extend(block)
        if line and data.endswith(b"\n"):
            break
    if len(data) > limit or (line and not data.endswith(b"\n")):
        raise ModelError("Invalid sender frame")
    return bytes(data)


def _transmit(child, packet, deadline):
    os.set_blocking(child.stdin.fileno(), False)
    while packet:
        if not select.select([], [child.stdin], [], _remaining(deadline))[1]:
            raise TimeoutError
        packet = packet[os.write(child.stdin.fileno(), packet):]
    child.stdin.close()
    data = _read(child.stdout, MAX_RESPONSE_BYTES + 5, deadline)
    return data, child.wait(timeout=_remaining(deadline)) == 0


def _decode(raw, complete):
    if not complete or len(raw) > MAX_RESPONSE_BYTES:
        raise _received_body_error(raw, incomplete=not complete, truncated=len(raw) > MAX_RESPONSE_BYTES)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise _received_body_error(raw) from None
    if not isinstance(value, dict):
        raise ReceivedResponseError(_response_evidence(value))
    return value


class PilotSender:
    """Serial, fail-closed transport for OpenAIModel after one authenticated model lookup."""

    def __init__(self, directory: Path):
        self.directory = reject_symlinks(directory)
        self.directory.mkdir(mode=0o700)
        _sync_directory(self.directory.parent)
        self.requests = 0
        self._ready = False
        self._probed = False
        self._credential = None

    def _record(self, name, value):
        write_json_new(reject_symlinks(self.directory / name), value)
        _sync_directory(self.directory)

    def _exchange(self, key, *, probe, body=b""):
        deadline = time.monotonic() + 45
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,1024}", key):
            raise ModelError("Missing or invalid credential")
        label = "probe" if probe else f"{self.requests:04d}"
        with _start(probe) as child:
            try:
                line = _read(child.stdout, 4096, min(deadline, time.monotonic() + 30), line=True)
                report = json.loads(line)
                _validate(report)
                self._record(label + ".isolation.json", report)
                data, complete = _transmit(child, key.encode() + b"\n" + body, deadline)
            finally:
                if child.poll() is None:
                    child.kill()
        status, _, raw = data.partition(b"\n")
        if not re.fullmatch(rb"[1-5][0-9]{2}", status):
            raise ModelError("No HTTP receipt from the isolated sender")
        try:
            self._record(label + ".http.json", {"http_status": int(status), "complete": complete})
        except (ValueError, OSError):
            if status == b"200" and key.encode() not in raw:
                raise _received_body_error(raw, incomplete=not complete, truncated=len(raw) > MAX_RESPONSE_BYTES) from None
            raise
        if status != b"200":
            raise ModelError(f"Pilot HTTP {int(status)}; no retry")
        if key.encode() in raw:
            raise ModelError("Discarded sensitive provider output")
        value = _decode(raw, complete)
        if key in json.dumps(value, ensure_ascii=False):
            raise ModelError("Discarded sensitive decoded output")
        return value

    def probe(self, api_key: str) -> dict:
        if self._probed:
            raise ModelError("Model lookup already consumed")
        self._probed = True
        try:
            model = self._exchange(api_key, probe=True)
        except ModelError:
            raise
        except Exception:
            raise ModelError("Isolated model lookup failed") from None
        if model.get("id") != _MODEL or model.get("object") != "model":
            raise ModelError("The fixed model could not be confirmed")
        self._credential = api_key
        self._ready = True
        return {"model": _MODEL, "http_status": 200}

    def __call__(self, payload: dict, api_key: str, timeout: float) -> dict:
        if not self._ready or self.requests >= PILOT_CONFIG["max_requests"]:
            raise ModelError("Pilot sender is not available")
        self._ready = False
        if timeout != 45 or api_key != self._credential:
            raise ModelError("Changed pilot credential or deadline")
        self.requests += 1
        try:
            result = self._exchange(api_key, probe=False, body=_body(payload))
        except ModelError:
            raise
        except Exception:
            raise ModelError("Isolated pilot request failed; no retry") from None
        self._ready = True
        return result
