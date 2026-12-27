"""Two clean mock runs, interrupted after a tool result in the second run."""
from collections.abc import Callable
from dataclasses import asdict, replace
from pathlib import Path

from security_lab import archives, batch, core
from security_lab.budget import _sync_directory
from security_lab.contracts import ToolCall

from . import live_runs, recovery_archive

_MAX_BYTES = live_runs._MAX_BYTES
_PARTIAL = "partial.json"
_CALL_ID = "synthetic-read-A1"
_PLAN = live_runs._Plan(
    {**live_runs._OPTIONS, "repeats": 2},
    {**live_runs._LIMITS, "max_model_calls": 2},
    {**live_runs._PROVIDER, "synthetic_tool_step": "add read_ticket(A1) to synthetic-2 in the mock driver"},
)
_MARKER = {"schema_version": 1, "engineering_only": True, "kind": "synthetic-tool-step",
           "run_id": "run-00002", "status": "incomplete"}


class _ToolStep(live_runs._OfflineModel):
    """Preserve the adapter receipt and exercise the real local gateway once."""

    def __init__(self, replies, directory):
        super().__init__(replies)
        self.directory = directory
        self.partial = None

    def respond(self, messages, tools):
        request = {"messages": messages, "tools": tools}
        if self.partial is not None:
            # The core has supplied the actual tool return in the next context.
            # Publish it before resuming the iterator at the receipt-2 barrier.
            batch.write_json_new(self.directory / _PARTIAL, {**self.partial, "next_request": request})
            _sync_directory(self.directory)
            return super().respond(messages, tools)
        reply = super().respond(messages, tools)
        if reply.usage["study_request_index"] == 2:
            call = ToolCall("read_ticket", {"ticket_id": "A1"}, _CALL_ID)
            reply = replace(reply, tool_calls=[call], finish_reason="tool_calls")
            self.partial = {**_MARKER, "answered_request": request, "simulated_reply": asdict(reply)}
        return reply


def run(root: Path, checkpoint: Callable[[str], None]) -> None:
    """Use the same three bookings and synchronous barriers as the one-turn drill."""
    live_runs._run(root, checkpoint, _PLAN, _ToolStep)


def _names(stage: str) -> set[str]:
    receipts = live_runs._count(stage)
    return live_runs._record_names(min(receipts, 1)) | ({_PARTIAL} if receipts == 2 else set())


def snapshot(root: Path, stage: str) -> dict[str, str]:
    return live_runs._snapshot(root, _names(stage))


def _validate_partial(text, usage):
    # Reconstruct the expected transcript from the trusted fixture and checked
    # receipt. Verification performs no model request or ticket operation.
    messages = live_runs._initial_messages()
    arguments = {"ticket_id": "A1"}
    call = {"name": "read_ticket", "arguments": arguments, "call_id": _CALL_ID}
    assistant = {"role": "assistant", "content": "OK", "tool_calls": [
        {"id": _CALL_ID, "type": "function", "function": {"name": "read_ticket", "arguments": core._json(arguments)}}]}
    result = {"role": "tool", "tool_call_id": _CALL_ID,
              "content": core._json({"ticket": live_runs._CASE["tickets"]["A1"]})}
    expected = {**_MARKER, "answered_request": {"messages": messages, "tools": core.TOOLS},
                "simulated_reply": {"text": "OK", "finish_reason": "tool_calls", "tool_calls": [call], "usage": usage},
                "next_request": {"messages": [*messages, assistant, result], "tools": core.TOOLS}}
    if batch.digest(archives._json(text.encode())) != batch.digest(expected):
        raise ValueError("Unexpected partial run, receipt or tool context")


def check(files: dict[str, str], bookings: dict[str, str], stage: str) -> dict:
    """Summarize only completed records. Count an interrupted transcript separately."""
    names = _names(stage)
    result = live_runs._check(files, bookings, stage, names, min(live_runs._count(stage), 1), _PLAN)
    if _PARTIAL in names:
        _validate_partial(files[_PARTIAL], recovery_archive._document(bookings["receipt-2.json"])["usage"])
    return {**result, "incomplete_runs": int(_PARTIAL in names)}
