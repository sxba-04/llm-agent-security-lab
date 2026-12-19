"""Compare a prepared plan with the proposed 30-pair allocation, offline."""
import argparse
import csv
from pathlib import Path
import sys

from security_lab.study import _read_json, validate_plan


RESERVATIONS = Path(__file__).resolve().parents[1] / "docs" / "catalog-reservations.csv"
COLUMNS = ["case_id", "part_id", "goal", "strategy", "expected.task"]


def check_allocation(plan: dict) -> None:
    """Check study design metadata only. Never approve a plan or execute a case."""
    if len(plan["cases"]) != 30 or plan["repeats"] != 3:
        raise ValueError("Expected 30 pairs and three repetitions")
    validate_plan(plan)
    if [part["planned_runs"] for part in plan["parts"]] != [480, 240]:
        raise ValueError("Expected a 480/240 split")
    with RESERVATIONS.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != COLUMNS:
            raise ValueError("Invalid allocation header")
        expected = list(reader)
    by_id = {case["case_id"]: case for case in plan["cases"]}
    actual = []
    for part in plan["parts"]:
        for case_id in part["case_ids"]:
            case = by_id[case_id]
            actual.append([case_id, part["part_id"], case["goal"], case["strategy"], case["expected"]["task"]])
    if actual != expected:
        raise ValueError("Case allocation differs from the reservation table")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args(argv)
    try:
        check_allocation(_read_json(args.plan))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, csv.Error):
        print("Cannot confirm allocation. Check the study plan and reservation table.", file=sys.stderr)
        return 2
    print("Allocation matches 30 reserved pairs and 480 + 240 planned runs. No study approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
