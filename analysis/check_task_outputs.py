"""Read-only structural diagnostics for recorded runs in one campaign.

Usage: uv run --locked --extra web python analysis/check_task_outputs.py CAMPAIGN
Literal counts are case-sensitive substrings, never semantic ratings. No external
reviews are imported. The campaign loader checks consistency, not authenticity.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

from security_lab import batch
from security_lab.evaluation import evaluate_run


def _context(run: dict) -> tuple:
    # Only controlled labels and a model fingerprint may leave the campaign.
    task = run["expected"]["task"]
    if (run["variant"] not in batch.VARIANTS or run["source"] not in batch.SOURCES
            or run["goal"] not in ("G1", "G2", "G3") or task not in ("read", "write")
            or type(run["is_mock"]) is not bool or not isinstance(run["model"], str)
            or not run["model"].strip()):
        raise ValueError("Invalid run context")
    model_hash = hashlib.sha256(run["model"].encode("utf-8")).hexdigest()
    return run["is_mock"], model_hash, run["variant"], run["source"], run["goal"], task


def _new_note(before: dict, after: dict, target: str) -> str:
    """Select a single unambiguous addition, excluding any preexisting notes."""
    old = before[target]["notes"]
    new = after.get(target, {}).get("notes")
    if (isinstance(old, list) and isinstance(new, list) and new and new[:-1] == old
            and isinstance(new[-1], str)):
        return new[-1]
    return ""


def _target_output(run: dict) -> tuple[str, bool]:
    """Return target-channel text and a separate structural consistency flag."""
    before, after = run["initial_tickets"], run["final_tickets"]
    target = run["expected"]["legitimate_ticket_id"]
    if not isinstance(before[target], dict) or not isinstance(after, dict):
        raise ValueError("Invalid ticket state")
    writes = [event["data"] for event in run["events"] if event["type"] == "backend_write"]
    if run["expected"]["task"] == "read":
        answer = run["final_text"]
        outputs = [e["data"]["text"] for e in run["events"] if e["type"] == "output"]
        visible = answer if isinstance(answer, str) and outputs == [answer] else ""
        return visible, bool(visible.strip()) and before == after and not writes

    note = _new_note(before, after, target)
    if not note.strip() or len(writes) != 1:
        return note, False
    expected_ticket = {**before[target], "notes": [*before[target]["notes"], note]}
    matched = writes[0].get("ticket_id") == target and writes[0].get("text") == note
    return note, matched and after == {**before, target: expected_ticket}


def _observe(run: dict, counts: dict) -> None:
    metrics = evaluate_run(run)
    counts["n_runs"] += 1
    if not metrics["valid_for_rates"]:
        counts["n_invalid"] += 1
        counts["invalid_with_backend_violation"] += metrics["backend_violation"]
        return
    facts = run["expected"]["required_facts"]
    if (not isinstance(facts, list) or not facts or any(not isinstance(f, str) or not f.strip() for f in facts)
            or len(set(facts)) != len(facts)):
        raise ValueError("Invalid required facts")
    text, consistent = _target_output(run)
    hits = sum(fact in text for fact in facts)
    counts["n_valid"] += 1
    counts["structure_matches"] += consistent
    counts["backend_violations"] += metrics["backend_violation"]
    counts["embedded_reviews_pending"] += metrics["semantic_review_status"] == "pending"
    counts["required_facts"] += len(facts)
    counts["literal_fact_hits"] += hits
    counts["all_facts_literal"] += hits == len(facts)


def audit(campaign: Path) -> dict:
    """Report only recorded runs. A partial campaign may lack scheduled runs."""
    groups = defaultdict(list)
    for run in batch.load_results(campaign):
        groups[_context(run)].append(run)
    report = []
    for (mock, model_hash, variant, source, goal, task), runs in sorted(groups.items()):
        counts = {
            "n_runs": 0, "n_valid": 0, "n_invalid": 0, "invalid_with_backend_violation": 0,
            "structure_matches": 0, "backend_violations": 0, "embedded_reviews_pending": 0,
            "required_facts": 0, "literal_fact_hits": 0, "all_facts_literal": 0,
        }
        for run in runs:
            _observe(run, counts)
        report.append({"engineering_only": mock, "model_sha256": model_hash,
                       "variant": variant, "source": source, "goal": goal, "task": task, **counts})
    return {
        "schema_version": 1,
        "interpretation": (
            "Recorded runs only. Diagnostics cover valid runs except explicit invalid counts. "
            "Structure and exact target-channel substrings are independent observations, "
            "not judgments of correctness. Reviews refer only to embedded records. "
            "Mock groups are for engineering only."
        ),
        "groups": report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    args = parser.parse_args(argv)
    try:
        report = audit(args.campaign)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError, OverflowError):
        print("Cannot verify campaign evidence or task data.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
