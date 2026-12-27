"""One fixed, separately authorized DEV comparison. Never imported by the web service."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from scripts import check_worker_isolation as isolation
from security_lab import batch, study
from security_lab.batch import digest, write_json_new
from security_lab.budget import euros
from security_lab.clean_b_run import LEDGER
from security_lab.cli_ledger import local_ledger
from security_lab.contracts import ModelError, ReceivedResponseError
from security_lab.documents import reject_symlinks
from security_lab.pilot_audit import PilotAudit, _check_response
from security_lab.pilot_backup import DEV_DIRECTORY as ATTEMPT, DEV_PLAN_SHA256
from security_lab.pilot_guard import PILOT_CAP_EUR, PILOT_CONFIG, _sync_directory
from security_lab.providers import OpenAIModel

from . import comparison_pilot as rehearsal
from .pilot_sender import PilotSender


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "runs"


def _key():
    path = reject_symlinks(ROOT / ".env.local")
    info = path.stat()
    if info.st_mode & 0o077 or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_size > 8192:
        raise ValueError("Expected the private single-use environment file")
    match = re.fullmatch(rb"OPENAI_API_KEY=(sk-[A-Za-z0-9_-]+)\r?\n?", study._read_bounded_input(path))
    if not match:
        raise ValueError("Missing pilot credential")
    return match[1].decode("ascii")


def _sender_sources():
    programs = (Path(__file__), ROOT / "analysis/pilot_sender.py", ROOT / "scripts/check_sender_isolation.py")
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in programs}


def _plan(directory, receipt):
    """Derive a distinct paid identity from the checksummed, disabled rehearsal."""
    base = rehearsal.prepare_plan()
    _, claim = rehearsal.verified_claim(directory, digest(base), receipt)
    if base["provenance"]["git_status"] != "" or not base["provenance"]["git_commit"]:
        raise ValueError("Require a clean, committed revision")
    plan = {**base, "provider_config": {**base["provider_config"], "enabled": True},
            "rehearsal_sha256": receipt, "opening_ledger_sha256": claim["ledger_sha256"]}
    plan["sender_sources"] = _sender_sources()
    study.validate_plan(plan)
    return plan, claim


def _validate_start(plan, report):
    checks = report["checks"]
    if (report.get("preflight_passed") is not True or report["status"] != "passed"
            or report["plan_sha256"] != digest(plan) or set(checks) != rehearsal.REQUIRED_CHECKS
            or not all(v is True for v in checks.values())):
        raise ValueError("Worker start checks failed")


def _publish(folder, name, value):
    write_json_new(folder / name, value)
    _sync_directory(folder)


def _claim(folder, plan, ledger, attempt, report):
    _validate_start(plan, report)
    with ledger.preflight_study(PILOT_CAP_EUR, study_plan_sha256=digest(plan),
                                attempt_id=attempt, max_requests=PILOT_CONFIG["max_requests"]) as opening:
        if rehearsal.check_history(WORKSPACE) != plan["opening_ledger_sha256"]:
            raise ValueError("Unexpected project balance")
        if digest(study._read_json(folder / "plan.json")) != digest(plan):
            raise ValueError("Pilot input changed")
        _publish(folder, "start.json", {"attempt_id": attempt, "plan_sha256": digest(plan),
                                        "opening_sha256": digest(opening), "worker": report,
                                        "started_utc": datetime.now(timezone.utc).isoformat()})


class Series:
    """Acknowledge every persisted run before permitting another model request."""

    def __init__(self, folder, plan, ledger, opening_messages, sender, key):
        self.folder, self.plan, self.ledger = folder, plan, ledger
        self.opening_messages = opening_messages
        self.attempt = uuid4().hex
        self._position = 0
        self._history = []
        self._receipts = []
        self._pending = []
        self._responses = set()
        self._started = False
        self._order = batch.schedule(plan["cases"], plan["variants"], plan["sources"], 1, plan["base_seed"])
        self.audit = PilotAudit(self._order, ledger.snapshot(), attempt_id=self.attempt, plan_sha256=digest(plan))
        self.model = OpenAIModel({**PILOT_CONFIG, "enabled": True}, key, ledger, transport=sender,
                                 study_attempt_id=self.attempt, study_plan_sha256=digest(plan))

    def start(self, report):
        _claim(self.folder, self.plan, self.ledger, self.attempt, report)
        self._start_digest = study._hash_file(self.folder / "start.json")
        self._started = True

    def _check_sources(self):
        marker = reject_symlinks(self.folder / "start.json")
        if (study._hash_file(marker) != self._start_digest
                or digest(study._read_json(self.folder / "plan.json")) != digest(self.plan)
                or _sender_sources() != self.plan["sender_sources"]
                or rehearsal._source_hashes() != self.plan["program_sha256"]
                or batch.provenance()["source_sha256"] != self.plan["provenance"]["source_sha256"]):
            raise ValueError("Start marker, plan or executable sources changed")

    def exchange(self, message):
        if not self._started or self.audit.complete:
            raise ValueError("No open pilot")
        self._started = False
        if message["kind"] == "record":
            self._confirm(message["index"])
            result = {"accepted": True}
        else:
            result = self._request(message)
        self._started = True
        return result

    def _request(self, message):
        self._check_sources()
        messages = message["messages"]
        if (len(self._pending) >= 12 or digest(messages[:3]) != self.opening_messages[self._position]
                or (not self._pending and len(messages) != 3)):
            raise ValueError("Unexpected pilot request for this position")
        try:
            reply = self.model.respond(messages, message["tools"])
        except ReceivedResponseError as error:
            _publish(self.folder, "interrupted-response.json", error.usage)
            raise
        usage = reply.usage
        number = usage["study_request_index"]
        _publish(self.folder, f"receipt-{number:04}.json", usage)
        self._receipts.append(digest(usage))
        try:
            _check_response(usage, self.ledger.snapshot()["reservations"][usage["reservation_id"]])
            if usage["response_id"] in self._responses:
                raise ValueError("Duplicate response")
        except (ValueError, KeyError, TypeError, ArithmeticError):
            raise ReceivedResponseError(usage) from None
        self._responses.add(usage["response_id"])
        self._pending.append((digest(messages), digest(usage)))
        return {"reply": asdict(reply)}

    def _confirm(self, index):
        path = reject_symlinks(self.folder / "worker/campaign")
        records = batch.load_results(path)
        if (index != self._position + 1 or len(records) != index
                or [digest(row) for row in records[:-1]] != self._history):
            raise ValueError("Unexpected campaign history")
        record = records[-1]
        submitted = [digest(e["data"]["messages"]) for e in record["events"] if e["type"] == "model_request"]
        received = [digest(e["data"]["usage"]) for e in record["events"] if e["type"] == "model_response"]
        if list(zip(submitted, received, strict=True)) != self._pending:
            raise ValueError("Worker records differ from the actual requests")
        manifest = study._read_json(path / batch.MANIFEST_FILE)
        case = next(c for c in self.plan["cases"] if c["case_id"] == self._order[self._position]["case_id"])
        study._check_report_record(record, case, manifest["fixture_seed"])
        total = self.audit.check(record, self.ledger.snapshot())
        self._pending.clear()
        self._history.append(digest(record))
        self._position = index
        print(json.dumps({"confirmed_runs": index, "confirmed_requests": total}), file=sys.stderr, flush=True)

    def verify_complete(self, campaign):
        self._check_sources()
        for index, expected in enumerate(self._receipts, 1):
            if digest(study._read_json(self.folder / f"receipt-{index:04}.json")) != expected:
                raise ValueError("Archived API receipt changed")
        if not self.audit.complete or [digest(row) for row in batch.load_results(campaign)] != self._history:
            raise ValueError("Pilot incomplete or changed")


def _opening_messages(directory, plan):
    rows = batch.load_results(directory / "worker/campaign")
    result = [digest(next(e["data"]["messages"] for e in row["events"] if e["type"] == "model_request"))
              for row in rows]
    if len(result) != plan["planned_runs"]:
        raise ValueError("Expected one rehearsed opening per position")
    return result


def execute(directory, receipt, expected):
    folder = reject_symlinks(WORKSPACE / ATTEMPT)
    plan, claim = _plan(directory, receipt)
    if (digest(plan) != expected or folder.exists() or expected != DEV_PLAN_SHA256
            or rehearsal.check_history(WORKSPACE) != claim["ledger_sha256"]):
        raise ValueError("Plan mismatch, changed ledger or consumed pilot")
    ledger = local_ledger(WORKSPACE, WORKSPACE / LEDGER, request_limit_eur=claim["cost"]["per_request_estimate_eur"])
    openings = _opening_messages(directory, plan)
    key = _key()
    # Do not recreate, move or remove even an incomplete attempt. The name
    # remains fixed across code revisions, changes in price and plan digests.
    folder.mkdir(mode=0o700)
    _sync_directory(folder.parent)
    _publish(folder, "plan.json", plan)
    sender = PilotSender(folder / "transport")
    series = Series(folder, plan, ledger, openings, sender, key)
    _publish(folder, "access.json", sender.probe(key))
    observed = isolation.run_probe(pilot_dir=folder, before_start=series.start, exchange=series.exchange)
    _validate_start(plan, observed)
    _publish(folder, "worker.json", observed)
    campaign = folder / "worker/campaign"
    series.verify_complete(campaign)
    evidence = study.link_campaigns(plan, [campaign])
    _publish(folder, "evidence.json", evidence)
    report = study.study_report(plan, evidence, [campaign])
    _publish(folder, "report.json", report)
    balance = ledger.snapshot()
    spent = euros(balance["accounted_eur"]) - euros(claim["cost"]["declared_already_spent_eur"], allow_zero=True)
    if (not report["analysis_matches_plan"] or report["engineering_only"] or not 0 < spent <= PILOT_CAP_EUR
            or sender.requests != len(balance["reservations"]) - claim["ledger_entries"]):
        raise ValueError("Unexpected final pilot report or balance")
    result = {"plan_sha256": expected, "attempt_id": series.attempt, "recorded_runs": report["recorded_runs"],
              "model_api_requests": sender.requests, "local_estimate_eur": str(spent), "invoice_verified": False,
              "report_sha256": digest(report), "ledger_sha256": study._hash_file(ledger.path)}
    _publish(folder, "completed.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="Verified offline rehearsal")
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--execute-paid-dev", metavar="ACTIVE_PLAN_SHA256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.execute_paid_dev:
            result = execute(args.directory, args.receipt_sha256, args.execute_paid_dev)
        else:
            plan, _ = _plan(args.directory, args.receipt_sha256)
            result = {"active_plan_sha256": digest(plan), "matches_frozen_dev_plan": digest(plan) == DEV_PLAN_SHA256,
                      "model_api_requests": 0}
    except (ValueError, ModelError, RuntimeError, KeyError, OSError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"DEV pilot stopped ({type(error).__name__}). Preserve the attempt and reconcile.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
