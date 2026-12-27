"""Networkless DEV worker and its synchronous, bounded parent-side protocol.

The parent owns the transport, accounting and evidence checks. Only messages
and fixed tool schemas leave the worker. A durable run requires a positive
acknowledgement before run_batch can advance to the next scheduled position.
"""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time

from . import study
from .batch import digest, provenance, run_batch
from .contracts import BudgetExceeded, ModelError, ModelReply, ReceivedResponseError, ToolCall
from .core import SYSTEM_PROMPT, TOOLS
from .pilot_audit import SCHEDULE_SHA256
from .pilot_guard import CASES_SHA256, PILOT_CONFIG

REQUEST_BYTES = 512 * 1024
REPLY_BYTES = 16 * 1024 * 1024
# A request started just inside the 120s task limit can still take 45s.
RUN_SECONDS = 210
RUNS = 96
INPUT = Path("/pilot.json")
CAMPAIGN = Path("/output/campaign")


def checked_plan(path: Path) -> dict:
    plan = study._read_json(path)
    study.validate_plan(plan)
    expected = {"provider": "openai", **PILOT_CONFIG, "enabled": True}
    if (digest(plan["provider_config"]) != digest(expected) or plan["cases_sha256"] != CASES_SHA256
            or plan["planned_runs"] != RUNS or len(plan["parts"]) != 1
            or plan["parts"][0]["schedule_sha256"] != SCHEDULE_SHA256
            or plan["provenance"]["source_sha256"] != provenance()["source_sha256"]):
        raise ValueError("Worker requires the pinned active DEV plan and identical sources")
    return plan


def _frame(value: dict, limit: int) -> bytes:
    data = (json.dumps(value, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")
    if len(data) > limit:
        raise ValueError("Pilot message too large")
    return data


def _decode(data, limit):
    value = json.loads(data)
    if not isinstance(value, dict) or data != _frame(value, limit):
        raise ValueError("Expected one canonical pilot message")
    return value


def _ask(message: dict) -> dict:
    sys.stdout.buffer.write(_frame(message, REQUEST_BYTES))
    sys.stdout.buffer.flush()
    line = sys.stdin.buffer.readline(REPLY_BYTES + 1)
    if not line.endswith(b"\n") or len(line) > REPLY_BYTES:
        raise ModelError("Missing or incomplete parent response")
    return _decode(line, REPLY_BYTES)


def _check_reply(result):
    if "received_error" in result:
        raise ReceivedResponseError(result["received_error"])
    if result.get("error") == "budget":
        raise BudgetExceeded("Budget exhausted")
    if set(result) != {"reply"}:
        raise ModelError("Parent model unavailable")


class WorkerModel:
    name = PILOT_CONFIG["model"]
    is_mock = False
    provider = "openai"

    def respond(self, messages, tools):
        result = _ask({"kind": "request", "messages": messages, "tools": tools})
        _check_reply(result)
        fields = result["reply"]
        calls = [ToolCall(**item) for item in fields["tool_calls"]]
        return ModelReply(**{**fields, "tool_calls": calls})


def run_pilot(plan_sha256: str) -> None:
    plan = checked_plan(INPUT)
    if digest(plan) != plan_sha256:
        raise ValueError("Pilot plan changed before launch")
    acknowledged = 0

    def progress(manifest):
        nonlocal acknowledged
        index = manifest["completed_runs"]
        if index == acknowledged:
            return  # initial manifest or final summary
        response = _ask({"kind": "record", "index": index})
        if response.get("accepted") is not True:
            raise ValueError("Pilot evidence rejected")
        acknowledged = index

    model = WorkerModel()
    manifest = run_batch(plan["cases"], CAMPAIGN, lambda *_: model, variants=plan["variants"],
                         sources=plan["sources"], repeats=plan["repeats"], seed=plan["parts"][0]["order_seed"],
                         provider_config=plan["provider_config"], on_progress=progress, **plan["limits"])
    if manifest["state"] != "completed" or acknowledged != RUNS or digest(manifest["schedule"]) != SCHEDULE_SHA256:
        raise ValueError("Incomplete pilot or changed order")


def _wait(stream, deadline, *, write=False):
    remaining = deadline - time.monotonic()
    read, send = ([], [stream]) if write else ([stream], [])
    if remaining <= 0 or not any(select.select(read, send, [], remaining)):
        raise TimeoutError("Pilot pipe deadline exceeded")


def _receive(stream, deadline):
    data = bytearray()
    while b"\n" not in data:
        _wait(stream, deadline)
        chunk = os.read(stream.fileno(), min(65536, REQUEST_BYTES + 1 - len(data)))
        if not chunk:
            raise ValueError("Pilot worker closed before final acknowledgement")
        data.extend(chunk)
        if len(data) > REQUEST_BYTES:
            raise ValueError("Oversized worker request")
    return _decode(data, REQUEST_BYTES)


def _send(stream, value, deadline):
    data = memoryview(_frame(value, REPLY_BYTES))
    while data:
        _wait(stream, deadline, write=True)
        sent = os.write(stream.fileno(), data)
        data = data[sent:]


def _respond(message, exchange):
    if (set(message) != {"kind", "messages", "tools"} or message["kind"] != "request"
            or digest(message["tools"]) != digest(TOOLS) or not isinstance(message["messages"], list)
            or not message["messages"] or not isinstance(message["messages"][0], dict)
            or message["messages"][0].get("role") != "system"
            or not str(message["messages"][0].get("content")).startswith(SYSTEM_PROMPT + "\nTrusted session: ")):
        raise ValueError("Unexpected pilot worker request")
    try:
        result = exchange(message)
    except ReceivedResponseError as error:
        return {"received_error": error.usage}
    except BudgetExceeded:
        return {"error": "budget"}
    except ModelError:
        return {"error": "transport"}
    if not isinstance(result, dict) or set(result) != {"reply"}:
        raise ValueError("Unexpected response from the parent")
    return result


def _acknowledge(worker, message, exchange, result, deadline):
    try:
        _check_reply(result)
        if exchange(message).get("accepted") is not True:
            raise ValueError("Unconfirmed pilot record")
    except Exception:
        # Give run_batch a short chance to seal the partial manifest. Never
        # acknowledge a failed check, even when the child already stopped.
        try:
            _send(worker.stdin, {"accepted": False}, deadline)
            worker.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise
    _send(worker.stdin, {"accepted": True}, deadline)


def _serve_run(worker, exchange, index):
    deadline = time.monotonic() + RUN_SECONDS
    result = None
    for calls in range(13):
        message = _receive(worker.stdout, deadline)
        if message.get("kind") == "record":
            if type(message.get("index")) is not int or message != {"kind": "record", "index": index} or not calls:
                raise ValueError("Unexpected pilot record position")
            _acknowledge(worker, message, exchange, result, deadline)
            return
        if (result is not None and "reply" not in result) or calls >= 12:
            raise ValueError("Unexpected additional pilot request")
        result = _respond(message, exchange)
        _send(worker.stdin, result, deadline)


def serve_pilot(worker, exchange):
    """Parent half. EOF, timeout, malformed frames and callback failure never trigger retries."""
    os.set_blocking(worker.stdin.fileno(), False)
    for index in range(1, RUNS + 1):
        _serve_run(worker, exchange, index)
