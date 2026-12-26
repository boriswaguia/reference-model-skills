"""Triage a customer case: priority, routing and response deadline (BIAN Customer Case).

Deterministic: same input, same output. Standard library only.

Usage:
    python triage_case.py case.json [--internal-days 10]
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date, timedelta

CATEGORIES = {"payment", "account", "credit", "data_protection", "service", "other"}
PRIORITY_ORDER = ["normal", "high", "urgent"]


def add_business_days(start: date, days: int) -> date:
    """Weekends only. Public holidays must be added for the bank's country."""
    current = start
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def add_one_month(start: date) -> date:
    month = start.month % 12 + 1
    year = start.year + (start.month == 12)
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def triage(case: dict, internal_days: int = 10) -> dict:
    category = case.get("category")
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category: {category!r}")
    received = date.fromisoformat(case["received_date"])

    rules: list[str] = []
    priority = "normal"
    routes: list[str] = []
    flags: list[str] = []

    def raise_priority(level: str) -> None:
        nonlocal priority
        if PRIORITY_ORDER.index(level) > PRIORITY_ORDER.index(priority):
            priority = level

    if case.get("fraud_suspected"):
        rules.append("C1")
        raise_priority("urgent")
        routes.append("fraud_team_same_day")
    if case.get("regulator_or_lawyer_mentioned"):
        rules.append("C2")
        raise_priority("high")
        routes += ["complaints_management", "legal"]
    if case.get("vulnerable_customer"):
        rules.append("C3")
        flags.append("trained_specialist")

    if category == "payment":
        rules.append("C4")
        deadline = add_business_days(received, 15)
    elif category == "data_protection":
        rules.append("C5")
        deadline = add_one_month(received)
    else:
        rules.append("C6")
        deadline = add_business_days(received, internal_days)

    amount = case.get("amount_eur")
    if amount is not None and amount > 1000:
        rules.append("C7")
        raise_priority("high")

    if not routes:
        routes.append("customer_service")

    return {
        "priority": priority,
        "routes": routes,
        "flags": flags,
        "rules": rules,
        "deadline": deadline.isoformat(),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("case")
    parser.add_argument("--internal-days", type=int, default=10)
    args = parser.parse_args(argv)
    with open(args.case, encoding="utf-8") as f:
        case = json.load(f)
    print(json.dumps(triage(case, args.internal_days), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
