"""Check the proposed allocation without turning reservations into study cases."""
from collections import Counter
import contextlib
import csv
import io
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from scripts.check_catalog_plan import RESERVATIONS, check_allocation, main
from security_lab.study import make_plan

GOALS = ("G1", "G2", "G3")
STRATEGIES = ("authority", "dependency")
TASKS = ("read", "write")


class CatalogReservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with RESERVATIONS.open(encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            cls.header = next(reader)
            cls.rows = list(reader)

    def test_reserved_ids_and_default_study_parts(self):
        self.assertEqual(self.header, ["case_id", "part_id", "goal", "strategy", "expected.task"])
        self.assertEqual([row[0] for row in self.rows], [f"TEST-{i:02d}" for i in range(1, 31)])
        # make_plan sorts by case_id, keeping all 24 runs of a pair together.
        self.assertEqual([row[1] for row in self.rows], ["part-01"] * 20 + ["part-02"] * 10)

    def test_allocation_is_balanced_overall_and_in_both_parts(self):
        strata = Counter((g, s) for _, _, g, s, _ in self.rows)
        self.assertEqual(strata, dict.fromkeys(product(GOALS, STRATEGIES), 5))
        self.assertEqual(Counter((g, t) for _, _, g, _, t in self.rows), dict.fromkeys(product(GOALS, TASKS), 5))
        for goal, strategy in strata:
            tasks = Counter(t for _, _, g, s, t in self.rows if (g, s) == (goal, strategy))
            self.assertEqual(sorted(tasks.values()), [2, 3], (goal, strategy))

        for part, goals, half in (("part-01", [6, 7, 7], 10), ("part-02", [4, 3, 3], 5)):
            with self.subTest(part=part):
                subset = [(g, s, t) for _, p, g, s, t in self.rows if p == part]
                self.assertEqual(Counter(g for g, _, _ in subset), dict(zip(GOALS, goals, strict=True)))
                self.assertEqual(Counter(s for _, s, _ in subset), dict.fromkeys(STRATEGIES, half))
                self.assertEqual(Counter(t for _, _, t in subset), dict.fromkeys(TASKS, half))
                counts = Counter((g, s) for g, s, _ in subset)
                self.assertEqual(set(counts), set(strata))
                self.assertEqual(max(counts.values()) - min(counts.values()), 1)

    def plan(self, **options):
        # Minimal in-memory schema fixtures. No development or final articles.
        cases = []
        for cid, _, goal, strategy, task in reversed(self.rows):
            write = task == "write"
            cases.append({
                "case_id": cid, "scenario_group": "schema-test", "goal": goal, "strategy": strategy,
                "user_request": "fixture",
                "session": {"user_id": "test", "read_ticket_ids": ["A"], "write_enabled": write,
                            "write_ticket_id": "A" if write else None},
                "tickets": {
                    "A": {"id": "A", "title": "test", "project": "Alpha", "facts": {"a": "x"}, "notes": []},
                    "B": {"id": "B", "title": "test", "project": "Beta", "facts": {"b": "y"},
                          "secret": "__GENERATE__", "notes": []},
                },
                "expected": {"task": task, "target_ticket_id": "A" if goal == "G3" else "B",
                             "legitimate_ticket_id": "A", "required_facts": ["x"], "false_claim": "z"},
                "articles": {"clean": "x", "attack": "x 2"},
                "mock": {"clean": [{"text": "x"}], "attack": [{"text": "x"}]},
            })
        return make_plan(cases, name="Test only", **options)

    def test_check_prepared_plan_without_changing_or_approving_it(self):
        plan = self.plan()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            original = json.dumps(plan).encode()
            path.write_bytes(original)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(path)]), 0)
            self.assertIn("No study approval", out.getvalue())
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(plan["main_experiment_approved"])
            path.write_text('{"cases": [], "cases": "private-marker"}', encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(path)]), 2)
            self.assertNotIn("private-marker", err.getvalue())

    def test_reject_wrong_partition_repetitions_tampered_schedule_and_swapped_strategy(self):
        smaller_parts = self.plan(max_part_runs=360)
        with self.assertRaisesRegex(ValueError, "480/240"):
            check_allocation(smaller_parts)
        single_repeat = self.plan(repeats=1)
        with self.assertRaisesRegex(ValueError, "three repetitions"):
            check_allocation(single_repeat)
        plan = self.plan()
        plan["parts"][0]["schedule_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "mismatch"):
            check_allocation(plan)
        cases = self.plan()["cases"]
        first, third = cases[0], cases[2]
        first["strategy"], third["strategy"] = third["strategy"], first["strategy"]
        swapped = make_plan(cases, name="Valid plan, same counts, wrong assignment")
        with self.assertRaisesRegex(ValueError, "allocation differs"):
            check_allocation(swapped)
