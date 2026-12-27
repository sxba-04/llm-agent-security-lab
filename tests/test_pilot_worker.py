"""Networkless and disposable pilot fixtures; no credential, provider or external call."""
from dataclasses import asdict
import io
import json
import os
from pathlib import Path
import platform
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from analysis.comparison_pilot import prepare_plan
from scripts import check_worker_isolation as isolation
from security_lab import pilot_worker as worker, study
from security_lab.batch import digest, load_results, write_json_new
from security_lab.contracts import BudgetExceeded, ModelError, ModelReply, ReceivedResponseError, ToolCall
from security_lab.core import SYSTEM_PROMPT, TOOLS

REQUEST = {"kind": "request", "messages": [{"role": "system", "content": SYSTEM_PROMPT + "\nTrusted session: {}"}],
           "tools": TOOLS}
RECORD = {"kind": "record", "index": 1}
REPLY = {"reply": asdict(ModelReply(text="Synthetic test reply", usage={"model": worker.WorkerModel.name}))}


class PilotProtocolTests(unittest.TestCase):
    def test_only_one_complete_bounded_frame(self):
        for data in (b"[]\n", b'{"a":1,"a":2}\n', b'{"a":2}\n\n', b'{"a":NaN}\n'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                worker._decode(data, 100)
        with self.assertRaises(ValueError):
            worker._frame(REPLY, 12)
        with self.assertRaises(TimeoutError):
            worker._wait(None, 0)
        data = worker._frame(REQUEST, worker.REQUEST_BYTES)
        for parts in ([data[:12], b""], [b"y" * (worker.REQUEST_BYTES + 1)]):
            stream, deadline = Mock(), time.monotonic() + 1
            with (patch.object(worker, "_wait"), patch.object(worker.os, "read", side_effect=parts),
                  self.assertRaises(ValueError)):
                worker._receive(stream, deadline)
        with (patch.object(worker, "_wait"), patch.object(worker.os, "read", side_effect=[data[:9], data[9:]])):
            self.assertEqual(worker._receive(Mock(), time.monotonic() + 1), REQUEST)
        sent = bytearray()

        def write(_, chunk):
            sent.extend(chunk[:8])
            return len(chunk[:8])

        with patch.object(worker, "_wait"), patch.object(worker.os, "write", side_effect=write):
            worker._send(Mock(), REPLY, time.monotonic() + 1)
        self.assertEqual(worker._decode(sent, worker.REPLY_BYTES), REPLY)

    def test_round_trip_tool_call_and_parent_errors(self):
        model = worker.WorkerModel()
        reply = ModelReply(tool_calls=[ToolCall("read_ticket", {"ticket_id": "T01"}, "abc")])
        with patch.object(worker, "sys") as system:
            system.stdout.buffer = io.BytesIO()
            system.stdin.buffer = io.BytesIO(worker._frame({"reply": asdict(reply)}, worker.REPLY_BYTES))
            self.assertEqual(model.respond(REQUEST["messages"], TOOLS), reply)
            self.assertEqual(json.loads(system.stdout.buffer.getvalue()), REQUEST)
            with self.assertRaises(ModelError):
                model.respond([], [])
        for error in (BudgetExceeded("private error"), ReceivedResponseError({"reservation_id": "fake"}),
                      ModelError("private error")):
            exchange = Mock(side_effect=error)
            response = worker._respond(REQUEST, exchange)
            self.assertNotIn("private error", str(response))
            with patch.object(worker, "_ask", return_value=response), self.assertRaises(type(error)) as raised:
                model.respond([], [])
            if isinstance(error, ReceivedResponseError):
                self.assertEqual(raised.exception.usage, error.usage)
            exchange.assert_called_once_with(REQUEST)

    def test_bad_request_or_position_never_invokes_callback(self):
        for message in (RECORD, {**REQUEST, "extra": 0}, {**REQUEST, "tools": []}, {**REQUEST, "messages": []},
                        {**REQUEST, "messages": [{"role": "system", "content": "other"}]}):
            child, exchange = Mock(), Mock()
            with (self.subTest(kind=message["kind"]), patch.object(worker, "_receive", return_value=message),
                  self.assertRaises(ValueError)):
                worker._serve_run(child, exchange, 1)
            exchange.assert_not_called()
        invalid_exchange = Mock(return_value={"other": 1})
        with self.assertRaises(ValueError):
            worker._respond(REQUEST, invalid_exchange)

    def test_positive_acknowledgement_is_required_after_every_run(self):
        child = Mock()
        for messages, returns, expected in (([REQUEST, {**RECORD, "index": True}], [REPLY], 1),
                                            ([REQUEST] * 13, [REPLY] * 12, 12),
                                            ([REQUEST, REQUEST], [ModelError()], 1),
                                            ([REQUEST, RECORD], [REPLY, {"accepted": 1}], 2)):
            exchange = Mock(side_effect=returns)
            with (patch.object(worker, "_receive", side_effect=messages),
                  patch.object(worker, "_send") as send, self.assertRaises(ValueError)):
                worker._serve_run(child, exchange, 1)
            self.assertEqual(exchange.call_count, expected)
            self.assertNotIn({"accepted": True}, [call.args[1] for call in send.call_args_list])
        for error in (ModelError(), ReceivedResponseError({"reservation_id": "fake"}), BudgetExceeded()):
            exchange = Mock(side_effect=error)
            with (patch.object(worker, "_receive", side_effect=[REQUEST, RECORD]),
                  patch.object(worker, "_send") as send, self.assertRaises(type(error))):
                worker._serve_run(child, exchange, 1)
            exchange.assert_called_once_with(REQUEST)
            self.assertEqual(send.call_args.args[1], {"accepted": False})
        exchange = Mock(side_effect=[REPLY, {"accepted": True}])
        with (patch.object(worker, "RUNS", 1), patch.object(worker.os, "set_blocking"),
              patch.object(worker, "_receive", side_effect=[REQUEST, RECORD]), patch.object(worker, "_send") as send):
            worker.serve_pilot(child, exchange)
        self.assertEqual([call.args[1] for call in send.call_args_list], [REPLY, {"accepted": True}])


class PilotWorkerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.output = self.root / "worker/campaign"
        self.plan = prepare_plan()
        self.plan["provider_config"]["enabled"] = True
        self.input = self.root / "plan.json"
        write_json_new(self.input, self.plan)

    def test_only_fixed_mode_and_hashed_plan_can_start(self):
        exchange = Mock()
        for invalid in ({"pilot_dir": self.root, "exchange": exchange}, {"exchange": exchange},
                        {"pilot_dir": self.root, "before_start": Mock(), "exchange": exchange, "rehearsal_dir": self.root}):
            with self.assertRaises(ValueError):
                isolation.run_probe(**invalid)
        with patch.object(worker, "INPUT", self.input), self.assertRaises(ValueError):
            worker.run_pilot("0" * 64)
        self.plan["provider_config"]["enabled"] = False
        self.input.write_text(json.dumps(self.plan))
        with self.assertRaises(ValueError):
            isolation._worker_program([], None, self.root)
        exchange.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_parent_stop_seals_single_durable_run(self):
        plan_hash = digest(self.plan)
        for accepted in (False, True):
            output = self.root / str(accepted)
            calls = []
            def ask(message):
                calls.append(message["kind"])
                if message["kind"] == "request":
                    return {"received_error": {"reservation_id": "synthetic"}}
                return {"accepted": accepted}
            with (patch.object(worker, "INPUT", self.input), patch.object(worker, "CAMPAIGN", output),
                  patch.object(worker, "_ask", side_effect=ask), self.assertRaises(ValueError)):
                worker.run_pilot(plan_hash)
            self.assertEqual(calls, ["request", "record"])
            manifest = study._read_json(output / "manifest.json")
            self.assertEqual(manifest["state"], "stopped" if accepted else "interrupted")
            self.assertEqual(manifest["completed_runs"], 1)
            self.assertEqual(load_results(output)[0]["status"], "technical_error")

    def test_release_refusal_leaves_no_exchange(self):
        exchange = Mock()
        release = Mock(side_effect=ValueError("declined"))
        checks = Mock(return_value=dict.fromkeys(range(14), True))
        with (patch.object(isolation.subprocess, "Popen") as launch,
              patch.object(isolation, "_read_frame", return_value={}),
              self.assertRaisesRegex(ValueError, "declined")):
            isolation._exchange(["synthetic"], {}, checks, 5, release=release, exchange=exchange)
        release.assert_called_once()
        exchange.assert_not_called()
        launch.return_value.__enter__.return_value.stdin.write.assert_called_once_with(b"{}\n")

    @unittest.skipUnless(platform.system() == "Linux", "Requires Linux namespaces")
    def test_real_worker_with_disposable_fake_parent(self):
        if any(not os.access(path, os.X_OK) for path in (isolation.UNSHARE, isolation.BWRAP, isolation.RUNTIME,
                                                          "/usr/bin/ldd")):
            self.skipTest("Namespace tools unavailable")
        events = []

        def release(report):
            self.assertEqual(report["plan_sha256"], digest(self.plan))
            self.assertTrue(report["preflight_passed"])
            self.assertEqual(len(report["checks"]), 14)
            events.append("released")

        def exchange(message):
            self.assertEqual(events[0], "released")
            events.append(message["kind"])
            if message["kind"] == "request":
                return REPLY
            index = message["index"]
            record = study._read_json(self.output / f"records/run-{index:05d}.json")
            self.assertEqual(record["final_text"], REPLY["reply"]["text"])
            return {"accepted": True}

        try:
            result = isolation.run_probe(pilot_dir=self.root, before_start=release, exchange=exchange)
        except ValueError as error:
            if not events and "Operation not permitted" in str(error):
                self.skipTest("Namespace creation blocked by host policy")
            raise
        self.assertEqual(result["status"], "passed")
        self.assertEqual(events, ["released"] + ["request", "record"] * 96)
        self.assertEqual(len(load_results(self.output)), 96)
