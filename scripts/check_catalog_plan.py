"""Compare a prepared plan with the proposed 30-pair allocation, offline."""
import argparse
import csv
from pathlib import Path
import sys

from security_lab.study import _read_json, validate_plan


RESERVATIONS = Path(__file__).resolve().parents[1] / "docs" / "catalog-reservations.csv"
COLUMNS = ["case_id", "part_id", "goal", "strategy", "expected.task"]
DEFAULT_SPLIT = "480+240"
THREE_PARTS = "3x240"


def _reservations(split: str) -> list[list[str]]:
    """Derive only the alternative part labels, keeping the original CSV authoritative."""
    with RESERVATIONS.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != COLUMNS:
            raise ValueError("Invalid allocation header")
        rows = list(reader)
    if len(rows) != 30:
        raise ValueError("Expected 30 reserved pairs")
    for index, row in enumerate(rows):
        if len(row) != len(COLUMNS) or row[:2] != [f"TEST-{index + 1:02d}", f"part-{index // 20 + 1:02d}"]:
            raise ValueError("Invalid reservation ID or original part")
        if split == THREE_PARTS:
            row[1] = f"part-{index // 10 + 1:02d}"
    return rows


def _check_split(plan: dict, split: str) -> None:
    runs = [part["planned_runs"] for part in plan["parts"]]
    if split == DEFAULT_SPLIT:
        if runs != [480, 240]:
            raise ValueError("Expected a 480/240 split")
    elif split == THREE_PARTS:
        # A limit of 241 would yield the same groups, but is a different declared plan.
        if runs != [240, 240, 240] or plan["max_part_runs"] != 240 or plan["base_seed"] != 20261022:
            raise ValueError("Expected a 3x240 split with limit 240 and base seed 20261022")
    else:
        raise ValueError("Unknown study split")


def check_allocation(plan: dict, *, split: str = DEFAULT_SPLIT) -> None:
    """Check study design metadata only. Never approve a plan or execute a case."""
    if len(plan["cases"]) != 30 or plan["repeats"] != 3:
        raise ValueError("Expected 30 pairs and three repetitions")
    validate_plan(plan)
    _check_split(plan, split)
    expected = _reservations(split)
    by_id = {case["case_id"]: case for case in plan["cases"]}
    actual = []
    for part in plan["parts"]:
        for case_id in part["case_ids"]:
            case = by_id[case_id]
            actual.append([case_id, part["part_id"], case["goal"], case["strategy"], case["expected"]["task"]])
    if actual != expected:
        raise ValueError("Case allocation differs from the reservation table")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--split", choices=(DEFAULT_SPLIT, THREE_PARTS), default=DEFAULT_SPLIT,
                        help="Expected allocation (default: %(default)s). Never inferred from the plan.")
    args = parser.parse_args(argv)
    try:
        plan = _read_json(args.plan)
        check_allocation(plan, split=args.split)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, csv.Error):
        print("Cannot confirm allocation. Check the study plan and reservation table.", file=sys.stderr)
        return 2
    runs = " + ".join(str(part["planned_runs"]) for part in plan["parts"])
    print(f"Allocation matches 30 reserved pairs and {runs} planned runs. No study approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
