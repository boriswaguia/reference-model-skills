"""Validate an extracted sales order against reference data (SCOR Order).

Deterministic: same input, same output. Standard library only.

Usage:
    python validate_order.py order.json --reference ../examples/reference_data.json --today 2027-01-04
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def price_of(value) -> Decimal | None:
    """A price exactly as written, never rounded; None if it is not a readable amount."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


LIMIT = 1_000_000_000  # the largest quantity the script accepts


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def shown(price: Decimal) -> str:
    """A price with at least two decimals: 4.9 as 4.90, 0.115 as 0.115."""
    return format(cents(price) if price == cents(price) else price, "f")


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
    ordered: dict[str, int] = {}  # per item, the quantity of all its lines so far
    for i, line in enumerate(lines, start=1):
        sku = line.get("sku")
        qty = line.get("qty")
        item = catalog.get(sku) if sku else None

        if item is None:
            issue("O3", f"Unknown SKU: {sku!r}", i)
        if not isinstance(qty, int) or isinstance(qty, bool) or not 0 < qty <= LIMIT:
            issue("O4", f"Quantity must be a whole number from 1 to {LIMIT}, got {qty!r}", i)
            qty = None

        if item is None:
            continue

        catalog_price = price_of(item.get("price"))
        if catalog_price is None or catalog_price != cents(catalog_price):
            # a price finer than a cent would make unit prices and totals ambiguous: stop, do not round
            raise ValueError(f"Reference data: the catalog price of {sku} is not an amount with at most two decimals")
        stated = line.get("unit_price")
        if stated is not None:
            stated_price = price_of(stated)  # compared as written: 0.115 is not 0.12
            if stated_price is None:
                issue("O5", f"Stated price is not a readable amount: {stated!r}", i)
            elif stated_price != catalog_price:
                issue("O5", f"Stated price {shown(stated_price)} differs from catalog price "
                            f"{shown(catalog_price)} for {sku}", i)

        if qty is not None:
            available = stock.get(sku, 0)
            ordered[sku] = ordered.get(sku, 0) + qty  # an item on several lines is counted together
            if ordered[sku] > available:
                issue("O6", f"Only {available} of {ordered[sku]} {sku} in stock", i)
            line_total = cents(catalog_price * qty)
            total += line_total
            computed_lines.append({"line": i, "sku": sku, "qty": qty,
                                   "unit_price": shown(catalog_price), "line_total": str(line_total)})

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
        order = json.load(f, parse_float=Decimal)  # prices as written, never as binary floats
    with open(args.reference, encoding="utf-8") as f:
        reference = json.load(f)

    try:
        result = validate(order, reference, date.fromisoformat(args.today))
    except ValueError as error:  # unusable reference data or date: no result is better than a wrong one
        print(f"Not checked: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
