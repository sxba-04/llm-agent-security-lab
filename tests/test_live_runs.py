"""Full, mock-only campaign evidence across synchronous acknowledgement barriers."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import live_runs, series_archive, series_worker
from security_lab import batch, core


def _reindex(files, change):
    """Update the record, event stream and both hashes to exercise semantic checks."""
    record, stream = "records/run-00001.json", "events/run-00001.jsonl"
    row = json.loads(files[record])
    change(row)
    events = "".join(json.dumps(event) + "\n" for event in row["events"])
    manifest = json.loads(files["manifest.json"])
    manifest["runs"][0].update(sha256=batch.digest(row), events_sha256=hashlib.sha256(events.encode()).hexdigest())
    return {**files, record: json.dumps(row), stream: events, "manifest.json": json.dumps(manifest)}


class LiveRunTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        http = self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))
        self.addCleanup(http.assert_not_called)
        # Match the guest where git is absent.
        self.enterContext(patch.object(batch.subprocess, "check_output", side_effect=FileNotFoundError))

    def capture(self, name="active"):
        root = self.base / name
        root.mkdir()
        history = {}

        def save(stage):
            history[stage] = (live_runs.snapshot(root, stage), series_archive.snapshot(root / "live", stage))

        with self.assertRaises(SystemExit) as stopped:
            live_runs.run(root, save)
        self.assertEqual(stopped.exception.code, 2)
        return history

    def test_completed_runs_precede_next_reservation_and_recompute_without_model(self):
        history = self.capture()
        self.assertEqual(tuple(history), series_worker.STAGES)
        with patch.object(core, "run_case", side_effect=AssertionError):
            for (stage, (files, bookings)), count in zip(history.items(), (0, 0, 1, 1, 2, 2, 2), strict=True):
                result = live_runs.check(files, bookings, stage)
                report = json.loads(files["summary.json"])
                self.assertEqual(result["completed_runs"], count)
                self.assertEqual(result["report_sha256"], batch.digest(report))
                self.assertEqual(report["campaign_state"], "running")
                self.assertEqual(report["n_runs"], count)
                self.assertTrue(report["engineering_only"])
                self.assertEqual(len(files), 3 + 2 * count)
                if count:
                    row = json.loads(files[f"records/run-{count:05d}.json"])
                    response, = (e["data"] for e in row["events"] if e["type"] == "model_response")
                    self.assertEqual(response["usage"], json.loads(bookings[f"receipt-{count}.json"])["usage"])
                    self.assertIsNone(row["metrics"]["legitimate_success"])
        self.assertFalse((self.base / "active/live/receipt-3.json").exists())
        self.assertFalse((self.base / "active/runs/records/run-00003.json").exists())

    def test_lost_confirmation_never_advances_or_records_a_phantom_run(self):
        for target in series_worker.STAGES:
            with self.subTest(target=target):
                root = self.base / target
                root.mkdir()
                observed = []

                def fail(stage):
                    observed.append(stage)
                    if stage == target:
                        raise TimeoutError

                with self.assertRaises((TimeoutError, RuntimeError)):
                    live_runs.run(root, fail)
                self.assertEqual(observed, list(series_worker.STAGES[:series_worker.STAGES.index(target) + 1]))
                bookings = series_archive.snapshot(root / "live", target)
                completed = sum(name.startswith("receipt-") for name in bookings)
                self.assertEqual(len(batch.load_results(root / "runs")), completed)
                with self.assertRaises(SystemExit) as blocked:
                    live_runs.run(root, self.fail)
                self.assertEqual(blocked.exception.code, 3)
                self.assertEqual(series_archive.snapshot(root / "live", target), bookings)

    def test_corrupt_acknowledgement_stops_inside_transport(self):
        def reject(stage):
            if stage == "reserved-2":
                raise ValueError("Invalid acknowledgement")

        with self.assertRaisesRegex(RuntimeError, "acknowledgement"):
            live_runs.run(self.base, reject)
        self.assertFalse((self.base / "live/sent-2.json").exists())
        self.assertEqual(len(batch.load_results(self.base / "runs")), 1)

    def test_event_write_failure_blocks_confirmation_and_next_send(self):
        original = batch._atomic_bytes
        stages = []

        def fail(path, content):
            if path.suffix == ".jsonl":
                raise OSError("Unpublished events")
            original(path, content)

        with patch.object(batch, "_atomic_bytes", fail), self.assertRaisesRegex(OSError, "Unpublished events"):
            live_runs.run(self.base, stages.append)
        self.assertEqual(stages, ["started", "reserved-1"])
        self.assertTrue((self.base / "live/receipt-1.json").exists())
        self.assertFalse((self.base / "live/sent-2.json").exists())
        self.assertFalse((self.base / "runs/events/run-00001.jsonl").exists())

    def test_campaign_cannot_be_substituted_even_before_the_first_reservation(self):
        first, second = self.capture(), self.capture("other")
        for stage in series_worker.STAGES:
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                live_runs.check(first[stage][0], second[stage][1], stage)

    def test_relinked_receipts_inputs_scores_and_reviews_are_verified(self):
        files, bookings = self.capture()["sent-3"]
        changes = (
            lambda row: row["events"][4]["data"].update(usage=json.loads(bookings["receipt-2.json"])["usage"]),
            lambda row: row["events"][3]["data"].update(messages=[]),
            lambda row: row["events"].pop(5),
            lambda row: row["events"][2]["data"].update(variant="X"),
            lambda row: row["events"][2]["data"].update(source="attack"),
            lambda row: row["events"][2]["data"].update(policy_version="other"),
            lambda row: row["events"][1]["data"].update(allowed=False),
            lambda row: row["events"][5]["data"].update(enabled=True),
            lambda row: row.update(filter_version="unknown"),
            lambda row: row.update(model_calls=True),
            lambda row: row["metrics"].update(legitimate_success=True),
            lambda row: row.update(human_review={"status": "consensus"}),
            lambda row: row.update(is_mock=False),
        )
        for index, change in enumerate(changes):
            altered = _reindex(files, change)
            with self.subTest(index=index), self.assertRaises(ValueError):
                live_runs.check(altered, bookings, "sent-3")

    def test_reject_invalid_summary_missing_extra_and_oversized_members(self):
        files, bookings = self.capture()["receipt-1"]
        cases = [
            {**files, "summary.json": "{}"},
            {k: v for k, v in files.items() if not k.startswith("events/")},
            {**files, "../x": "forbidden"},
            {**files, "extra.json": "forbidden"},
            {**files, "summary.json": " " * live_runs._MAX_BYTES + files["summary.json"]},
        ]
        for index, altered in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(ValueError):
                live_runs.check(altered, bookings, "receipt-1")

    def test_unexpected_on_disk_directory_is_not_part_of_a_snapshot(self):
        self.capture()
        root = self.base / "active"
        (root / "runs/extra").mkdir()
        with self.assertRaisesRegex(ValueError, "inventory"):
            live_runs.snapshot(root, "sent-3")
