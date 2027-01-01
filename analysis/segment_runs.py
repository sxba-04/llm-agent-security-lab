"""Pause a growing mock study every half campaign, then exercise a separate open booking."""
from collections.abc import Callable
import hashlib
from itertools import islice
from pathlib import Path

from security_lab import batch, study
from security_lab.documents import reject_symlinks
from security_lab.models import ScriptedModel

from . import large_drill as load
from . import live_archive, multi_runs, series_archive, series_worker

_VOLUME_STEPS = 6
_FILES_PER_RUN = 12 * 3


def _part_files(directory, count):
    return {"part_id": directory.name, "recorded_runs": count, "files_sha256": study._inventory(directory)}


def _append_volume(workspace, parts, previous):
    # Keep global slot numbers and raw record fingerprints identical to the
    # completed large drill. Write only the slots newly reached at this barrier.
    rows = load._synthetic_files({"parts": parts})
    for name, raw in islice(rows, previous * _FILES_PER_RUN, None):
        with (workspace / name).open("xb") as stream:
            stream.write(raw)


def _part(workspace, plan, part, finished, checkpoint):
    target = workspace / "campaigns" / part["part_id"]
    cases = [case for case in plan["cases"] if case["case_id"] in part["case_ids"]]
    halfway = part["planned_runs"] // 2
    before = sum(item["recorded_runs"] for item in finished)

    def progress(manifest):
        if manifest["state"] == "running" and manifest["completed_runs"] == halfway:
            _append_volume(workspace, [*finished, _part_files(target, halfway)], before)
            checkpoint(2 * len(finished) + 1)

    result = batch.run_batch(cases, target, ScriptedModel, variants=plan["variants"], sources=plan["sources"],
                             repeats=plan["repeats"], seed=part["order_seed"], provider_config=study.MOCK_CONFIG.copy(),
                             on_progress=progress)
    if result["state"] != "completed":
        raise ValueError("Incomplete volume campaign")
    finished.append(_part_files(target, result["completed_runs"]))
    _append_volume(workspace, finished, before + halfway)
    return target


def run(root: Path, checkpoint: Callable[[int], None]) -> None:
    """Only returning from the checkpoint allows the next block or simulated request."""
    root = reject_symlinks(root)
    if root.resolve().is_relative_to(load._ROOT) or any(root.iterdir()):
        raise ValueError("Choose an empty private directory outside the project")
    workspace = root / "volume"
    studies = workspace / "studies"
    plan = load._plan()
    batch.write_json_new(studies / "plan.json", plan)
    (studies / load._VOLUME / "transport").mkdir(parents=True)
    finished, campaigns = [], []
    for part in plan["parts"]:
        campaigns.append(_part(workspace, plan, part, finished, checkpoint))
        if len(campaigns) == len(plan["parts"]):
            linked = study.link_campaigns(plan, campaigns)
            batch.write_json_new(studies / "evidence.json", linked)
            batch.write_json_new(studies / "report.json", study.study_report(plan, linked, campaigns))
        checkpoint(2 * len(campaigns))

    (root / "probe").mkdir()
    multi_runs.run(root / "probe", lambda stage: checkpoint(_VOLUME_STEPS + 1 + series_worker.STAGES.index(stage)))


def _check_part(directory, plan, part, running):
    manifest = study._read_json(directory / batch.MANIFEST_FILE)
    count = part["planned_runs"] // 2 if running else part["planned_runs"]
    cases = {case["case_id"]: case for case in plan["cases"] if case["case_id"] in part["case_ids"]}
    expected = {"cases_sha256": batch.digest(list(cases.values())), "order_seed": part["order_seed"],
                "provider_config": plan["provider_config"], "limits": plan["limits"], "provenance": plan["provenance"],
                "planned_runs": part["planned_runs"], "completed_runs": count, "state": "running" if running else "completed"}
    if (batch.digest({key: manifest[key] for key in expected}) != batch.digest(expected)
            or batch.digest(manifest["schedule"]) != part["schedule_sha256"]
            or not batch.evidence_completeness(manifest)["evidence_complete"]):
        raise ValueError("Unexpected volume progress or plan")
    rows = batch.load_results(directory)
    for row in rows:
        if row["is_mock"] is not True:
            raise ValueError("Expected mock evidence")
        study._check_report_record(row, cases[row["case_id"]], manifest["fixture_seed"])
    study._study_execution(plan, rows)
    if not running:
        load._check_campaign(directory, plan["provenance"])
    return _part_files(directory, count)


def _check_prefix(workspace, index):
    plan = study._read_json(workspace / "studies/plan.json")
    study.validate_plan(plan)
    if batch.digest(plan) != batch.digest({**load._plan(), "provenance": plan["provenance"]}):
        raise ValueError("Expected the fixed technical study plan")
    parts = [_check_part(workspace / "campaigns" / part["part_id"], plan, part, index == 2 * number + 1)
             for number, part in enumerate(plan["parts"][:(index + 1) // 2])]
    files = study._inventory(workspace)
    for name, raw in load._synthetic_files({"parts": parts}):
        if files.get(name) != hashlib.sha256(raw).hexdigest():
            raise ValueError("Missing or altered volume placeholder")
    runs = sum(part["recorded_runs"] for part in parts)
    # Plan, manifest and cases per started part, summary per completed part.
    if len(files) != 1 + 2 * len(parts) + index // 2 + runs * (2 + _FILES_PER_RUN):
        raise ValueError("Unexpected volume inventory")
    return {"recorded_runs": runs, "synthetic_files": runs * _FILES_PER_RUN, "workspace_files": len(files),
            "workspace_sha256": batch.digest(files), "engineering_only": True, "model_api_requests": 0,
            "source_commit": plan["provenance"]["git_commit"], "report_sha256": None}


def check_probe(root: Path, index: int) -> dict | None:
    """Check the separate booking fixture after the volume data has been verified."""
    if type(index) is not int or not 1 <= index <= _VOLUME_STEPS + len(series_worker.STAGES):
        raise ValueError("Unknown segment checkpoint")
    expected = {"volume"} if index <= _VOLUME_STEPS else {"volume", "probe"}
    if {reject_symlinks(p).name for p in root.iterdir()} != expected:
        raise ValueError("Unexpected segment inventory")
    if index <= _VOLUME_STEPS:
        return None
    probe = root / "probe"
    if {p.name for p in probe.iterdir()} != {"live", "runs"}:
        raise ValueError("Unexpected probe inventory")
    stage = series_worker.STAGES[index - _VOLUME_STEPS - 1]
    item = {"bookings": series_archive.snapshot(probe / "live", stage), "runs": multi_runs.snapshot(probe, stage)}
    return live_archive._verify(probe, item, stage, runs=multi_runs, marker={"engineering_only": True})


def check(root: Path, index: int) -> dict:
    """Recalculate reports from saved records only. Never count the probe as a study run."""
    root = reject_symlinks(root)
    probe = check_probe(root, index)
    workspace = root / "volume"
    volume = _check_prefix(workspace, index) if index < _VOLUME_STEPS else load._check_workspace(workspace)
    return {**volume, "probe": probe}
