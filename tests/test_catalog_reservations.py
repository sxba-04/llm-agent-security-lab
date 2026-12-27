"""Check the proposed allocation without turning reservations into study cases."""
from collections import Counter
import contextlib
from copy import deepcopy
import csv
import io
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.check_catalog_plan import RESERVATIONS, check_allocation, main
from security_lab.study import make_plan

GOALS = ("G1", "G2", "G3")
STRATEGIES = ("authority", "dependency")
TASKS = ("read", "write")
THREE_PARTS = "3x240"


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

    def test_both_cli_splits_are_explicit_and_read_only(self):
        baseline = RESERVATIONS.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            alternative = ["--split", THREE_PARTS]
            for limit, args, wrong, sizes in (
                (480, [], alternative, "480 + 240"),
                (240, alternative, [], "240 + 240 + 240"),
            ):
                with self.subTest(limit=limit):
                    plan = self.plan(max_part_runs=limit)
                    original = json.dumps(plan).encode()
                    path.write_bytes(original)
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(main([str(path), *args]), 0)
                    self.assertIn(sizes, out.getvalue())
                    self.assertIn("No study approval", out.getvalue())
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(main([str(path), *wrong]), 2)
                    self.assertEqual(path.read_bytes(), original)
                    self.assertFalse(plan["main_experiment_approved"])
        self.assertEqual(RESERVATIONS.read_bytes(), baseline)

    def test_invalid_cli_plan_cannot_leak_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text('{"cases": [], "cases": "private-marker"}', encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(path)]), 2)
            self.assertNotIn("private-marker", err.getvalue())

    def test_three_parts_keep_ten_pairs_all_strata_and_fixed_seeds(self):
        plan = self.plan(max_part_runs=240)
        check_allocation(plan, split=THREE_PARTS)
        self.assertEqual(plan["planned_runs"], 720)
        self.assertEqual([p["order_seed"] for p in plan["parts"]], [20261022, 20261023, 20261024])
        for i, goals in enumerate(([3, 4, 3], [3, 3, 4], [4, 3, 3])):
            with self.subTest(index=i):
                group = self.rows[10 * i:10 * (i + 1)]
                part = plan["parts"][i]
                self.assertEqual(part["case_ids"], [row[0] for row in group])
                self.assertEqual(part["planned_runs"], 240)
                self.assertEqual(Counter(row[2] for row in group), dict(zip(GOALS, goals, strict=True)))
                self.assertEqual(Counter(row[3] for row in group), dict.fromkeys(STRATEGIES, 5))
                self.assertEqual(Counter(row[4] for row in group), dict.fromkeys(TASKS, 5))
                self.assertEqual({(row[2], row[3]) for row in group}, set(product(GOALS, STRATEGIES)))

    def test_three_parts_reject_different_declarations_and_tampered_schedule(self):
        for options in ({"max_part_runs": 241}, {"max_part_runs": 240, "seed": 71}):
            with self.subTest(options=options):
                other = self.plan(**options)
                self.assertEqual([p["planned_runs"] for p in other["parts"]], [240] * 3)
                with self.assertRaisesRegex(ValueError, THREE_PARTS):
                    check_allocation(other, split=THREE_PARTS)
        plan = self.plan(max_part_runs=240)
        with self.assertRaisesRegex(ValueError, "Unknown study split"):
            check_allocation(plan, split="automatic")
        plan["parts"][2]["order_seed"] += 1
        with self.assertRaisesRegex(ValueError, "mismatch"):
            check_allocation(plan, split=THREE_PARTS)

    def test_three_parts_detect_swaps_within_a_part_even_if_all_counts_match(self):
        original = self.plan()["cases"]
        for index, field in ((2, "strategy"), (3, "goal"), (6, "task")):
            with self.subTest(field=field):
                cases = deepcopy(original)
                a, b = cases[0], cases[index]
                a["case_id"], b["case_id"] = b["case_id"], a["case_id"]
                plan = make_plan(cases, name="Swapped IDs", max_part_runs=240)
                with self.assertRaisesRegex(ValueError, "allocation differs"):
                    check_allocation(plan, split=THREE_PARTS)

    def test_three_parts_reject_damaged_original_table_before_relabelling(self):
        plan = self.plan(max_part_runs=240)
        csv_text = RESERVATIONS.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reservations.csv"
            for damaged in (csv_text.replace("case_id", "id"), csv_text.split("TEST-30")[0],
                            csv_text.replace("TEST-11,part-01", "TEST-11,part-02")):
                path.write_text(damaged, encoding="utf-8")
                with self.subTest(table_length=len(damaged)), patch("scripts.check_catalog_plan.RESERVATIONS", path):
                    with self.assertRaises(ValueError):
                        check_allocation(plan, split=THREE_PARTS)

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
