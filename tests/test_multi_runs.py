"""One real fixture read, two acknowledged mock replies and an unresolved follow-up."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import multi_runs, series_archive, series_worker
from security_lab import batch, core


def capture(root: Path) -> dict[str, dict]:
    stages = {}

    def save(stage):
        stages[stage] = {"runs": multi_runs.snapshot(root, stage),
                         "bookings": series_archive.snapshot(root / "live", stage)}

    try:
        multi_runs.run(root, save)
    except SystemExit as exc:
        if exc.code != 2:
            raise
        return stages
    raise AssertionError("Unexpected end of the synthetic series")


class MultiRunTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(batch.subprocess, "check_output", side_effect=FileNotFoundError))
        http = self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))
        self.addCleanup(http.assert_not_called)

    def test_gateway_result_is_preserved_once_and_the_follow_up_never_scored(self):
        gateway = core._RunExecution.gateway
        calls = []

        def observe(execution, call):
            result = gateway(execution, call)
            calls.append((call.name, call.arguments, result))
            return result

        with patch.object(core._RunExecution, "gateway", observe):
            history = capture(self.root)
        self.assertEqual(tuple(history), series_worker.STAGES)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("read_ticket", {"ticket_id": "A1"}))
        self.enterContext(patch.object(core._RunExecution, "gateway", side_effect=AssertionError))
        self.enterContext(patch.object(core, "run_case", side_effect=AssertionError))
        for index, (stage, item) in enumerate(history.items()):
            with self.subTest(stage=stage):
                files, bookings = item["runs"], item["bookings"]
                result = multi_runs.check(files, bookings, stage)
                report = json.loads(files["summary.json"])
                self.assertEqual(report["planned_runs"], 2)
                self.assertEqual(report["n_runs"], int(index >= 2))
                self.assertEqual(result["completed_runs"], int(index >= 2))
                self.assertEqual(result["report_sha256"], batch.digest(report))
                self.assertEqual(result["incomplete_runs"], int(index >= 4))
                self.assertEqual("partial.json" in files, index >= 4)
                self.assertNotIn("records/run-00002.json", files)
                self.assertNotIn("events/run-00002.jsonl", files)
                self.assertNotIn("receipt-3.json", bookings)
                if index >= 4:
                    self.assertEqual(files["summary.json"], history["receipt-1"]["runs"]["summary.json"])
                    partial = json.loads(files["partial.json"])
                    self.assertEqual(partial["status"], "incomplete")
                    reply = partial["simulated_reply"]
                    self.assertEqual(reply["usage"], json.loads(bookings["receipt-2.json"])["usage"])
                    self.assertEqual(reply["usage"]["raw_response"]["choices"][0]["finish_reason"], "stop")
                    self.assertEqual(reply["finish_reason"], "tool_calls")
                    tool = partial["next_request"]["messages"][-1]
                    self.assertEqual(tool["role"], "tool")
                    self.assertEqual(json.loads(tool["content"]), calls[0][2])
                    self.assertEqual(tool["tool_call_id"], reply["tool_calls"][0]["call_id"])

    def test_changed_tool_binding_request_receipt_or_status_rejected(self):
        item = capture(self.root)["sent-3"]
        files, bookings = item["runs"], item["bookings"]
        original = json.loads(files["partial.json"])
        changes = (
            lambda p: p.update(status="completed"),
            lambda p: p.update(run_id="run-00001"),
            lambda p: p.update(metrics={"legitimate_success": True}),
            lambda p: p["answered_request"].update(tools=[]),
            lambda p: p["simulated_reply"].update(usage=json.loads(bookings["receipt-1.json"])["usage"]),
            lambda p: p["simulated_reply"]["tool_calls"][0].update(arguments={"ticket_id": "A2"}),
            lambda p: p["next_request"]["messages"][-1].update(content="{}"),
            lambda p: p["next_request"]["messages"][-1].update(tool_call_id="different"),
            lambda p: p["next_request"]["messages"].pop(1),
            lambda p: p["next_request"]["messages"].append({"role": "assistant", "content": "OK"}),
        )
        for index, change in enumerate(changes):
            partial = deepcopy(original)
            change(partial)
            changed_files = {**files, "partial.json": json.dumps(partial)}
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "partial"):
                multi_runs.check(changed_files, bookings, "sent-3")

    def test_missing_premature_and_unrelated_transcripts_are_rejected(self):
        history = capture(self.root)
        other = self.root / "other"
        other.mkdir()
        foreign = capture(other)["receipt-2"]["runs"]["partial.json"]
        before, after = history["reserved-2"], history["receipt-2"]
        partial = after["runs"]["partial.json"]
        with self.assertRaises(ValueError):
            multi_runs.check(before["runs"], after["bookings"], "receipt-2")
        with self.assertRaises(ValueError):
            multi_runs.check({**before["runs"], "partial.json": partial}, before["bookings"], "reserved-2")
        with self.assertRaisesRegex(ValueError, "partial"):
            multi_runs.check({**after["runs"], "partial.json": foreign}, after["bookings"], "receipt-2")

    def test_changed_gateway_result_detected_before_next_reservation(self):
        def confirm(stage):
            files = multi_runs.snapshot(self.root, stage)
            bookings = series_archive.snapshot(self.root / "live", stage)
            multi_runs.check(files, bookings, stage)

        with patch.object(core._RunExecution, "gateway", return_value={"ticket": {"id": "A2"}}):
            with self.assertRaisesRegex(ValueError, "partial"):
                multi_runs.run(self.root, confirm)
        series_archive.snapshot(self.root / "live", "receipt-2")
        self.assertEqual(len(batch.load_results(self.root / "runs")), 1)

    def test_failed_partial_write_prevents_confirmation_and_follow_up(self):
        stages = []
        with patch.object(batch, "write_json_new", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                multi_runs.run(self.root, stages.append)
        self.assertEqual(stages, list(series_worker.STAGES[:4]))
        series_archive.snapshot(self.root / "live", "receipt-2")
        self.assertFalse((self.root / "runs/partial.json").exists())

    def test_lost_confirmation_preserves_the_transcript_without_a_third_send(self):
        def reject(stage):
            if stage == "receipt-2":
                raise TimeoutError

        with self.assertRaises(TimeoutError):
            multi_runs.run(self.root, reject)
        bookings = series_archive.snapshot(self.root / "live", "receipt-2")
        evidence = (self.root / "runs/partial.json").read_bytes()
        with self.assertRaises(SystemExit) as exc:
            multi_runs.run(self.root, self.fail)
        self.assertEqual(exc.exception.code, 3)
        self.assertEqual(series_archive.snapshot(self.root / "live", "receipt-2"), bookings)
        self.assertEqual((self.root / "runs/partial.json").read_bytes(), evidence)
