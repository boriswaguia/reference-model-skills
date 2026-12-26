"""Eval runner for the scor-order-entry skill.

Two levels:

1. Validator check (no AI needed): runs the validation script on each case's
   expected order and checks it finds exactly the expected rules.

       python run_evals.py --check-validator

2. Agent check: scores an agent's extracted orders against the expected ones,
   field by field, then checks the final outcome (status and rules).
   The outputs file is JSONL with {"id": ..., "order": {...}} per line.

       python run_evals.py --outputs agent_outputs.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from validate_order import validate  # noqa: E402

CASES = HERE / "cases.jsonl"
REFERENCE = HERE.parent / "examples" / "reference_data.json"
FIELDS = ("customer_id", "currency", "requested_date")


def load_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def outcome(order: dict, reference: dict, today: str) -> tuple[str, list[str]]:
    result = validate(order, reference, date.fromisoformat(today))
    return result["status"], sorted({i["rule"] for i in result["issues"]})


def normalize_lines(order: dict) -> list[tuple]:
    return sorted((l.get("sku"), l.get("qty"), l.get("unit_price")) for l in order.get("lines") or [])


def check_validator(cases: list[dict], reference: dict) -> int:
    failures = 0
    for case in cases:
        result = validate(case["expected_order"], reference, date.fromisoformat(case["today"]))
        status, rules = result["status"], sorted({i["rule"] for i in result["issues"]})
        ok = status == case["expected_status"] and rules == sorted(case["expected_rules"])
        total = ""
        if "expected_total" in case:  # rule O9: totals come from catalog prices
            ok = ok and result["total"] == case["expected_total"]
            total = f" total={result['total']}"
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {case['id']}: status={status} rules={rules}{total}")
    print(f"\nValidator: {len(cases) - failures}/{len(cases)} cases pass")
    return 1 if failures else 0


def check_agent(cases: list[dict], reference: dict, outputs_path: Path) -> int:
    outputs = {o["id"]: o["order"] for o in load_jsonl(outputs_path)}
    field_hits = {f: 0 for f in FIELDS}
    lines_hits = outcome_hits = 0

    for case in cases:
        got = outputs.get(case["id"])
        if got is None:
            print(f"MISSING {case['id']}")
            continue
        exp = case["expected_order"]
        wrong = [f for f in FIELDS if got.get(f) != exp.get(f)]
        for f in FIELDS:
            field_hits[f] += f not in wrong
        lines_ok = normalize_lines(got) == normalize_lines(exp)
        lines_hits += lines_ok
        status, rules = outcome(got, reference, case["today"])
        outcome_ok = status == case["expected_status"] and rules == sorted(case["expected_rules"])
        outcome_hits += outcome_ok
        detail = [*wrong, *([] if lines_ok else ["lines"])]
        print(f"{'PASS' if outcome_ok and not detail else 'FAIL'} {case['id']}"
              + (f": wrong {', '.join(detail)}" if detail else "")
              + ("" if outcome_ok else f"; outcome {status} {rules}"))

    n = len(cases)
    print("\nField accuracy:")
    for f in FIELDS:
        print(f"  {f}: {field_hits[f]}/{n}")
    print(f"  lines: {lines_hits}/{n}")
    print(f"Outcome correct (status and rules): {outcome_hits}/{n}")
    return 0 if outcome_hits == n else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals for scor-order-entry")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-validator", action="store_true")
    group.add_argument("--outputs", type=Path)
    args = parser.parse_args()

    cases = load_jsonl(CASES)
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if args.check_validator:
        return check_validator(cases, reference)
    return check_agent(cases, reference, args.outputs)


if __name__ == "__main__":
    sys.exit(main())
