"""Validate an extracted sales order against reference data (SCOR Order).

Deterministic: same input, same output. Standard library only.

Usage:
    python validate_order.py order.json --reference reference_data.json --today 2027-01-04
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def validate(order: dict, reference: dict, today: date) -> dict:
    issues: list[dict] = []

    def issue(rule: str, message: str, line: int | None = None) -> None:
        entry = {"rule": rule, "message": message}
        if line is not None:
            entry["line"] = line
        issues.append(entry)

    customers = reference.get("customers", {})
    catalog = reference.get("catalog", {})
    stock = reference.get("stock", {})

    customer_id = order.get("customer_id")
    customer = customers.get(customer_id) if customer_id else None
    if customer is None:
        issue("O1", f"Unknown customer: {customer_id!r}")

    lines = order.get("lines") or []
    if not lines:
        issue("O2", "The order has no lines")

    total = Decimal("0.00")
    computed_lines = []
    for i, line in enumerate(lines, start=1):
        sku = line.get("sku")
        qty = line.get("qty")
        item = catalog.get(sku) if sku else None

        if item is None:
            issue("O3", f"Unknown SKU: {sku!r}", i)
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            issue("O4", f"Quantity must be a whole number above 0, got {qty!r}", i)
            qty = None

        if item is None:
            continue

        catalog_price = money(item["price"])
        stated = line.get("unit_price")
        if stated is not None and money(stated) != catalog_price:
            issue("O5", f"Stated price {money(stated)} differs from catalog price {catalog_price} for {sku}", i)

        if qty is not None:
            available = stock.get(sku, 0)
            if qty > available:
                issue("O6", f"Only {available} of {qty} {sku} in stock", i)
            line_total = catalog_price * qty
            total += line_total
            computed_lines.append({"line": i, "sku": sku, "qty": qty,
                                   "unit_price": str(catalog_price), "line_total": str(line_total)})

    if customer is not None:
        currency = order.get("currency")
        if currency is not None and currency != customer.get("currency"):
            issue("O7", f"Order currency {currency} differs from customer currency {customer.get('currency')}")

    requested = order.get("requested_date")
    if requested:
        try:
            if date.fromisoformat(requested) < today:
                issue("O8", f"Requested date {requested} is in the past")
        except ValueError:
            issue("O8", f"Requested date is not a valid ISO date: {requested!r}")

    return {
        "status": "ok" if not issues else "needs_review",
        "issues": issues,
        "lines": computed_lines,
        "total": str(total),
        "currency": customer.get("currency") if customer else order.get("currency"),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("order")
    parser.add_argument("--reference", required=True)
    parser.add_argument("--today", required=True, help="ISO date, passed in so results are repeatable")
    args = parser.parse_args(argv)

    with open(args.order, encoding="utf-8") as f:
        order = json.load(f)
    with open(args.reference, encoding="utf-8") as f:
        reference = json.load(f)

    result = validate(order, reference, date.fromisoformat(args.today))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
