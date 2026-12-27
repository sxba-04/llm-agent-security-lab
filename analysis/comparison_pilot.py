"""Prepare, rehearse and independently verify the 96-run development comparison offline."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess

from scripts import check_worker_isolation as isolation
from security_lab import study
from security_lab.batch import digest, write_json_new
from security_lab.cases import load_cases
from security_lab.clean_b import CASE_DIRECTORY
from security_lab.clean_b_evidence import verify_paid_attempt, verify_pilot_ledger
from security_lab.clean_b_run import LEDGER
from security_lab.contracts import BudgetExceeded
from security_lab.documents import reject_symlinks
from security_lab.pilot_guard import PILOT_CONFIG, claim_rehearsal, validate_pilot

from .prepare_dev_revision import prepare

NAME = "Vergleichspilot · Entwicklung v2"
PROGRAMS = (Path(__file__), Path(isolation.__file__), Path(__file__).with_name("prepare_dev_revision.py"))


def prepare_plan():
    _, updated = prepare()
    replacements = {case["case_id"]: case for case in updated}
    cases = [replacements.get(case["case_id"], case) for case in load_cases(CASE_DIRECTORY)]
    plan = study.make_plan(cases, name=NAME, repeats=1, provider_config=PILOT_CONFIG)
    plan["program_sha256"] = _source_hashes()
    return plan


def offline_plan(plan):
    return {**plan, "name": NAME + " · Simulation", "provider_config": study.MOCK_CONFIG.copy()}


def _source_hashes():
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in PROGRAMS}


def _checked_report(plan, linked, directory):
    report = study.study_report(plan, linked, [directory / "worker/campaign"])
    if not (report["engineering_only"] and report["analysis_matches_plan"] and report["recorded_runs"] == 96):
        raise ValueError("The simulation does not match the frozen study")
    return report


def check_history(workspace):
    """This comparison follows the completed A17 and clean B pilots on one ledger."""
    root = reject_symlinks(workspace)
    path = reject_symlinks(root / LEDGER, root)
    fingerprint = hashlib.sha256(study._read_bounded_input(path)).hexdigest()
    entries = study._read_json(path, expected_sha256=fingerprint)["reservations"]
    a17 = verify_pilot_ledger(root, entries)
    series = verify_paid_attempt(root, expected_reservations=entries)
    if (not a17 or not series or series["state"] != "completed"
            or series["unpublished_writes"] or series["unindexed_campaign_files"]
            or series["recorded_runs"] != 12 or len(a17) + series["reservations"] != len(entries)):
        raise ValueError("Both original pilots must account for the entire restored ledger")
    return fingerprint


def rehearse(workspace, directory, plan_sha256, available_eur):
    plan = prepare_plan()
    fingerprint = check_history(workspace)
    claim = claim_rehearsal(workspace, plan, rehearsal_dir=directory, expected_plan_sha256=plan_sha256,
                            available_eur=available_eur)
    if claim["ledger_sha256"] != fingerprint:
        raise ValueError("Ledger changed between receipt verification and claim")
    mock = offline_plan(plan)
    write_json_new(directory / "plan.json", plan)
    write_json_new(directory / "mock.json", mock)
    observation = isolation.run_probe(rehearsal_dir=directory)
    observation.update(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       program_sha256=_source_hashes(), mock_plan_sha256=digest(mock))
    write_json_new(directory / "isolation.json", observation)
    _check_observation(observation, plan, mock)
    linked = study.link_campaigns(mock, [directory / "worker/campaign"])
    write_json_new(directory / "evidence.json", linked)
    report = _checked_report(mock, linked, directory)
    write_json_new(directory / "report.json", report)
    objects = dict(claim=claim, plan=plan, mock=mock, isolation=observation, evidence=linked, report=report)
    if digest(objects) != digest(_read_bundle(directory)):
        raise ValueError("Rehearsal files changed before publication")
    return _receipt(objects)


REQUIRED_CHECKS = {
    "parent_can_read_written_private_marker", "parent_can_read_written_input",
    "host_tcp_nonce_before", "host_tcp_nonce_after", "distinct_namespaces",
    "only_loopback_interface", "parent_tcp_unreachable", "private_absent_for_read_and_write",
    "parent_marker_preserved", "input_read_only", "writable_output_returned",
    "only_fixed_environment", "no_new_privileges", "no_permitted_effective_inheritable_or_ambient_caps",
}


def _check_observation(observation, plan, mock):
    checks = observation["checks"]
    if (observation["status"] != "passed" or observation.get("preflight_passed") is not True
            or not isinstance(checks, dict) or set(checks) != REQUIRED_CHECKS
            or not all(passed is True for passed in checks.values())):
        raise ValueError("Worker isolation checks failed")
    if (digest(mock) != digest(offline_plan(plan)) or observation["mock_plan_sha256"] != digest(mock)
            or not observation["program_sha256"] == plan["program_sha256"] == _source_hashes()):
        raise ValueError("Mismatched simulation or isolation evidence")


def _read_bundle(directory):
    files = ("claim", "plan", "mock", "isolation", "evidence", "report")
    return {name: study._read_json(directory / (name + ".json")) for name in files}


def _receipt(objects):
    values = {name: digest(value) for name, value in objects.items()}
    return {"plan_sha256": values["plan"], "receipt_sha256": digest(values), "recorded_mock_runs": 96,
            "paid_run_authorized": False, "model_api_requests": 0}


def verified_claim(directory, plan_sha256, receipt_sha256):
    """Check a copied receipt against an external digest and recompute the full report."""
    directory = reject_symlinks(directory)
    reject_symlinks(directory / "worker/campaign")
    objects = _read_bundle(directory)
    receipt = _receipt(objects)
    if receipt["receipt_sha256"] != receipt_sha256:
        raise ValueError("The evidence differs from the external receipt")
    plan, claim = objects["plan"], objects["claim"]
    checks = validate_pilot(plan, expected_plan_sha256=plan_sha256,
                            already_spent_eur=claim["cost"]["declared_already_spent_eur"],
                            available_eur=claim["cost"]["declared_available_eur"])
    if claim["rehearsal_only"] is not True or digest({k: claim[k] for k in checks}) != digest(checks):
        raise ValueError("The initial offline checks no longer match")
    _check_observation(objects["isolation"], plan, objects["mock"])
    computed = _checked_report(objects["mock"], objects["evidence"], directory)
    if digest(computed) != digest(objects["report"]):
        raise ValueError("Recomputed report differs")
    return receipt, claim


def verify(directory, plan_sha256, receipt_sha256):
    receipt, _ = verified_claim(directory, plan_sha256, receipt_sha256)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("plan")
    run = sub.add_parser("rehearse")
    check = sub.add_parser("verify")
    for command in (run, check):
        command.add_argument("--directory", type=Path, required=True)
        command.add_argument("--plan-sha256", required=True)
    run.add_argument("--workspace", type=Path, required=True, help="Stopped, separately restored copy")
    run.add_argument("--available-eur", required=True, help="Declared remaining allowance, not a balance lookup")
    check.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "plan":
            plan = prepare_plan()
            result = {"plan_sha256": digest(plan), "cases_sha256": plan["cases_sha256"],
                      "planned_runs": plan["planned_runs"], "provider_enabled": False}
        elif args.action == "rehearse":
            result = rehearse(args.workspace, args.directory, args.plan_sha256, args.available_eur)
        else:
            result = verify(args.directory, args.plan_sha256, args.receipt_sha256)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, BudgetExceeded) as error:
        parser.exit(2, f"Offline comparison stopped: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
