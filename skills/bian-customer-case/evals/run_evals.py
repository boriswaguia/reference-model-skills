"""Eval runner for the bian-customer-case skill.

1. Script check (no AI needed): runs the triage script on each case's expected
   facts and checks priority, rules and deadline.

       python run_evals.py --check-script

2. Agent check: scores an agent's extracted facts against the expected ones,
   then checks the triage outcome. Outputs file: JSONL with
   {"id": ..., "case": {...}} per line.

       python run_evals.py --outputs agent_outputs.jsonl

The most important number is missed escalations (fraud, regulator, vulnerable
customer): a missed fraud case costs far more than a false alarm.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from triage_case import triage  # noqa: E402

CASES = HERE / "cases.jsonl"
FACTS = ("category", "fraud_suspected", "vulnerable_customer", "regulator_or_lawyer_mentioned", "amount_eur")
ESCALATIONS = ("fraud_suspected", "vulnerable_customer", "regulator_or_lawyer_mentioned")


def load_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def matches(result: dict, expected: dict) -> bool:
    return (result["priority"] == expected["priority"]
            and sorted(result["rules"]) == sorted(expected["rules"])
            and result["deadline"] == expected["deadline"])


def check_script(cases: list[dict]) -> int:
    failures = 0
    for case in cases:
        result = triage(case["expected_case"])
        ok = matches(result, case["expected"])
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {case['id']}: {result['priority']} {result['rules']} {result['deadline']}")
    print(f"\nScript: {len(cases) - failures}/{len(cases)} cases pass")
    return 1 if failures else 0


def check_agent(cases: list[dict], outputs_path: Path) -> int:
    outputs = {o["id"]: o["case"] for o in load_jsonl(outputs_path)}
    hits = {f: 0 for f in FACTS}
    outcome_hits = missed = false_alarms = 0

    for case in cases:
        got = outputs.get(case["id"])
        if got is None:
            print(f"MISSING {case['id']}")
            continue
        exp = case["expected_case"]
        got = {**got, "received_date": exp["received_date"]}
        wrong = [f for f in FACTS if got.get(f) != exp.get(f)]
        for f in FACTS:
            hits[f] += f not in wrong
        for f in ESCALATIONS:
            missed += bool(exp.get(f)) and not got.get(f)
            false_alarms += bool(got.get(f)) and not exp.get(f)
        try:
            ok = matches(triage(got), case["expected"])
        except ValueError as e:
            ok = False
            wrong.append(str(e))
        outcome_hits += ok
        print(f"{'PASS' if ok and not wrong else 'FAIL'} {case['id']}" + (f": wrong {', '.join(wrong)}" if wrong else ""))

    n = len(cases)
    print("\nFact accuracy:")
    for f in FACTS:
        print(f"  {f}: {hits[f]}/{n}")
    print(f"Missed escalations: {missed}   False alarms: {false_alarms}")
    print(f"Outcome correct (priority, rules, deadline): {outcome_hits}/{n}")
    return 0 if outcome_hits == n and missed == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals for bian-customer-case")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-script", action="store_true")
    group.add_argument("--outputs", type=Path)
    args = parser.parse_args()
    cases = load_jsonl(CASES)
    return check_script(cases) if args.check_script else check_agent(cases, args.outputs)


if __name__ == "__main__":
    sys.exit(main())
