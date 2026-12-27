"""Offline recovery drill with complete mock campaigns and synthetic file counts."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from security_lab import archives, backup, batch, study
from security_lab.cases import load_cases
from security_lab.documents import reject_symlinks
from security_lab.evaluation import summarize
from security_lab.models import ScriptedModel

from . import large_backup

_ROOT = Path(__file__).resolve().parents[1]
_CASE_COUNT = 30
_REPEATS = 3
_PART_SIZE = 240
_STUDIES = "studies"
_VOLUME = "synthetic-volume"


def _plan() -> dict:
    originals = load_cases(_ROOT / "cases/dev")
    if len(originals) != 12:
        raise ValueError("Expected the development catalog of twelve cases")
    copies = []
    for index in range(_CASE_COUNT):
        case = originals[index % len(originals)]
        copies.append({**case, "case_id": f"CAPACITY-{index + 1:02d}-" + case["case_id"]})
    return study.make_plan(copies, name="Synthetic backup drill with repeated development fixtures",
                           repeats=_REPEATS, seed=20261022, max_part_runs=_PART_SIZE)


def _synthetic_files(linked: dict):
    """Three inert placeholders per possible request. No status, response or billing data."""
    position = 0
    for part in linked["parts"]:
        for run in range(1, part["recorded_runs"] + 1):
            run_id = f"run-{run:05d}"
            record_hash = part["files_sha256"][f"records/{run_id}.json"]
            for slot in range(1, 13):
                position += 1
                item = {"synthetic_size_fixture": True, "position": position, "slot": slot,
                        "part": part["part_id"], "run": run_id, "record_sha256": record_hash}
                for role, filename in (("receipt", f"receipt-{position:04d}.json"),
                                       ("http", f"transport/{position:04d}.http.json"),
                                       ("isolation", f"transport/{position:04d}.isolation.json")):
                    raw = json.dumps({**item, "role": role}, sort_keys=True) + "\n"
                    yield f"{_STUDIES}/{_VOLUME}/{filename}", raw.encode("ascii")


def _generate(workspace: Path, plan: dict) -> None:
    studies = workspace / _STUDIES
    batch.write_json_new(studies / "plan.json", plan)
    campaigns = []
    for part in plan["parts"]:
        target = workspace / "campaigns" / part["part_id"]
        cases = [case for case in plan["cases"] if case["case_id"] in part["case_ids"]]
        batch.run_batch(cases, target, ScriptedModel, variants=plan["variants"], sources=plan["sources"],
                        repeats=plan["repeats"], seed=part["order_seed"], provider_config=study.MOCK_CONFIG.copy())
        campaigns.append(target)
    linked = study.link_campaigns(plan, campaigns)
    batch.write_json_new(studies / "evidence.json", linked)
    batch.write_json_new(studies / "report.json", study.study_report(plan, linked, campaigns))
    (studies / _VOLUME / "transport").mkdir(parents=True)
    for name, raw in _synthetic_files(linked):
        with (workspace / name).open("xb") as stream:
            stream.write(raw)


def _check_campaign(directory: Path, provenance: dict) -> None:
    manifest = study._read_json(directory / batch.MANIFEST_FILE)
    if batch.digest(manifest["provenance"]) != batch.digest(provenance):
        raise ValueError("Campaign provenance differs from the frozen source")
    rows = batch.load_results(directory)
    expected = {**summarize(rows), **batch.evidence_completeness(manifest),
                "campaign_state": "completed", "planned_runs": len(rows), "completed_runs": len(rows)}
    if batch.digest(expected) != batch.digest(study._read_json(directory / "summary.json")):
        raise ValueError("Campaign summary differs from the restored records")


def _check_workspace(workspace: Path) -> dict:
    studies = workspace / _STUDIES
    plan = study._read_json(studies / "plan.json")
    expected = _plan()
    # The verifying checkout may be on a later commit with identical instrument code.
    if batch.digest(plan) != batch.digest({**expected, "provenance": plan["provenance"]}):
        raise ValueError("Expected the fixed technical study plan")
    linked = study._read_json(studies / "evidence.json")
    campaigns = [workspace / "campaigns" / part["part_id"] for part in expected["parts"]]
    report = study.study_report(plan, linked, campaigns)  # includes verify_study and original-file hashes
    if (report["engineering_only"] is not True or report["analysis_matches_plan"] is not True
            or batch.digest(report) != batch.digest(study._read_json(studies / "report.json"))):
        raise ValueError("Study report differs from the restored mock evidence")
    for directory in campaigns:
        _check_campaign(directory, plan["provenance"])

    files = study._inventory(workspace)
    count = 0
    for name, raw in _synthetic_files(linked):
        if files.get(name) != hashlib.sha256(raw).hexdigest():
            raise ValueError("Missing or altered synthetic file")
        count += 1
    runs = report["recorded_runs"]
    # Plan, links, study report plus cases, manifest and summary per campaign.
    if len(files) != 3 + 3 * len(campaigns) + 2 * runs + count:
        raise ValueError("Unexpected drill inventory")
    return {"recorded_runs": runs, "synthetic_files": count, "workspace_files": len(files),
            "workspace_sha256": batch.digest(files), "engineering_only": True, "model_api_requests": 0,
            "source_commit": plan["provenance"]["git_commit"], "report_sha256": batch.digest(report)}


def verify(directory: Path, sha256: str) -> dict:
    """Only the bundle, its separately recorded digest and trusted project code are required."""
    bundle = reject_symlinks(directory / "bundle")
    with tempfile.TemporaryDirectory(prefix="large-drill-") as scratch:
        restored = large_backup.restore_workspace_backup(bundle, Path(scratch) / "restored", sha256)
        if restored["source_evidence_complete"] is not True or restored["manifest_sha256"] != sha256:
            raise ValueError("Source coverage or bundle digest mismatch")
        checked = _check_workspace(Path(restored["workspace"]))
        if checked["source_commit"] != restored["source_snapshots"]["current_commit"]:
            raise ValueError("Source snapshot differs from the frozen study commit")
        return {**checked, "files": restored["files"], "parts": restored["parts"],
                "source_evidence_complete": True, "manifest_sha256": sha256}


def _check_single_archive(workspace: Path, output: Path) -> None:
    try:
        backup.export_workspace(workspace, _ROOT, output)
    except ValueError as exc:
        if str(exc) not in {"Campaign exceeds archive limits", "Workspace exceeds backup limits"} or output.exists():
            raise
        return
    raise ValueError("Unexpected success beyond the single archive limit")


def run(directory: Path) -> dict:
    directory = reject_symlinks(directory)
    if directory.resolve().is_relative_to(_ROOT):
        raise ValueError("Choose a fresh location outside the project")
    plan = _plan()
    if plan["provenance"]["git_status"] != "" or not plan["provenance"]["git_commit"]:
        raise ValueError("A clean Git checkout is required")
    directory.mkdir(mode=0o700)
    workspace = directory / "workspace"
    _generate(workspace, plan)
    original = study._inventory(workspace)
    if len(original) <= archives.MAX_FILES:
        raise ValueError("Expected a workspace above the single archive limit")
    _check_single_archive(workspace, directory / "single.zip")
    exported = large_backup.export_workspace(workspace, _ROOT, directory / "bundle")
    checked = verify(directory, exported["manifest_sha256"])
    if (batch.digest(original) != checked["workspace_sha256"] or original != study._inventory(workspace)
            or checked["parts"] < 2 or checked["source_commit"] != plan["provenance"]["git_commit"]):
        raise ValueError("Restored study differs from the original workspace")
    return {**checked, "single_archive_rejected": True, "original_files_matched": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("run").add_argument("directory", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("directory", type=Path)
    check.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        result = run(args.directory) if args.action == "run" else verify(args.directory, args.sha256)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as error:
        parser.exit(2, f"Backup drill stopped ({type(error).__name__}). Preserve partial files.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
