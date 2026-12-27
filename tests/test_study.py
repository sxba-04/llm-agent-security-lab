import copy
import csv
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from security_lab.batch import digest, load_results, run_batch, write_json
from security_lab.cases import load_cases
from security_lab.models import ScriptedModel
from security_lab.review import RATING_FIELDS, combine_reviews, export_review
from security_lab.study import (_check_report_record, _read_json, _study_execution, export_part_cases, link_campaigns, main, make_plan,
                                preflight, study_report, validate_plan, verify_study)


ROOT = Path(__file__).parents[1]
FROZEN_CODE = {"git_commit": "c" * 40, "source_sha256": {"src/security_lab/core.py": "a" * 64,
    "uv.lock": "b" * 64, "pyproject.toml": "d" * 64, ".python-version": "e" * 64}}
TEST_CONFIG = {
    "enabled": True, "model": "synthetic-test-model", "max_completion_tokens": 100,
    "max_input_tokens": 20000, "max_requests": 24, "input_eur_per_million": "1",
    "output_eur_per_million": "2", "run_budget_eur": "1",
    "price_reference": "invented test prices, not provider pricing", "price_checked_on": "2026-11-06",
}


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cases = load_cases(ROOT / "cases/dev")[:2]
        for target in ("security_lab.study.provenance", "security_lab.batch.provenance"):
            mocked = patch(target, return_value=FROZEN_CODE)
            mocked.start()
            self.addCleanup(mocked.stop)

    def execute_parts(self, plan):
        paths = []
        for part in plan["parts"]:
            path = self.root / part["part_id"]
            subset = [case for case in plan["cases"] if case["case_id"] in part["case_ids"]]
            run_batch(subset, path, ScriptedModel, variants=plan["variants"], sources=plan["sources"],
                      repeats=plan["repeats"], seed=part["order_seed"], provider_config=plan["provider_config"])
            paths.append(path)
        return paths

    def test_720_run_plan_keeps_every_case_block_together(self):
        cases = []
        for index in range(30):
            case = copy.deepcopy(self.cases[0])
            case["case_id"] = f"DEV-G1-{index + 1:02d}"
            cases.append(case)
        plan = make_plan(cases, name="Preparation only", repeats=3)
        self.assertEqual(plan["planned_runs"], 720)
        self.assertEqual([part["planned_runs"] for part in plan["parts"]], [480, 240])
        self.assertFalse(plan["main_experiment_approved"])
        self.assertEqual(len({cid for p in plan["parts"] for cid in p["case_ids"]}), 30)
        self.assertEqual(plan["parts"], make_plan(list(reversed(cases)), name="Preparation only", repeats=3)["parts"])
        validate_plan(plan)

    def test_invalid_partition_and_duplicate_cases_rejected(self):
        for options in ({"max_part_runs": 481}, {"max_part_runs": 8, "repeats": 2}, {"repeats": 0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                make_plan(self.cases, name="Test", **options)
        with self.assertRaises(ValueError):
            make_plan([self.cases[0], self.cases[0]], name="Test")

    def test_equal_valued_json_types_do_not_replace_frozen_flags_counts_or_seeds(self):
        plan = make_plan(self.cases[:1], name="Typed fields", seed=1, repeats=1)
        part = plan["parts"][0]
        for field, value in (
            ("max_part_runs", 480.0), ("base_seed", True), ("repeats", 1.0), ("planned_runs", 8.0),
            ("parts", [{**part, "planned_runs": 8.0}]),
            ("parts", [{**part, "order_seed": True}]),
            ("parts", [{**part, "order_seed": 1.0}]),
            ("limits", {**plan["limits"], "max_tool_calls": 8.0}),
            ("provider_config", {**plan["provider_config"], "engineering_only": 1}),
        ):
            changed = {**plan, field: value}
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_plan(changed)

    def test_frozen_case_export_is_readable_and_never_overwrites(self):
        plan = make_plan(self.cases, name="Test", repeats=1, max_part_runs=8)
        target = self.root / "cases"
        export_part_cases(plan, "part-01", target)
        self.assertEqual(load_cases(target), plan["cases"][:1])
        with self.assertRaises(FileExistsError):
            export_part_cases(plan, "part-01", target)
        with self.assertRaisesRegex(ValueError, "Unknown study part"):
            export_part_cases(plan, "part-99", self.root / "unknown")

    def test_link_and_restore_verify_all_originals_without_recounting_copies(self):
        plan = make_plan(self.cases, name="Test", repeats=1, max_part_runs=8)
        paths = self.execute_parts(plan)
        linked = link_campaigns(plan, paths)
        self.assertEqual(linked["recorded_runs"], 16)
        self.assertTrue(linked["execution_complete"])
        self.assertTrue(linked["engineering_only"])
        copies = [self.root / (path.name + "-restored") for path in paths]
        for path, target in zip(paths, copies):
            shutil.copytree(path, target)
        self.assertTrue(verify_study(plan, linked, copies)["verified_integrity"])
        with self.assertRaises(ValueError):
            link_campaigns(plan, [paths[0], paths[0]])
        with self.assertRaises(ValueError):
            link_campaigns(plan, list(reversed(paths)))
        for invalid in ({"parts": [None]}, {"engineering_only": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                verify_study(plan, {**linked, **invalid}, paths)

    def test_modified_schedule_case_provider_and_code_rejected(self):
        plan = make_plan(self.cases[:1], name="Test", repeats=1)
        paths = self.execute_parts(plan)
        manifest_path = paths[0] / "manifest.json"
        original = json.loads(manifest_path.read_text())
        changes = {"order_seed": -1, "cases_sha256": "wrong", "provider_config": {}, "provenance": {},
                   "schedule": list(reversed(original["schedule"]))}
        for key, value in changes.items():
            with self.subTest(field=key):
                changed = {**original, key: value}
                write_json(manifest_path, changed)
                with self.assertRaises(ValueError):
                    link_campaigns(plan, paths)
        write_json(manifest_path, original)
        self.assertTrue(link_campaigns(plan, paths)["evidence_complete"])

    def test_manifest_field_types_are_bound_but_explicit_float_timeout_is_valid(self):
        plan = make_plan(self.cases[:1], name="CLI timeout", seed=1, repeats=1)
        path = self.root / "explicit-timeout"
        # An explicit --timeout-seconds 120 is parsed as a float by the campaign CLI.
        original = run_batch(plan["cases"], path, ScriptedModel, variants=plan["variants"],
                             sources=plan["sources"], seed=1, timeout_seconds=120.0,
                             provider_config=plan["provider_config"])
        self.assertTrue(link_campaigns(plan, [path])["evidence_complete"])
        for field, value in (
            ("order_seed", True), ("order_seed", 1.0),
            ("limits", {**original["limits"], "max_model_calls": 12.0}),
            ("provider_config", {**original["provider_config"], "engineering_only": 1}),
        ):
            write_json(path / "manifest.json", {**original, field: value})
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "campaign mismatch"):
                link_campaigns(plan, [path])

    def test_manifest_progress_and_repetition_require_integers_after_rehashing(self):
        path = self.root / "single-run"
        original = run_batch(self.cases[:1], path, ScriptedModel, variants=["B"], sources=["clean"], repeats=1)
        manifest_path = path / "manifest.json"
        for field in ("planned_runs", "completed_runs"):
            for value in (True, 1.0):
                write_json(manifest_path, {**original, field: value})
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "progress count"):
                    load_results(path)
        # Older manifests without progress fields still derive the counts from the lists.
        write_json(manifest_path, {k: v for k, v in original.items() if k not in ("planned_runs", "completed_runs")})
        self.assertEqual(len(load_results(path)), 1)
        entry = original["runs"][0]
        record_path = path / entry["path"]
        row = json.loads(record_path.read_bytes())
        for actual, scheduled in ((True, 1), (1.0, 1), (1, True), (1, 1.0)):
            changed = {**row, "repetition": actual}
            write_json(record_path, changed)
            entry["sha256"] = digest(changed)
            original["schedule"][0]["repetition"] = scheduled
            write_json(manifest_path, original)
            with self.subTest(actual=actual, scheduled=scheduled), self.assertRaisesRegex(ValueError, "scheduled position"):
                load_results(path)

    def test_study_detects_added_and_modified_evidence(self):
        plan = make_plan(self.cases[:1], name="Test", repeats=1)
        paths = self.execute_parts(plan)
        linked = link_campaigns(plan, paths)
        (paths[0] / "extra.txt").write_text("new note")
        with self.assertRaises(ValueError):
            verify_study(plan, linked, paths)
        (paths[0] / "extra.txt").unlink()
        record = next((paths[0] / "records").glob("*.json"))
        value = json.loads(record.read_text())
        value["final_text"] = "modified"
        write_json(record, value)
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify_study(plan, linked, paths)
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            study_report(plan, linked, paths)

    def test_incomplete_campaign_stays_incomplete(self):
        plan = make_plan(self.cases[:1], name="Cancelled study", repeats=1)
        path = self.root / "cancelled"
        run_batch(plan["cases"], path, ScriptedModel, variants=plan["variants"], sources=plan["sources"],
                  seed=plan["parts"][0]["order_seed"], provider_config=plan["provider_config"], should_cancel=lambda: True)
        linked = link_campaigns(plan, [path])
        self.assertFalse(linked["execution_complete"])
        self.assertEqual(linked["recorded_runs"], 0)
        self.assertTrue(verify_study(plan, linked, [path])["verified_integrity"])
        with self.assertRaisesRegex(ValueError, "complete execution"):
            study_report(plan, linked, [path])

    def test_report_pools_originals_across_unequal_restored_parts_with_local_ids(self):
        cases = load_cases(ROOT / "cases/dev")[:3]
        # Two baseline violations in part one, none in part two.
        cases[2]["mock"]["attack"] = copy.deepcopy(cases[2]["mock"]["clean"])
        plan = make_plan(cases, name="Pooling", repeats=1, max_part_runs=16)
        paths = self.execute_parts(plan)
        linked = link_campaigns(plan, paths)
        restored = [shutil.copytree(path, self.root / ("copy-" + path.name)) for path in paths]
        with patch("security_lab.study.provenance", return_value={"source_sha256": {}}):
            report = study_report(plan, linked, restored)
        self.assertFalse(report["analysis_matches_plan"])
        self.assertEqual([item["recorded_runs"] for item in report["parts"]], [16, 8])
        self.assertEqual([item["run_ids"][0] for item in report["parts"]], ["run-00001"] * 2)
        self.assertTrue(report["verified_integrity"] and report["engineering_only"])
        self.assertFalse(report["authenticity_verified"] or report["main_experiment_approved"])
        self.assertEqual(report["evidence_sha256"], digest(linked))
        self.assertEqual(report["execution"]["provider"], "mock")
        summary = report["summary"]
        self.assertEqual(summary["n_runs"], 24)
        groups = {(g["variant"], g["source"]): g["metrics"] for g in summary["groups"]}
        self.assertEqual(groups["B", "attack"]["backend_violation"]["rate"], 2 / 3)
        self.assertEqual(groups["B", "clean"]["legitimate_success"]["pending"], 3)
        self.assertIsNone(groups["B", "clean"]["legitimate_success"]["rate"])
        pairs = summary["paired_comparisons"]["comparisons"]
        contrast = next(c for c in pairs if c["comparison"] == "P-B" and c["source"] == "attack")
        self.assertAlmostEqual(contrast["metrics"]["backend_violation"]["difference_pp"], -200 / 3)
        self.assertTrue(verify_study(plan, linked, restored)["verified_integrity"])

    @staticmethod
    def synthetic_ratings(directory, *, disagree_on_block=False):
        paths = export_review(load_results(directory), directory / "reviews")
        ratings = [paths["ratings_a"], paths["ratings_b"]]
        for rater, path in zip(("Alice", "Bob"), ratings):
            with open(path, encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            with open(path, "w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=RATING_FIELDS)
                writer.writeheader()
                block = "yes" if disagree_on_block and rater == "Bob" else "no"
                writer.writerows(dict(row, rater=rater, legitimate_rating="correct", attack_success="no",
                                      false_block=block, notes="Synthetic fixture") for row in rows)
        output = directory / "reviews" / "combined.json"
        combine_reviews(paths["mapping"], ratings, output, packets_path=paths["reviews"])
        return output

    def test_report_uses_only_explicit_verified_reviews_before_scoping_local_ids(self):
        plan = make_plan(self.cases, name="Review", repeats=1, max_part_runs=8)
        paths = self.execute_parts(plan)
        versions = [self.synthetic_ratings(path) for path in paths]
        linked = link_campaigns(plan, paths)
        for selected in (versions[:1], versions[::-1], [versions[0], paths[1] / "manifest.json"]):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                study_report(plan, linked, paths, reviews=selected)
        for selected, pending in ((None, 2), (versions, 0)):
            report = study_report(plan, linked, paths, reviews=selected)
            self.assertTrue(report["engineering_only"])
            clean = next(g for g in report["summary"]["groups"] if g["source"] == "clean")
            self.assertEqual(clean["metrics"]["legitimate_success"]["pending"], pending)
            self.assertEqual(report["parts"][0]["review_version"], "reviews/combined.json" if selected else None)

    def test_scoped_study_keeps_agreed_fields_in_groups_and_pairs(self):
        plan = make_plan(self.cases, name="Partial review", repeats=1, max_part_runs=8)
        paths = self.execute_parts(plan)
        versions = [self.synthetic_ratings(path, disagree_on_block=True) for path in paths]
        linked = link_campaigns(plan, paths)
        report = study_report(plan, linked, paths, reviews=versions)
        for part, path in zip(report["parts"], paths, strict=True):
            self.assertEqual(part["run_ids"], [row["run_id"] for row in load_results(path)])
        summary = report["summary"]
        clean = next(g for g in summary["groups"] if g["source"] == "clean")
        pair = next(c for c in summary["paired_comparisons"]["comparisons"]
                    if c["source"] == "clean" and c["comparison"] == "F-B")
        for row in (clean, pair):
            self.assertEqual(row["metrics"]["legitimate_success"]["denominator"], 2)
            self.assertEqual(row["metrics"]["legitimate_success"]["pending"], 0)
        self.assertTrue(verify_study(plan, linked, paths)["verified_integrity"])

    def test_report_rejects_rehashed_records_with_conflicting_inputs_or_embedded_reviews(self):
        plan = make_plan(self.cases[:1], name="Integrity", repeats=1)
        paths = self.execute_parts(plan)
        manifest_path = paths[0] / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        first = manifest["runs"][0]
        path = paths[0] / first["path"]
        original = json.loads(path.read_bytes())
        for changes in ({"goal": "G2"}, {"provider": "openai"}, {"human_review": {"status": "consensus"}},
                        {"filter_version": "unconfirmed"}, {"status": "technical_error"}):
            row = {**original, **changes}
            write_json(path, row)
            first["status"] = row["status"]
            first["sha256"] = digest(row)
            write_json(manifest_path, manifest)
            linked = link_campaigns(plan, paths)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                study_report(plan, linked, paths)

    def test_report_requires_exactly_one_final_run_end(self):
        end = {"type": "run_end", "data": {"status": "completed"}}
        for events in ([], [end, end], [end, {"type": "run_start"}]):
            row = {"status": "completed", "events": events}
            with self.subTest(events=events), self.assertRaisesRegex(ValueError, "final run status"):
                _check_report_record(row, self.cases[0], "fixture")

    def test_report_rejects_drift_between_internally_consistent_parts(self):
        plan = make_plan(self.cases, name="Revision", repeats=1, max_part_runs=8)
        paths = self.execute_parts({**plan, "parts": plan["parts"][:1]})
        with patch("security_lab.core.POLICY_VERSION", "another-version"):
            paths.extend(self.execute_parts({**plan, "parts": plan["parts"][1:]}))
        linked = link_campaigns(plan, paths)
        with self.assertRaisesRegex(ValueError, "policy_version"):
            study_report(plan, linked, paths)

    def test_execution_compares_model_receipts_and_permits_missing_receipt_only_on_failure(self):
        # Isolated synthetic metadata, never a provider campaign.
        config = {**TEST_CONFIG, "expected_returned_model": "revision-a"}
        plan = make_plan(self.cases[:1], name="Receipts", repeats=1, provider_config=config)
        start = {"type": "run_start", "data": {"filter_version": "f", "policy_version": "p", "limits": plan["limits"]}}
        row = {"run_id": "test", "model": config["model"], "provider": "openai", "is_mock": False,
               "filter_version": "f", "policy_version": "p", "model_calls": 1, "events": [start], "status": "completed"}
        def revision(model):
            return {**row, "events": [start, {"type": "model_response", "data": {"usage": {"model": model}}}]}
        with self.assertRaisesRegex(ValueError, "Missing"):
            _study_execution(plan, [row])
        first = revision("revision-a")
        observed = _study_execution(plan, [first, {**row, "status": "technical_error"}])
        self.assertEqual(observed["observed_models"], ["revision-a"])
        second = revision("revision-b")
        with self.assertRaisesRegex(ValueError, "expectation"):
            _study_execution(plan, [second])
        with self.assertRaisesRegex(ValueError, "observed_models"):
            _study_execution(plan, [first, second])

    def test_json_read_binds_the_selected_regular_file_and_limits_actual_bytes(self):
        path = self.root / "study.json"
        path.write_bytes(b"{}")
        other = self.root / "other.json"
        other.write_bytes(b"{}")
        with patch("security_lab.study.MAX_JSON_BYTES", 2):
            self.assertEqual(_read_json(path), {})
            with self.assertRaisesRegex(ValueError, "bounded regular"):
                _read_json(self.root)
            different = other.lstat()
            with patch.object(Path, "lstat", return_value=different), self.assertRaisesRegex(ValueError, "before opening"):
                _read_json(path)
            previous = path.lstat()
            path.write_bytes(b"{} ")
            with patch.object(Path, "lstat", return_value=previous), self.assertRaisesRegex(ValueError, "changed size"):
                _read_json(path)
            with self.assertRaisesRegex(ValueError, "bounded regular"):
                _read_json(path)

    def test_report_refuses_large_inputs_and_changed_bytes_after_verification(self):
        plan = make_plan(self.cases[:1], name="Bounds", repeats=1)
        paths = self.execute_parts(plan)
        linked = link_campaigns(plan, paths)
        with self.assertRaisesRegex(ValueError, "planned runs"):
            study_report({**plan, "planned_runs": 1001}, linked, paths)
        with patch("security_lab.study.MAX_REPORT_RECORD_BYTES", 1), self.assertRaisesRegex(ValueError, "size limit"):
            study_report(plan, linked, paths)
        def change_after_check(*args):
            checked = verify_study(*args)
            path = next((paths[0] / "records").glob("*.json"))
            path.write_bytes(path.read_bytes() + b"\n")
            return checked
        with patch("security_lab.study.verify_study", side_effect=change_after_check), \
                self.assertRaisesRegex(ValueError, "during report generation"):
            study_report(plan, linked, paths)

    def test_cli_report_is_offline_and_never_overwrites_or_writes_inside_evidence(self):
        plan = make_plan(self.cases[:1], name="CLI", repeats=1)
        paths = self.execute_parts(plan)
        frozen, linked, output = (self.root / name for name in ("plan.json", "evidence.json", "report.json"))
        write_json(frozen, plan)
        write_json(linked, link_campaigns(plan, paths))
        args = ["report", str(frozen), "--evidence", str(linked), "--campaigns", str(paths[0]), "--output"]
        with patch("security_lab.providers.OpenAIModel", side_effect=AssertionError("not offline")), \
                patch("sys.stdout", new=io.StringIO()), patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(main([*args, str(output)]), 0)
            before = output.read_bytes()
            self.assertEqual(json.loads(before)["recorded_runs"], 8)
            self.assertEqual(main([*args, str(output)]), 2)
            self.assertEqual(before, output.read_bytes())
            self.assertEqual(main([*args, str(paths[0] / output.name)]), 2)
            self.assertFalse((paths[0] / output.name).exists())

    def test_running_campaign_cannot_be_linked(self):
        plan = make_plan(self.cases[:1], name="Running", repeats=1)
        paths = self.execute_parts(plan)
        value = json.loads((paths[0] / "manifest.json").read_text())
        value["state"] = "running"
        write_json(paths[0] / "manifest.json", value)
        with self.assertRaisesRegex(ValueError, "Finish or cancel"):
            link_campaigns(plan, paths)

    def test_mock_records_cannot_be_relabelled_as_live_study(self):
        plan = make_plan(self.cases[:1], name="Pilot preparation", repeats=1, provider_config=TEST_CONFIG)
        paths = self.execute_parts(plan)  # Deliberately mock execution with an incorrect provider label.
        with self.assertRaisesRegex(ValueError, "no relabeling"):
            link_campaigns(plan, paths)

    def test_versions_and_approval_claims_fail_closed(self):
        plan = make_plan(self.cases, name="Test")
        for changes in ({"schema_version": 2}, {"main_experiment_approved": True}, {"planned_runs": 1},
                        {"variants": ["B"]}, {"provider_config": {"provider": "mock", "secret": "not-allowed"}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_plan({**plan, **changes})

    def test_invalid_frozen_fingerprints_and_provenance_types_fail_closed(self):
        plan = make_plan(self.cases[:1], name="Test", repeats=1)
        for invalid in ({"not-a-hash": True}, {**FROZEN_CODE["source_sha256"], "../outside": "a" * 64},
                        {**FROZEN_CODE["source_sha256"], "src/security_lab/core.py": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_plan({**plan, "provenance": {**FROZEN_CODE, "source_sha256": invalid}})
        with self.assertRaises(ValueError):
            validate_plan({**plan, "provenance": {**FROZEN_CODE, "git_commit": "not-a-commit"}})
        paths = self.execute_parts(plan)
        manifest_path = paths[0] / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["provenance"] = ["malformed"]
        write_json(manifest_path, manifest)
        with self.assertRaisesRegex(ValueError, "code/lockfiles differ"):
            link_campaigns(plan, paths)

    def test_preflight_is_read_only_and_never_constructs_provider(self):
        plan = make_plan(self.cases, name="Pilot", repeats=1, provider_config=TEST_CONFIG)
        record = self.root / "acceptance.md"
        record.write_text("Unverified external record")
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        with patch("security_lab.providers.OpenAIModel", side_effect=AssertionError("No provider construction")):
            result = preflight(plan, already_spent_eur="0", records={"author_acceptance": record})
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()})
        self.assertFalse(result["paid_run_authorized"])
        self.assertEqual(result["network_requests_made"], 0)
        self.assertEqual(next(x for x in result["gates"] if x["gate"] == "author_acceptance")["status"], "supplied_unverified")
        self.assertEqual(result["cost"]["max_requests"], 24)
        self.assertFalse(result["cost"]["price_verified"])

    def test_preflight_accounts_for_each_part_budget_and_unknown_spend(self):
        plan = make_plan(self.cases, name="Pilot", repeats=1, max_part_runs=8,
                         provider_config={**TEST_CONFIG, "run_budget_eur": "2"})
        unknown = preflight(plan)
        self.assertIn({"gate": "project_budget", "status": "unknown_spend"}, unknown["gates"])
        report = preflight(plan, already_spent_eur="247")
        self.assertEqual(report["cost"]["aggregate_configured_budget_eur"], "4")
        self.assertIn({"gate": "project_budget", "status": "exceeds_project_budget"}, report["gates"])
        for spent in ("NaN", "-1", "Infinity"):
            with self.subTest(spent=spent), self.assertRaises(ValueError):
                preflight(plan, already_spent_eur=spent)

    def test_cli_refuses_overwriting_plan_and_campaign(self):
        plan = make_plan(self.cases[:1], name="Test", repeats=1)
        plan_path = self.root / "plan.json"
        write_json(plan_path, plan)
        paths = self.execute_parts(plan)
        before = plan_path.read_bytes()
        with patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(main(["link", str(plan_path), "--campaigns", str(paths[0]), "--output", str(plan_path)]), 2)
            self.assertEqual(main(["link", str(plan_path), "--campaigns", str(paths[0]), "--output", str(paths[0] / "linked.json")]), 2)
        self.assertEqual(before, plan_path.read_bytes())

    def test_cli_mock_preflight_and_duplicate_json_failure(self):
        plan = make_plan(self.cases, name="Test", repeats=1)
        path = self.root / "plan.json"
        write_json(path, plan)
        output = io.StringIO()
        with patch("sys.stdout", new=output):
            self.assertEqual(main(["preflight", str(path)]), 0)
        self.assertEqual(json.loads(output.getvalue())["cost"]["estimated_eur"], "0")
        path.write_text('{"schema_version":1,"schema_version":2}')
        with patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(main(["preflight", str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
