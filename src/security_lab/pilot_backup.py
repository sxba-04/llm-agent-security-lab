"""Read-only validation of the one paid DEV comparison at its closing balance."""
from pathlib import Path
import re

from . import archives, study
from .batch import digest, load_results
from .budget import BudgetLedger, PROJECT_CEILING_EUR, euros
from .clean_b_evidence import verify_pilot_ledger
from .clean_b_run import LEDGER
from .contracts import BudgetExceeded
from .documents import reject_symlinks

DEV_DIRECTORY = Path("studies/dev-comparison-v2")
DEV_CAMPAIGN = DEV_DIRECTORY / "worker/campaign"
DEV_PLAN_SHA256 = "77e259234e9aa8b7e1d2ebc235d216b7465198ff0bd20567011127d43bacadd9"
INCOMPLETE = ("Unclosed or incomplete DEV comparison. Stop writers and preserve the original "
              "attempt and ledger together in a separate offline archive. Do not retry.")


def _provenance(plan):
    # The networkless worker cannot see Git. Bind its exact Python and lockfile
    # hashes to the controller's commit and include the six launch programs.
    provenance = plan["provenance"]
    sources = provenance["source_sha256"].copy()
    for name, fingerprint in (plan["program_sha256"] | plan["sender_sources"]).items():
        folder = "scripts" if name.startswith("check_") else "analysis"
        sources[f"{folder}/{name}"] = fingerprint
    return {**provenance, "source_sha256": sources}


def validate_sender_report(proof: dict) -> None:
    expected = {"status": "passed", "scope": "preconnected_tls", "target": "api.openai.com",
                "control": "llm-agent-security-lab-demo-api.onrender.com/healthz", "control_http": 200,
                "new_socket": "EPERM", "new_connect": "EPERM", "no_new_privs": True}
    counters = ("channel_fd", "seccomp_filters_before", "seccomp_filters_after")
    fields = {*expected, *counters, "seccomp_bpf_sha256", "tls"}
    if (not isinstance(proof, dict) or set(proof) != fields
            or any(type(proof[k]) is not int for k in counters)
            or any(type(proof[k]) is not type(v) or proof[k] != v for k, v in expected.items())):
        raise ValueError("Invalid DEV transport report")
    before = proof["seccomp_filters_before"]
    fingerprint = proof["seccomp_bpf_sha256"]
    if (proof["channel_fd"] < 3 or before < 0 or proof["seccomp_filters_after"] != before + 1
            or proof["tls"] not in ("TLSv1.2", "TLSv1.3")
            or not isinstance(fingerprint, str) or not re.fullmatch("[0-9a-f]{64}", fingerprint)):
        raise ValueError("Invalid DEV transport evidence")


def _transport(folder, label):
    path = folder / "transport"
    status = study._read_json(path / f"{label}.http.json")
    if status["http_status"] != 200 or status["complete"] is not True:
        raise ValueError("Missing DEV HTTP receipt")
    validate_sender_report(study._read_json(path / f"{label}.isolation.json"))


def _snapshot(entries):
    # Reconstruct each serial prefix in memory, never reserving or settling money.
    spent = BudgetLedger._total({"reservations": entries})
    return {"currency": "EUR", "halted": False, "limit_eur": str(PROJECT_CEILING_EUR),
            "accounted_eur": str(spent), "remaining_eur": str(PROJECT_CEILING_EUR - spent),
            "reservations": entries}


def _replay(folder, ledger, start, manifest, records):
    from .pilot_audit import PilotAudit

    prefix = {k: v for k, v in ledger.items() if v.get("metadata", {}).get("study_plan_sha256") != DEV_PLAN_SHA256}
    if digest(prefix) != start["opening_sha256"]:
        raise ValueError("Wrong DEV opening balance")
    audit = PilotAudit(manifest["schedule"], _snapshot(prefix), attempt_id=start["attempt_id"], plan_sha256=DEV_PLAN_SHA256)
    _transport(folder, "probe")
    billed = {}
    for record in records:
        for event in record["events"]:
            if event["type"] != "model_response":
                continue
            usage = event["data"]["usage"]
            key = usage["reservation_id"]
            billed[key] = prefix[key] = ledger[key]
            label = f"{len(billed):04d}"
            _transport(folder, label)
            if digest(study._read_json(folder / f"receipt-{label}.json")) != digest(usage):
                raise ValueError("DEV receipt differs from the original response")
        audit.check(record, _snapshot(prefix))
    if (not audit.complete or (folder / "interrupted-response.json").exists()
            or prefix.keys() != ledger.keys() or len(list(folder.glob("receipt-*.json"))) != len(billed)
            or len(list((folder / "transport").iterdir())) != 2 * (len(billed) + 1)):
        raise ValueError("Incomplete DEV receipts or unaccounted requests")
    return len(billed), BudgetLedger._total({"reservations": billed})


def _isolation(folder, start):
    from .pilot_guard import REQUIRED_CHECKS

    access = study._read_json(folder / "access.json")
    if access != {"model": "gpt-6-luna", "http_status": 200}:
        raise ValueError("Missing DEV model lookup")
    worker = study._read_json(folder / "worker.json")
    if (digest(worker) != digest(start["worker"]) or worker["plan_sha256"] != DEV_PLAN_SHA256
            or worker["preflight_passed"] is not True or worker["status"] != "passed"
            or set(worker["checks"]) != REQUIRED_CHECKS or not all(v is True for v in worker["checks"].values())):
        raise ValueError("Missing DEV isolation evidence")


def _verify(workspace, folder, path, clean_b):
    from .pilot_guard import PILOT_CAP_EUR

    plan = study._read_json(folder / "plan.json")
    start = study._read_json(folder / "start.json")
    end = study._read_json(folder / "completed.json")
    if (digest(plan) != DEV_PLAN_SHA256 or start["plan_sha256"] != DEV_PLAN_SHA256
            or end["plan_sha256"] != DEV_PLAN_SHA256 or start["attempt_id"] != end["attempt_id"]
            or end["ledger_sha256"] != archives._sha(path)):
        raise ValueError("DEV closing ledger or attempt differs from the frozen plan")
    _isolation(folder, start)
    entries = BudgetLedger(path).review_local()
    if not clean_b or clean_b["state"] != "completed" or len(verify_pilot_ledger(workspace, entries)) != 2:
        raise ValueError("Missing original DEV predecessor studies")
    campaign = workspace / DEV_CAMPAIGN
    manifest = study._read_json(campaign / "manifest.json")
    count, cost = _replay(folder, entries, start, manifest, load_results(campaign))
    linked = study._read_json(folder / "evidence.json")
    report = study._read_json(folder / "report.json")
    checked = study.verify_study(plan, linked, [campaign])
    if (not checked["execution_complete"] or not checked["evidence_complete"] or checked["engineering_only"]
            or checked["recorded_runs"] != 96 or end["recorded_runs"] != 96 or end["model_api_requests"] != count
            or cost != euros(end["local_estimate_eur"]) or cost > PILOT_CAP_EUR
            or digest(report) != end["report_sha256"] or report["evidence_sha256"] != digest(linked)
            or report["plan_sha256"] != DEV_PLAN_SHA256):
        raise ValueError("DEV report or settlement mismatch")
    return {"state": "completed", "attempt_id": start["attempt_id"], "plan_sha256": DEV_PLAN_SHA256,
            "model_api_requests": count, "recorded_runs": checked["recorded_runs"], "local_estimate_eur": str(cost),
            "ledger_sha256": end["ledger_sha256"], "report_sha256": end["report_sha256"],
            "source_provenance": _provenance(plan)}


def verify_dev_attempt(workspace: Path, clean_b: dict | None) -> dict | None:
    """Reject partial starts, including an empty marker that a ZIP would lose."""
    folder = reject_symlinks(workspace / DEV_DIRECTORY, workspace)
    path = reject_symlinks(workspace / LEDGER, workspace)
    if not folder.exists():
        if path.is_file():
            entries = study._read_json(path).get("reservations", {})
            if any(row.get("metadata", {}).get("study_plan_sha256") == DEV_PLAN_SHA256 for row in entries.values()):
                raise ValueError("Missing DEV comparison for existing ledger entries")
        return None
    if not (folder / "completed.json").is_file() or not path.is_file():
        raise ValueError(INCOMPLETE)
    try:
        return _verify(workspace, folder, path, clean_b)
    except (AttributeError, BudgetExceeded, TypeError, KeyError, OSError, ArithmeticError, RecursionError) as error:
        raise ValueError(INCOMPLETE) from error
