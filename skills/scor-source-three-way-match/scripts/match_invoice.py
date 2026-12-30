"""Match a supplier invoice against its purchase order and goods receipts (SCOR Source).

Deterministic: same input, same output. Standard library only.
Money is handled as Decimal and returned as strings, never as floats.

Usage:
    python match_invoice.py invoice.json --reference ../examples/reference_data.json

Exit code 0: the invoice was checked (status `ok` or `needs_review`).
Exit code 2: the input or the reference data could not be used; nothing was checked.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal, localcontext

CENT = Decimal("0.01")
LIMIT = 1_000_000_000  # upper limit for quantities and amounts
PLAIN_NUMBER = re.compile(r"[0-9]{1,10}(\.[0-9]{1,10})?")  # at most 10 digits before and 10 after the point
PRECISION = 60  # enough digits for every product and sum of such numbers to be exact
LABEL = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"
DOMAIN = re.compile(rf"{LABEL}(\.{LABEL})+")  # an email domain in lower case: ASCII letters, digits, hyphens, dots


def to_decimal(value) -> Decimal | None:
    """A plain decimal from 0 to LIMIT given as a string, or None if the value is missing or unreadable.

    Only strings are read: a JSON number may already have been through a float.
    """
    if not isinstance(value, str):
        return None
    shown = value.strip()
    if not PLAIN_NUMBER.fullmatch(shown):
        return None
    number = Decimal(shown)
    return number if number <= LIMIT else None


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def plain(value: Decimal) -> str:
    """The number in plain notation: 0.0000001, never 1E-7."""
    return format(value, "f")


def whole(value) -> int | None:
    """A whole number from 1 to LIMIT, or None."""
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= LIMIT:
        return value
    return None


def text(value) -> str | None:
    """A non-blank string, trimmed, or None."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def key(value: str) -> str:
    return value.strip().upper()


# --- Reference data: checked in full before any invoice is looked at.
# Anything unusable stops the script; it is never skipped.

def fail(message: str):
    raise ValueError(f"Reference data: {message}")


def need_id(value, what: str) -> str:
    """An identifier as stored: a non-blank string without surrounding spaces."""
    if not isinstance(value, str) or not value or value != value.strip():
        fail(f"{what} is not a usable identifier: {value!r}")
    return value


def need_lines(document, what: str, with_price: bool) -> dict[str, dict]:
    lines = document.get("lines")
    if not isinstance(lines, list) or not lines:
        fail(f"{what} has no lines")
    by_sku: dict[str, dict] = {}
    for line in lines:
        if not isinstance(line, dict):
            fail(f"{what} has a line that is not an object")
        sku = need_id(line.get("sku"), f"an item code in {what}")
        qty = whole(line.get("qty"))
        if qty is None:
            fail(f"{what} has an unreadable quantity for {sku}: {line.get('qty')!r}")
        entry = by_sku.setdefault(sku, {"qty": 0})
        entry["qty"] += qty
        if with_price:
            if "unit_price" in entry:
                fail(f"{what} lists {sku} on more than one line")
            price = to_decimal(line.get("unit_price"))
            if price is None:
                fail(f"{what} has an unreadable unit price for {sku}: {line.get('unit_price')!r}")
            entry["unit_price"] = price
    return by_sku


def need_dict(value, what: str) -> dict:
    if not isinstance(value, dict):
        fail(f"{what} must be an object")
    return value


def need_list(value, what: str) -> list:
    if not isinstance(value, list):
        fail(f"{what} must be a list")
    return value


def load_reference(reference) -> dict:
    need_dict(reference, "the file")
    tolerance = to_decimal(reference.get("price_tolerance_percent", "0"))
    if tolerance is None:
        fail("price_tolerance_percent is not a number")
    if tolerance > 100:
        fail("price_tolerance_percent is above 100")

    suppliers: dict[str, str] = {}  # supplier id -> the email domain its invoices come from, in lower case
    domains: set[str] = set()
    for supplier_id, supplier in need_dict(reference.get("suppliers"), "suppliers").items():
        what = f"supplier {need_id(supplier_id, 'a supplier id')}"
        domain = need_id(need_dict(supplier, what).get("email_domain"), f"the email domain of {what}")
        if not domain.isascii() or not DOMAIN.fullmatch(domain.lower()):
            fail(f"the email domain of {what} is not a plain domain name: {domain!r}")
        domain = domain.lower()
        if domain in domains:
            fail(f"the email domain {domain} is recorded for more than one supplier")
        domains.add(domain)
        suppliers[supplier_id] = domain

    orders: dict[str, dict] = {}
    for po_number, po in need_dict(reference.get("purchase_orders"), "purchase_orders").items():
        what = f"purchase order {need_id(po_number, 'a purchase order number')}"
        need_dict(po, what)
        supplier_id = need_id(po.get("supplier_id"), f"the supplier of {what}")
        if supplier_id not in suppliers:
            fail(f"{what} names an unknown supplier: {supplier_id!r}")
        orders[po_number] = {"supplier_id": supplier_id,
                             "currency": need_id(po.get("currency"), f"the currency of {what}"),
                             "lines": need_lines(po, what, with_price=True),
                             "received": {}, "invoiced": {}}

    def add_quantities(documents, label: str, target: str) -> None:
        for document in need_list(documents, label):
            need_dict(document, f"an entry of {label}")
            po_number = need_id(document.get("po_number"), f"the purchase order number of an entry of {label}")
            if po_number not in orders:
                fail(f"an entry of {label} names an unknown purchase order: {po_number!r}")
            totals = orders[po_number][target]
            for sku, line in need_lines(document, f"an entry of {label} for {po_number}", with_price=False).items():
                if sku not in orders[po_number]["lines"]:
                    fail(f"an entry of {label} names {sku!r}, which is not on purchase order {po_number}")
                totals[sku] = totals.get(sku, 0) + line["qty"]

    # Both lists are required: a missing list would read as "nothing received" or "nothing recorded".
    receipts = reference.get("goods_receipts")
    add_quantities(receipts, "goods_receipts", "received")
    receipt_ids = set()
    for document in receipts:
        receipt_id = need_id(document.get("receipt_id"), "the id of a goods receipt")
        if key(receipt_id) in receipt_ids:
            fail(f"goods receipt {receipt_id} is listed more than once")
        receipt_ids.add(key(receipt_id))

    posted = reference.get("posted_invoices")
    add_quantities(posted, "posted_invoices", "invoiced")
    numbers = set()
    for document in posted:
        supplier_id = need_id(document.get("supplier_id"), "the supplier of a recorded invoice")
        if supplier_id != orders[document["po_number"]]["supplier_id"]:
            fail(f"a recorded invoice for {document['po_number']} is filed under another supplier than the order's")
        number = (supplier_id, key(need_id(document.get("invoice_number"), "the number of a recorded invoice")))
        if number in numbers:
            fail(f"recorded invoice {document['invoice_number']} of supplier {supplier_id} is listed more than once")
        numbers.add(number)

    return {"tolerance": tolerance, "suppliers": suppliers, "orders": orders, "posted_numbers": numbers}


# --- The match

def match(invoice: dict, reference: dict) -> dict:
    with localcontext() as context:
        context.prec = PRECISION  # no intermediate rounding: each amount is rounded once, by cents()
        return _match(invoice, reference)


def _match(invoice: dict, reference: dict) -> dict:
    ref = load_reference(reference)
    if not isinstance(invoice, dict):
        raise ValueError("The invoice must be a JSON object")
    issues: list[dict] = []

    def issue(rule: str, message: str, line: int | None = None) -> None:
        entry = {"rule": rule, "message": message}
        if line is not None:
            entry["line"] = line
        issues.append(entry)

    # M1: the supplier
    supplier_id = text(invoice.get("supplier_id"))
    if supplier_id not in ref["suppliers"]:
        issue("M1", f"Unknown supplier: {invoice.get('supplier_id')!r}")
        supplier_id = None

    # M14: the message came from the supplier's own email domain. Not checked when the
    # supplier is unknown (M1). The recorded domain is not put in the message.
    if supplier_id is not None:
        sender = invoice.get("sender_domain")
        sender = sender.strip(" ") if isinstance(sender, str) else None
        if not sender:
            issue("M14", f"No sender domain is given, so nothing confirms that the invoice comes from supplier {supplier_id}")
        elif not sender.isascii() or sender.lower() != ref["suppliers"][supplier_id]:
            issue("M14", f"The sender's domain {sender!r} is not the domain recorded for supplier {supplier_id}")

    # M2: the purchase order, and that it is this supplier's. One message for
    # both cases, so the result does not reveal another supplier's order number.
    po_number = text(invoice.get("po_number"))
    po = ref["orders"].get(po_number) if po_number else None
    if po is None or supplier_id is None or po["supplier_id"] != supplier_id:
        issue("M2", f"No purchase order {invoice.get('po_number')!r} placed with supplier {supplier_id!r}")
        po = None  # never compare with, or report, another supplier's order

    # M3: the invoice number
    invoice_number = text(invoice.get("invoice_number"))
    if invoice_number is None:
        issue("M3", "The invoice has no readable invoice number")
    elif (supplier_id, key(invoice_number)) in ref["posted_numbers"]:
        issue("M3", f"Invoice {invoice_number} from supplier {supplier_id} is already recorded")

    # M4: lines
    lines = invoice.get("lines")
    if not isinstance(lines, list) or not lines:
        issue("M4", "The invoice has no lines")
        lines = []

    po_lines = po["lines"] if po else {}
    received = po["received"] if po else {}
    invoiced = dict(po["invoiced"]) if po else {}

    invoice_total = Decimal("0.00")
    computed_lines = []
    po_quantities: dict[str, int] = {}  # per item, the quantity of the computed lines
    groups: dict[str | None, dict] = {}  # the computed lines of each item
    all_computed = True
    all_on_po = po is not None

    for i, line in enumerate(lines, start=1):
        if not isinstance(line, dict):
            line = {}
        sku = text(line.get("sku"))
        qty = whole(line.get("qty"))
        price = to_decimal(line.get("unit_price"))
        po_line = po_lines.get(sku) if sku else None

        if po is not None and po_line is None:
            issue("M5", f"{line.get('sku')!r} is not on purchase order {po_number}", i)
        if qty is None:
            issue("M6", f"Quantity must be a whole number from 1 to {LIMIT}, got {line.get('qty')!r}", i)
        if price is None:
            issue("M7", f"The invoice states no readable unit price for {line.get('sku')!r}", i)

        po_price = po_line["unit_price"] if po_line else None
        if price is not None and po_price is not None and abs(price - po_price) * 100 > po_price * ref["tolerance"]:
            issue("M7", f"Invoiced price {plain(price)} differs from purchase order price {plain(po_price)} for {sku}", i)

        if qty is not None and po_line is not None:
            invoiced[sku] = invoiced.get(sku, 0) + qty
            got = received.get(sku, 0)
            if invoiced[sku] > got:
                issue("M8", f"{invoiced[sku]} {sku} invoiced so far, only {got} received", i)
            if invoiced[sku] > po_line["qty"]:
                issue("M9", f"{invoiced[sku]} {sku} invoiced so far, only {po_line['qty']} ordered", i)

        if qty is None or price is None:
            all_computed = False
            continue
        line_total = cents(price * qty)
        invoice_total += line_total
        # M11, per line: an amount the invoice states for the line must be the computed one.
        if line.get("line_total") is not None:
            stated_line = to_decimal(line.get("line_total"))
            if stated_line is None:
                issue("M11", f"Stated line amount is not a readable amount: {line.get('line_total')!r}", i)
            elif stated_line != line_total:
                issue("M11", f"Stated line amount {plain(stated_line)} differs from the computed {line_total}", i)
        entry = {"line": i, "sku": sku, "qty": qty, "unit_price": plain(price), "line_total": str(line_total),
                 "po_unit_price": None, "po_line_total": None}
        if po_price is not None:
            po_quantities[sku] = po_quantities.get(sku, 0) + qty
            entry["po_unit_price"] = plain(po_price)
            entry["po_line_total"] = str(cents(po_price * qty))
        else:
            all_on_po = False
        computed_lines.append(entry)
        group = groups.setdefault(sku, {"exact": Decimal(0), "sum": Decimal("0.00"), "lines": 0})
        group["exact"] += price * qty
        group["sum"] += line_total
        group["lines"] += 1
        group["last"] = i

    # M7, second part: an item split over several lines must not cost more than the same
    # lines rounded once, together. Rounding each line up could otherwise add up to half a
    # cent per line. Lines are grouped by item only, so different prices do not hide it.
    for sku, group in groups.items():
        together = cents(group["exact"])
        if group["lines"] > 1 and group["sum"] > together:
            issue("M7", f"The {group['lines']} lines for {sku!r} add up to {group['sum']}, "
                        f"more than the same lines rounded once ({together})", group["last"])

    # The order side is computed once per item, on the summed quantity.
    po_total = sum((cents(po_lines[sku]["unit_price"] * qty) for sku, qty in po_quantities.items()), Decimal("0.00"))

    # M10: currency. `null` means the invoice states none; anything else must be readable.
    currency = text(invoice.get("currency"))
    if invoice.get("currency") is not None and currency is None:
        issue("M10", f"Invoice currency is not readable: {invoice.get('currency')!r}")
    elif po is not None and currency is not None and currency != po["currency"]:
        issue("M10", f"Invoice currency {currency} differs from purchase order currency {po['currency']}")

    # M11: the total the supplier states. Only checked when every line could be computed.
    stated = invoice.get("net_total")
    if stated is not None and all_computed:
        stated_total = to_decimal(stated)
        if stated_total is None:
            issue("M11", f"Stated net total is not a readable amount: {stated!r}")
        elif stated_total != invoice_total:
            issue("M11", f"Stated net total {plain(stated_total)} differs from the computed total {invoice_total}")

    # M13: what the extraction says about requests in the text. Only an explicit `false` passes.
    flag = invoice.get("instruction_in_text")
    if flag is True:
        issue("M13", "The text contains a request or an instruction beyond this invoice (for example a change of "
                     "bank account or a request to skip a check). A person must read it; it is not acted on")
    elif flag is not False:
        issue("M13", f"instruction_in_text must be true or false, got {flag!r}")

    # M12: totals come from this script only
    comparable = all_on_po and all_computed and bool(computed_lines)
    return {
        "status": "ok" if not issues else "needs_review",
        "issues": issues,
        "lines": computed_lines,
        "invoice_total": str(invoice_total),
        "po_total": str(po_total) if comparable else None,
        "difference": str(invoice_total - po_total) if comparable else None,
        "currency": po["currency"] if po else currency,
    }


def unique_keys(pairs: list[tuple]) -> dict:
    """Refuse a JSON object that gives the same key twice: one of the two values would be dropped."""
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"the key {name!r} appears twice in one JSON object")
        result[name] = value
    return result


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("invoice")
    parser.add_argument("--reference", required=True)
    args = parser.parse_args(argv)

    try:
        with open(args.invoice, encoding="utf-8-sig") as f:  # accepts a byte-order mark
            invoice = json.load(f, object_pairs_hook=unique_keys)
        with open(args.reference, encoding="utf-8-sig") as f:
            reference = json.load(f, object_pairs_hook=unique_keys)
        result = match(invoice, reference)
    except (OSError, ValueError, RecursionError) as exc:  # json.JSONDecodeError is a ValueError
        print(f"Not checked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
