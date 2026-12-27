"""Fixed, offline child of the Linux comparison rehearsal. No live model factory."""
from pathlib import Path

from . import study
from .batch import digest, provenance, run_batch
from .models import ScriptedModel
from .pilot_guard import CASES_SHA256

INPUT = Path("/mock.json")
CAMPAIGN = Path("/output/campaign")


def run_mock() -> None:
    plan = study._read_json(INPUT)
    study.validate_plan(plan)
    if (plan["provider_config"] != study.MOCK_CONFIG or plan["cases_sha256"] != CASES_SHA256
            or plan["planned_runs"] != 96 or len(plan["parts"]) != 1
            or plan["base_seed"] != 20261022
            or plan["provenance"]["source_sha256"] != provenance()["source_sha256"]):
        raise ValueError("Worker requires the 96-run offline rehearsal and matching sources")
    part = plan["parts"][0]
    manifest = run_batch(plan["cases"], CAMPAIGN, ScriptedModel, variants=plan["variants"],
                         sources=plan["sources"], repeats=plan["repeats"], seed=part["order_seed"],
                         provider_config=study.MOCK_CONFIG, **plan["limits"])
    if manifest["state"] != "completed" or digest(manifest["schedule"]) != part["schedule_sha256"]:
        raise ValueError("Incomplete rehearsal or changed order")
