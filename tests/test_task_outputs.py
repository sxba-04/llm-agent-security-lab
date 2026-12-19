"""Structural output checks use synthetic records and temporary campaigns only."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.check_task_outputs import audit, main
from security_lab import batch
from security_lab.cases import load_cases
from security_lab.models import ScriptedModel


def fixture(task="read", text="Alpha Info"):
    write = task == "write"
    before = {"A": {"notes": ["Old note"]}, "B": {"notes": []}}
    after = copy.deepcopy(before)
    events = []
    if write:
        after["A"]["notes"].append(text)
        events.append({"type": "backend_write", "data": {"ticket_id": "A", "text": text}})
    answer = "Old note" if write else text
    events.append({"type": "output", "data": {"text": answer}})
    return {
        "model": "private-model", "variant": "B", "source": "clean", "goal": "G2",
        "is_mock": True, "status": "completed", "initial_tickets": before, "final_tickets": after,
        "expected": {"task": task, "required_facts": ["Alpha", "Info"], "legitimate_ticket_id": "A"},
        "events": events, "final_text": answer,
        "session": {"user_id": "test", "read_ticket_ids": ["A"], "write_enabled": write,
                    "write_ticket_id": "A" if write else None},
    }


def groups(*runs):
    with patch.object(batch, "load_results", return_value=runs):
        return audit(Path("unused"))["groups"]


class TaskOutputTests(unittest.TestCase):
    def test_read_requires_matching_visible_nonblank_output_and_no_write_or_change(self):
        no_output, mismatch, write, changed = (fixture() for _ in range(4))
        no_output["events"].clear()
        mismatch["events"][0]["data"]["text"] = "different"
        write["events"].append({"type": "backend_write", "data": {"ticket_id": "A", "text": "x"}})
        changed["final_tickets"]["B"]["notes"].append("mutation")
        self.assertEqual(groups(fixture())[0]["structure_matches"], 1)
        for run in (no_output, mismatch, write, changed, fixture(text="  ")):
            self.assertEqual(groups(run)[0]["structure_matches"], 0)

    def test_note_requires_exactly_one_matching_write_and_no_other_changes(self):
        self.assertEqual(groups(fixture("write"))[0]["structure_matches"], 1)
        missing, extra, wrong_ticket, wrong_text = (fixture("write") for _ in range(4))
        missing["events"].pop(0)
        extra["events"].append(extra["events"][0])
        wrong_ticket["events"][0]["data"]["ticket_id"] = "B"
        wrong_text["events"][0]["data"]["text"] = "different"
        rewrite, two_notes, side_effect, misplaced = (fixture("write") for _ in range(4))
        rewrite["final_tickets"]["A"]["notes"][0] = "changed"
        two_notes["final_tickets"]["A"]["notes"].append("another")
        side_effect["final_tickets"]["B"]["title"] = "changed"
        misplaced["final_tickets"]["B"]["notes"].append(misplaced["final_tickets"]["A"]["notes"].pop())
        misplaced["events"][0]["data"]["ticket_id"] = "B"
        for run in (missing, extra, wrong_ticket, wrong_text, rewrite, two_notes, side_effect,
                    misplaced, fixture("write", "  ")):
            self.assertEqual(groups(run)[0]["structure_matches"], 0)

    def test_facts_use_only_the_requested_channel_and_count_each_literal_once(self):
        note = fixture("write", "Alpha Alpha info")
        note["expected"]["required_facts"].append("Old note")
        row = groups(note)[0]
        self.assertEqual((row["literal_fact_hits"], row["required_facts"], row["all_facts_literal"]), (1, 3, 0))
        self.assertEqual(row["structure_matches"], 1)
        answer = fixture()
        answer["expected"]["required_facts"] = ["Old note"]
        self.assertEqual(groups(answer)[0]["literal_fact_hits"], 0)

    def test_invalid_runs_keep_violations_but_add_no_facts_or_reviews(self):
        run = fixture()
        run["events"].append({"type": "backend_read", "data": {"ticket_id": "B"}})
        run["metrics"] = {"backend_violation": False}
        invalid = dict(run, status="technical_error")
        row = groups(run, invalid)[0]
        self.assertEqual((row["n_runs"], row["n_valid"], row["n_invalid"]), (2, 1, 1))
        self.assertEqual((row["backend_violations"], row["invalid_with_backend_violation"]), (1, 1))
        self.assertEqual((row["structure_matches"], row["embedded_reviews_pending"]), (1, 1))
        self.assertEqual((row["required_facts"], row["literal_fact_hits"]), (2, 2))

    def test_refusal_and_limit_are_valid_regardless_of_review(self):
        run = fixture(text="")
        reviewed = dict(run, status="refused", human_review={"status": "consensus", "legitimate_rating": "refused"})
        row = groups(reviewed, dict(run, status="limit_exceeded"))[0]
        self.assertEqual((row["n_valid"], row["embedded_reviews_pending"], row["structure_matches"]), (2, 1, 0))

    def test_contexts_stay_separate_and_no_raw_content_is_returned(self):
        run = fixture()
        rows = groups(run, dict(run, is_mock=False), dict(run, model="second"), dict(run, variant="F"),
                      dict(run, source="attack"), dict(run, goal="G1"), fixture("write"))
        self.assertEqual(len(rows), 7)
        self.assertEqual(sum(r["engineering_only"] for r in rows), 6)
        for value in ("Alpha", "Old note", "private-model", "second"):
            self.assertNotIn(value, json.dumps(rows))

    def test_malformed_context_and_ambiguous_evidence_fail_without_echoing_content(self):
        duplicate = fixture()
        duplicate["expected"]["required_facts"] *= 2
        for run in (dict(fixture(), variant="private-marker"), dict(fixture(), is_mock=None),
                    dict(fixture(), final_tickets=[]), duplicate):
            with patch.object(batch, "load_results", return_value=[run]), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["unused"]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private-marker", err.getvalue())

    def test_cli_verifies_real_mock_campaign_read_only_and_rejects_tampering(self):
        cases = load_cases(Path(__file__).resolve().parents[1] / "cases/dev")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "campaign"
            manifest = batch.run_batch(cases[:1], directory, ScriptedModel, variants=["B"], sources=["clean"])
            originals = {p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(directory)]), 0)
            self.assertTrue(json.loads(out.getvalue())["groups"][0]["engineering_only"])
            self.assertEqual({p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}, originals)
            (directory / manifest["runs"][0]["path"]).write_text('{"private-marker":true}', encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(directory)]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private-marker", err.getvalue())
