"""Private temporary fixtures only. No requester, live transport or credential."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.comparison_pilot import prepare_plan, REQUIRED_CHECKS
from analysis.pilot_live import _sender_sources
from security_lab import backup, batch, pilot_audit, pilot_backup as dev, study
from security_lab.contracts import ModelReply
from test_pilot_audit import ATTEMPT, MODEL, _receipt


def _transport(folder, label):
    path = folder / "transport"
    batch.write_json(path / f"{label}.http.json", {"http_status": 200, "complete": True})
    batch.write_json(path / f"{label}.isolation.json", {
        "status": "passed", "target": "api.openai.com", "control_http": 200, "no_new_privs": True,
        "scope": "preconnected_tls", "channel_fd": 3, "tls": "TLSv1.3",
        "control": "llm-agent-security-lab-demo-api.onrender.com/healthz",
        "new_socket": "EPERM", "new_connect": "EPERM", "seccomp_filters_after": 2, "seccomp_filters_before": 1,
        "seccomp_bpf_sha256": "1" * 64})


class SyntheticReceipts:
    """Supply one synthetic usage object per position to exercise the real archive path."""
    name = MODEL
    provider = "openai"
    is_mock = False

    def __init__(self, folder, plan_hash):
        self.entries = {}
        self.folder = folder
        self.plan_hash = plan_hash

    def respond(self, messages, tools):
        index = len(self.entries) + 1
        usage, entry = _receipt(index)
        usage["study_plan_sha256"] = entry["metadata"]["study_plan_sha256"] = self.plan_hash
        self.entries[usage["reservation_id"]] = entry
        batch.write_json(self.folder / f"receipt-{index:04d}.json", usage)
        _transport(self.folder, f"{index:04d}")
        return ModelReply(text="Synthetic fixture", usage=usage)


class DevBackupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name).resolve()
        self.folder = self.workspace / dev.DEV_DIRECTORY
        self.path = self.workspace / dev.LEDGER

    def test_missing_empty_and_interrupted_starts_cannot_look_complete(self):
        self.assertNotIn("dev_comparison", backup._check_workspace(self.workspace))
        batch.write_json(self.path, {"reservations": {"one": {"metadata": {"study_plan_sha256": dev.DEV_PLAN_SHA256}}}})
        with self.assertRaisesRegex(ValueError, "Missing DEV comparison"):
            backup._check_workspace(self.workspace)
        self.folder.mkdir()
        with self.assertRaisesRegex(ValueError, "separate offline archive"):
            backup._check_workspace(self.workspace)
        batch.write_json(self.folder / "plan.json", {})
        with self.assertRaisesRegex(ValueError, "separate offline archive"):
            backup._check_workspace(self.workspace)
        batch.write_json(self.folder / "completed.json", {})
        with self.assertRaises(ValueError):
            backup._check_workspace(self.workspace)

    def _fixture(self):
        plan = prepare_plan()
        plan["sender_sources"] = _sender_sources()
        plan["provider_config"]["enabled"] = True
        plan_hash = batch.digest(plan)
        model = SyntheticReceipts(self.folder, plan_hash)
        campaign = self.workspace / dev.DEV_CAMPAIGN
        parent = plan["provenance"]
        with patch.object(batch, "provenance", return_value={**parent, "git_commit": None}):
            batch.run_batch(plan["cases"], campaign, lambda *_: model, variants=plan["variants"],
                            sources=plan["sources"], provider_config=plan["provider_config"])
        linked = study.link_campaigns(plan, [campaign])
        report = study.study_report(plan, linked, [campaign])
        worker = {"preflight_passed": True, "status": "passed", "plan_sha256": plan_hash,
                  "checks": dict.fromkeys(REQUIRED_CHECKS, True)}
        batch.write_json(self.path, {"schema_version": 1, "currency": "EUR", "halted": False, "reservations": model.entries})
        _transport(self.folder, "probe")
        start = {"attempt_id": ATTEMPT, "plan_sha256": plan_hash, "opening_sha256": batch.digest({}), "worker": worker}
        end = {"attempt_id": ATTEMPT, "plan_sha256": plan_hash, "report_sha256": batch.digest(report),
               "model_api_requests": 96, "recorded_runs": 96, "local_estimate_eur": "0.002880",
               "ledger_sha256": study._hash_file(self.path)}
        for name, value in (("completed", end), ("start", start), ("worker", worker), ("plan", plan),
                            ("access", {"http_status": 200, "model": MODEL}), ("evidence", linked), ("report", report)):
            batch.write_json(self.folder / f"{name}.json", value)
        self.enterContext(patch.object(dev, "DEV_PLAN_SHA256", plan_hash))
        self.enterContext(patch.object(pilot_audit, "HISTORY_SHA256", batch.digest({})))
        self.enterContext(patch.object(dev, "verify_pilot_ledger", return_value={"fake1", "fake2"}))
        self.enterContext(patch.object(backup, "verify_paid_attempt",
                                       return_value={"state": "completed", "source_provenance": {}}))
        return parent

    def test_verify_every_booking_and_use_the_controllers_commit(self):
        parent = self._fixture()
        checked = backup._check_workspace(self.workspace)
        self.assertTrue(checked["campaigns_complete"])
        self.assertTrue(checked["evidence_complete"])
        self.assertEqual(checked["dev_comparison"]["model_api_requests"], 96)
        name = dev.DEV_CAMPAIGN.as_posix()
        self.assertIsNone(checked["campaigns"][name]["source_provenance"]["git_commit"])
        sources = backup._source_provenance(checked)[name]
        self.assertEqual(sources["git_commit"], parent["git_commit"])
        self.assertIn("scripts/check_worker_isolation.py", sources["source_sha256"])
        self.assertIn("analysis/pilot_sender.py", sources["source_sha256"])
        for file, field, changed in (("start.json", "attempt_id", "1" * 32),
                                     ("worker.json", "preflight_passed", False),
                                     ("transport/0001.isolation.json", "new_socket", "OK"),
                                     ("transport/0001.isolation.json", "tls", "TLSv1.1"),
                                     ("transport/0001.http.json", "complete", False),
                                     ("access.json", "model", "different"),
                                     ("receipt-0002.json", "response_id", "unmatched"),
                                     ("completed.json", "local_estimate_eur", "0.01"),
                                     ("completed.json", "ledger_sha256", "0" * 64)):
            path = self.folder / file
            before = path.read_bytes()
            batch.write_json(path, {**study._read_json(path), field: changed})
            with self.subTest(file=file, field=field), self.assertRaises(ValueError):
                backup._check_workspace(self.workspace)
            path.write_bytes(before)
