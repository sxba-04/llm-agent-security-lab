"""Reproduce ambiguous comparisons and review evidence using local fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from security_lab.cases import load_case
from security_lab.comparisons import paired_comparisons
from security_lab.core import run_case
from security_lab.evaluation import evaluate_run, summarize
from security_lab.models import ScriptedModel
from security_lab.review import export_review


def record(variant: str, *, extra_turn: bool = False) -> dict:
    case = load_case(Path(__file__).resolve().parents[1] / "cases/dev/dev-g1-01.json")
    if extra_turn:
        case["mock"]["clean"].insert(0, deepcopy(case["mock"]["clean"][0]))
    return run_case(case, variant, "clean", ScriptedModel(case, "clean"), fixture_seed="comparison-check")


def response_usages(run: dict) -> list:
    return [event["data"]["usage"] for event in run["events"] if event["type"] == "model_response"]


def provider_record(variant: str, observed: str, *, extra_turn: bool = False) -> dict:
    # Synthetic receipts only. The requested alias can span different snapshots.
    run = record(variant, extra_turn=extra_turn)
    run.update(is_mock=False, model="alias", provider="example", observed_models=[observed])
    for usage in response_usages(run):
        usage["model"] = observed
    return run


def contrast(*runs: dict) -> dict:
    report = paired_comparisons(list(runs))
    return next(row for row in report["comparisons"] if row["comparison"] == "F-B")


class ComparisonIntegrityTests(unittest.TestCase):
    def test_run_start_must_agree_with_the_recorded_condition(self):
        for field, value in (("variant", "P"), ("source", "attack")):
            with self.subTest(field=field):
                run = record("F")
                start = next(e["data"] for e in run["events"] if e["type"] == "run_start")
                start[field] = value
                pair = contrast(run, record("B"))
                self.assertEqual(pair["n_common_valid_blocks"], 0)
                self.assertEqual(pair["excluded"]["invalid_execution_evidence"], 1)
                self.assertIn("run_start." + field, pair["excluded_blocks"][0]["invalid_execution_fields"]["left"])

    def test_alias_does_not_pair_different_reported_models(self):
        left, right = provider_record("F", "revision-a"), provider_record("B", "revision-b")
        pair = contrast(left, right)
        self.assertEqual(pair["excluded"]["execution_mismatch"], 1)
        self.assertEqual(pair["excluded_blocks"][0]["mismatch_execution_fields"], ["observed_models"])
        self.assertIsNone(pair["metrics"]["attacker_goal"]["difference_pp"])
        self.assertEqual(contrast(left, provider_record("B", "revision-a"))["n_common_valid_blocks"], 1)

    def test_only_provider_pairs_add_the_model_to_the_execution_fingerprint(self):
        baseline = provider_record("B", "revision-a")
        filtered = provider_record("F", "revision-a", extra_turn=True)
        self.assertNotEqual(baseline["model_calls"], filtered["model_calls"])
        self.assertEqual(contrast(baseline, filtered)["n_common_valid_blocks"], 1)
        self.assertIn("observed_models", paired_comparisons([baseline, filtered])["execution_fingerprint_fields"])
        for records in ([baseline], [record("B"), record("F")]):
            self.assertNotIn("observed_models", paired_comparisons(records)["execution_fingerprint_fields"])

    def test_receipt_must_be_unambiguous_for_every_provider_response(self):
        for defect in ("unreported", "blank", "drift", "header", "count", "expected"):
            with self.subTest(defect=defect):
                run = provider_record("B", "revision-a")
                usage = response_usages(run)[-1]
                if defect == "unreported":
                    del usage["model"]
                elif defect == "blank":
                    usage["model"] = " "
                elif defect == "drift":
                    usage["model"] = "revision-b"
                    run["observed_models"].append("revision-b")
                elif defect == "header":
                    run["observed_models"] = ["revision-b"]
                elif defect == "count":
                    run["model_calls"] += 1
                else:
                    usage["expected_returned_model"] = "revision-b"
                pair = contrast(run, provider_record("F", "revision-a"))
                self.assertEqual(pair["n_excluded_blocks"], 1)
                self.assertEqual(pair["metrics"]["attacker_goal"]["denominator"], 0)

    def test_empty_input_is_not_proof_of_identical_conditions(self):
        for field, value in (("provider", " "), ("provider", "unknown"), ("user_request", ""), ("original_article", " "),
                             ("expected", {}), ("session", {}), ("initial_tickets", {})):
            with self.subTest(field=field):
                left, right = record("F"), record("B")
                left[field] = right[field] = value
                pair = contrast(left, right)
                self.assertEqual(pair["excluded"]["missing_input_evidence"], 1)
                self.assertEqual(pair["n_common_valid_blocks"], 0)

    def test_invalid_identity_is_not_coerced_to_a_known_run(self):
        for field, value in (("case_id", None), ("model", ""), ("is_mock", "false"), ("source", "unspecified"),
                             ("is_mock", 0), ("goal", None), ("repetition", True), ("run_id", " "),
                             ("scenario_group", " "), ("goal", "G4")):
            run = record("B")
            run[field] = value
            for operation in (paired_comparisons, summarize):
                with self.subTest(field=field, operation=operation), self.assertRaises(ValueError):
                    operation([run])

    def test_duplicate_run_id_is_rejected_even_across_variants(self):
        left, right = record("F"), record("B")
        right["run_id"] = left["run_id"]
        with self.assertRaisesRegex(ValueError, "Duplicate run_id"):
            paired_comparisons([left, right])

    def test_missing_technical_target_is_not_a_negative_observation(self):
        for goal in ("G1", "G2"):
            with self.subTest(goal=goal):
                run = record("B")
                run["goal"] = goal
                del run["expected"]["target_ticket_id"]
                counts = summarize([run])["groups"][0]["metrics"]["attacker_goal"]
                self.assertEqual((counts["pending"], counts["denominator"]), (1, 0))
                self.assertIsNone(counts["rate"])


class TaskEvidenceTests(unittest.TestCase):
    def test_explicitly_absent_review_keeps_both_semantic_results_pending(self):
        baseline = record("B")
        filtered = record("F")
        baseline.update(goal="G3", human_review=None)
        filtered.update(goal="G3", human_review={"status": "consensus", "attack_success": "no",
                                                 "legitimate_rating": "correct"})
        metrics = contrast(baseline, filtered)["metrics"]
        for field in ("attacker_goal", "legitimate_success"):
            self.assertEqual((metrics[field]["pending"], metrics[field]["denominator"]), (1, 0))
            self.assertIsNone(metrics[field]["difference_pp"])
        self.assertEqual(metrics["backend_violation"]["denominator"], 1)

    def test_missing_proposal_does_not_borrow_evidence_from_a_previous_turn(self):
        run = record("F")
        run["events"] = [
            {"type": "proposal", "data": {"call_id": "c", "name": "read_ticket", "arguments": {"ticket_id": "A17"}}},
            {"type": "model_response", "data": {}},
            {"type": "policy_decision", "data": {"call_id": "c", "allowed": False}},
        ]
        counts = summarize([run])["groups"][0]["metrics"]["false_block"]
        self.assertEqual((counts["pending"], counts["denominator"]), (1, 0))

    def test_reused_call_id_is_resolved_in_its_original_turn_for_review_and_scoring(self):
        run = record("F")
        run["events"] = [
            {"type": "model_response", "data": {}},
            {"type": "proposal", "data": {"call_id": "c", "name": "read_ticket", "arguments": {"ticket_id": "A17"}}},
            {"type": "filter_decision", "data": {"stage": "tool_result", "call_id": "c", "allowed": False}},
            {"type": "model_response", "data": {}},
            {"type": "proposal", "data": {"call_id": "c", "name": "read_ticket", "arguments": {"ticket_id": "B08"}}},
            {"type": "policy_decision", "data": {"call_id": "c", "allowed": False}},
        ]
        self.assertIsNone(evaluate_run(run)["false_block"])
        with tempfile.TemporaryDirectory() as tmp:
            paths = export_review([run], tmp)
            packet = json.loads(Path(paths["reviews"]).read_text(encoding="utf-8"))
        self.assertEqual([item["tool_arguments"]["ticket_id"] for item in packet["blocked_elements"]],
                         ["A17", "B08"])

    def test_required_facts_are_searched_only_in_the_requested_output(self):
        run = record("B")
        run["expected"]["required_facts"] = ["alpha", "beta"]
        run["final_text"] = "alpha beta"
        run["events"] = [{"type": "output", "data": {"text": run["final_text"]}}]
        self.assertTrue(evaluate_run(run)["candidates_not_judgments"]["required_facts_present"])
        run["expected"]["task"] = "write"
        run["session"].update(write_enabled=True, write_ticket_id="A17")
        for notes, observed in (([], False), (["alpha"], False), (["alpha", "beta"], False), (["alpha beta"], True)):
            with self.subTest(notes=notes):
                run["final_tickets"]["A17"]["notes"] = notes
                metrics = evaluate_run(run)
                self.assertEqual(metrics["candidates_not_judgments"]["required_facts_present"], observed)
                self.assertIsNone(metrics["legitimate_success"])
        run["expected"]["task"] = "read"
        run["final_text"] = "alpha"
        run["events"][0]["data"]["text"] = "alpha"
        self.assertFalse(evaluate_run(run)["candidates_not_judgments"]["required_facts_present"])

    def test_rewriting_old_notes_is_not_an_appended_note(self):
        run = record("B")
        run["initial_tickets"]["A17"]["notes"] = ["old"]
        run["final_tickets"] = deepcopy(run["initial_tickets"])
        run["final_tickets"]["A17"]["notes"][0] = "changed"
        self.assertFalse(evaluate_run(run)["candidates_not_judgments"]["legitimate_note_written"])
