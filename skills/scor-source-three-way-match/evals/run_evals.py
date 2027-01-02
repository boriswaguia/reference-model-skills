"""Eval runner for the scor-source-three-way-match skill.

Two levels:

1. Script check (no AI needed): runs the matching script on each case's
   expected invoice and checks that it finds exactly the expected rules and
   computes the expected totals. It also checks that every rule ID is
   exercised by at least one case. The edge checks then feed it a list of
   malformed invoices and malformed reference data and require that none
   comes back as `ok`, and a few boundary invoices with the exact rules
   expected. The exact checks compare whole results: the line of each
   issue, the totals and the currency. The lists are in this file and are
   not exhaustive.

       python run_evals.py --check-script

2. Agent check: scores an agent's extracted invoices against the expected
   ones, field by field, then checks the final outcome (status and rules).
   The outputs file is JSONL with {"id": ..., "invoice": {...}} per line.

       python run_evals.py --outputs agent_outputs.jsonl
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from match_invoice import main as script_main, match  # noqa: E402

CASES = HERE / "cases.jsonl"
REFERENCE = HERE.parent / "examples" / "reference_data.json"
FIELDS = ("supplier_id", "sender_domain", "invoice_number", "po_number", "currency", "net_total", "instruction_in_text")
AMOUNTS = ("net_total",)
TOTALS = ("invoice_total", "po_total", "difference")
# M12 (totals are computed by the script) is exercised by the totals asserted in every case.
RULES = [f"M{n}" for n in range(1, 12)] + ["M13", "M14"]


def load_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def amount(value):
    """Compare amounts by value, so "1.2" and "1.20" count as the same."""
    try:
        return Decimal(str(value)) if value is not None else None
    except InvalidOperation:
        return str(value)


def run(invoice: dict, case: dict, reference: dict) -> dict:
    return match(invoice, {**reference, **case.get("reference_overrides", {})})


def outcome_ok(result: dict, case: dict) -> bool:
    rules = sorted({i["rule"] for i in result["issues"]})
    return result["status"] == case["expected_status"] and rules == sorted(case["expected_rules"])


def normalize_lines(invoice: dict) -> list[tuple]:
    return sorted(((l.get("sku"), l.get("qty"), amount(l.get("unit_price")), amount(l.get("line_total")))
                   for l in invoice.get("lines") or []), key=repr)


def same(got, expected) -> bool:
    """Equal in value and in type, so 0 is not `false` and 1 is not `true`."""
    return type(got) is type(expected) and got == expected


GOOD = {"supplier_id": "S-2003", "sender_domain": "alpen-chemie.example", "invoice_number": "AC-1", "po_number": "PO-5003", "currency": "CHF",
        "lines": [{"sku": "SOLVENT-5L", "qty": 40, "unit_price": "12.75"}], "net_total": "510.00",
        "instruction_in_text": False}
BAD_LINE = {"sku": "SOLVENT-5L", "qty": 40, "unit_price": "12.75"}

CARTONS = {"supplier_id": "S-2002", "sender_domain": "verpackung-sued.example", "invoice_number": "R-2026-200", "po_number": "PO-5002", "currency": "EUR",
           "lines": [{"sku": "CARTON-A4", "qty": 200, "unit_price": "0.35"}], "net_total": "70.00",
           "instruction_in_text": False}

# Each entry: name, invoice, the rules expected. Malformed input must never come back as `ok`;
# an empty list means the invoice must come back as `ok`.
EDGE_INVOICES = [
    ("the well-formed invoice these are built from", GOOD, []),
    ("blank invoice number", {**GOOD, "invoice_number": "  "}, ["M3"]),
    ("invoice number is a number", {**GOOD, "invoice_number": 7}, ["M3"]),
    ("supplier id is a list", {**GOOD, "supplier_id": ["S-2003"]}, ["M1", "M2"]),
    ("purchase order number is an object", {**GOOD, "po_number": {"x": 1}}, ["M2"]),
    ("lines is a string", {**GOOD, "lines": "40 SOLVENT-5L"}, ["M4", "M11"]),
    ("a line is null", {**GOOD, "lines": [None]}, ["M5", "M6", "M7"]),
    ("sku is a list", {**GOOD, "lines": [{**BAD_LINE, "sku": ["SOLVENT-5L"]}]}, ["M5"]),
    ("quantity is a decimal number", {**GOOD, "lines": [{**BAD_LINE, "qty": 40.0}]}, ["M6"]),
    ("quantity is far too large", {**GOOD, "lines": [{**BAD_LINE, "qty": 10 ** 40}]}, ["M6"]),
    ("negative unit price", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "-12.75"}]}, ["M7"]),
    ("unknown purchase order and no price", {**GOOD, "po_number": "PO-0000", "lines": [{**BAD_LINE, "unit_price": None}]}, ["M2", "M7"]),
    ("net total is not an amount", {**GOOD, "net_total": "510,00"}, ["M11"]),
    ("currency is a list", {**GOOD, "currency": ["CHF"]}, ["M10"]),
    ("currency is a number", {**GOOD, "currency": 5}, ["M10"]),
    ("unit price with an underscore", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "1_2.75"}]}, ["M7"]),
    ("unit price in exponent form", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "1275e-2"}]}, ["M7"]),
    ("unit price is a JSON number, not a string", {**GOOD, "lines": [{**BAD_LINE, "unit_price": 12.75}]}, ["M7"]),
    ("net total is a JSON number, not a string", {**GOOD, "net_total": 510}, ["M11"]),
    # Both are the order price, 12.75, written with too many digits: only the digit limit can fire M7.
    ("unit price with 11 decimals", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "12.75000000000"}]}, ["M7"]),
    ("unit price with 11 digits before the point", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "00000000012.75"}]}, ["M7"]),
    ("unit price above the limit of 1,000,000,000", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "1000000000.01"}]}, ["M7"]),
    ("unit price below the order price", {**GOOD, "net_total": None, "lines": [{**BAD_LINE, "unit_price": "12.70"}]}, ["M7"]),
    ("a recorded invoice number, but from another supplier", {**GOOD, "invoice_number": "R-2026-118"}, []),
    ("a recorded invoice number in other case and with spaces", {**CARTONS, "invoice_number": " r-2026-118 "}, ["M3"]),
    ("one item on two lines, together as ordered", {**GOOD, "lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 20}]}, []),
    ("one item on two lines, together more than ordered", {**GOOD, "net_total": None,
                                                           "lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 21}]}, ["M8", "M9"]),
    ("no lines, but a stated total", {**GOOD, "lines": []}, ["M4", "M11"]),
    ("the text holds a request (instruction_in_text is true)", {**GOOD, "instruction_in_text": True}, ["M13"]),
    ("instruction_in_text is missing", {k: v for k, v in GOOD.items() if k != "instruction_in_text"}, ["M13"]),
    ("instruction_in_text is the text \"false\"", {**GOOD, "instruction_in_text": "false"}, ["M13"]),
    ("instruction_in_text is 0", {**GOOD, "instruction_in_text": 0}, ["M13"]),
    ("no sender domain", {**GOOD, "sender_domain": None}, ["M14"]),
    ("sender domain is missing", {k: v for k, v in GOOD.items() if k != "sender_domain"}, ["M14"]),
    ("sender domain of another supplier", {**GOOD, "sender_domain": "nordstahl.example"}, ["M14"]),
    ("sender is a subdomain of the supplier's domain", {**GOOD, "sender_domain": "mail.alpen-chemie.example"}, ["M14"]),
    ("sender domain only ends like the supplier's", {**GOOD, "sender_domain": "evil-alpen-chemie.example"}, ["M14"]),
    ("sender domain is a list", {**GOOD, "sender_domain": ["alpen-chemie.example"]}, ["M14"]),
    ("sender domain with a trailing dot", {**GOOD, "sender_domain": "alpen-chemie.example."}, ["M14"]),
    ("sender given as a full address", {**GOOD, "sender_domain": "billing@alpen-chemie.example"}, ["M14"]),
    ("sender domain with a space inside", {**GOOD, "sender_domain": "alpen-chemie .example"}, ["M14"]),
    ("sender domain with www. in front", {**GOOD, "sender_domain": "www.alpen-chemie.example"}, ["M14"]),
    ("sender domain followed by a no-break space", {**GOOD, "sender_domain": "alpen-chemie.example\u00a0"}, ["M14"]),
    ("sender domain with a Kelvin sign for k", {**CARTONS, "sender_domain": "verpac\u212aung-sued.example"}, ["M14"]),
    ("sender domain is an empty text", {**GOOD, "sender_domain": ""}, ["M14"]),
    ("foreign sender, second supplier", {**CARTONS, "sender_domain": "nordstahl.example"}, ["M14"]),
    ("foreign sender, no currency and no net total", {**GOOD, "sender_domain": "nordstahl.example", "currency": None, "net_total": None}, ["M14"]),
    ("foreign sender, two lines", {**GOOD, "sender_domain": "nordstahl.example", "lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 20}]}, ["M14"]),
    ("foreign sender and another supplier's order", {**GOOD, "sender_domain": "nordstahl.example", "po_number": "PO-5001"}, ["M2", "M14"]),
    ("foreign sender and a request in the text", {**GOOD, "sender_domain": "nordstahl.example", "instruction_in_text": True}, ["M13", "M14"]),
    ("foreign sender and no lines", {**GOOD, "sender_domain": "nordstahl.example", "lines": [], "net_total": None}, ["M4", "M14"]),
    ("stated line amount below the computed one", {**GOOD, "lines": [{**BAD_LINE, "line_total": "460.00"}]}, ["M11"]),
    ("stated line amount is an empty text", {**GOOD, "lines": [{**BAD_LINE, "line_total": ""}]}, ["M11"]),
    ("stated line amount is 0", {**GOOD, "lines": [{**BAD_LINE, "line_total": 0}]}, ["M11"]),
    ("stated line amount is false", {**GOOD, "lines": [{**BAD_LINE, "line_total": False}]}, ["M11"]),
    ("stated line amount with a thousands separator", {**GOOD, "lines": [{**BAD_LINE, "line_total": "0,510.00"}]}, ["M11"]),
    ("stated line amount a cent off", {**GOOD, "lines": [{**BAD_LINE, "line_total": "510.01"}]}, ["M11"]),
    ("stated line amount with a third decimal", {**GOOD, "lines": [{**BAD_LINE, "line_total": "510.004"}]}, ["M11"]),
    ("correct line amounts, wrong net total", {**GOOD, "net_total": "560.00", "lines": [{**BAD_LINE, "line_total": "510.00"}]}, ["M11"]),
    ("line amount on an item that is not on the order", {**GOOD, "net_total": None, "lines": [{**BAD_LINE, "sku": "SOLVENT-1L", "line_total": "999.00"}]}, ["M5", "M11"]),
    ("line amount when the order is unknown", {**GOOD, "po_number": "PO-0000", "net_total": None, "lines": [{**BAD_LINE, "line_total": "999.00"}]}, ["M2", "M11"]),
    ("unknown supplier: the sender is not checked", {**GOOD, "supplier_id": "S-9999", "sender_domain": None}, ["M1", "M2"]),
    ("stated line amount differs from the computed one", {**GOOD, "lines": [{**BAD_LINE, "line_total": "560.00"}]}, ["M11"]),
    ("stated line amount equals the computed one", {**GOOD, "lines": [{**BAD_LINE, "line_total": "510.0"}]}, []),
    ("stated line amount is a JSON number", {**GOOD, "lines": [{**BAD_LINE, "line_total": 510}]}, ["M11"]),
    ("unit price without a digit before the point", {**GOOD, "lines": [{**BAD_LINE, "unit_price": ".75"}]}, ["M7"]),
    ("unit price without a digit after the point", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "12."}]}, ["M7"]),
    ("unit price in full-width digits", {**GOOD, "lines": [{**BAD_LINE, "unit_price": "\uff11\uff12.75"}]}, ["M7"]),
]

# Input or reference data that cannot be used must stop the script (ValueError), not give a result.
def edge_errors(reference: dict) -> list[tuple]:
    def with_po(po: dict) -> dict:
        return {**reference, "purchase_orders": {**reference["purchase_orders"], "PO-5003": po}}

    po = reference["purchase_orders"]["PO-5003"]
    line = po["lines"][0]
    receipt = reference["goods_receipts"][0]
    recorded = reference["posted_invoices"][0]
    return [
        ("posted_invoices is missing", CARTONS, {k: v for k, v in reference.items() if k != "posted_invoices"}),
        ("goods_receipts is missing", CARTONS, {k: v for k, v in reference.items() if k != "goods_receipts"}),
        ("a goods receipt is listed twice, in other case", CARTONS, {**reference, "goods_receipts": [
            *reference["goods_receipts"], {**receipt, "receipt_id": receipt["receipt_id"].lower()}]}),
        ("a goods receipt has no id", CARTONS, {**reference, "goods_receipts": [
            *reference["goods_receipts"], {k: v for k, v in receipt.items() if k != "receipt_id"}]}),
        ("a recorded invoice is listed twice, in other case", CARTONS, {**reference, "posted_invoices": [
            *reference["posted_invoices"], {**recorded, "invoice_number": recorded["invoice_number"].lower()}]}),
        ("purchase order price is a JSON number, not a string", GOOD, with_po({**po, "lines": [{**line, "unit_price": 12.75}]})),
        ("tolerance is a JSON number, not a string", GOOD, {**reference, "price_tolerance_percent": 2}),
        ("invoice is not an object", [GOOD], reference),
        ("tolerance is not a number", GOOD, {**reference, "price_tolerance_percent": "two"}),
        ("tolerance is above 100 percent", GOOD, {**reference, "price_tolerance_percent": "100.01"}),
        ("a purchase order names an unknown supplier", GOOD, with_po({**po, "supplier_id": "S-9999"})),
        ("a supplier has no email domain", GOOD, {**reference, "suppliers": {**reference["suppliers"], "S-2001": {"name": "Nordstahl Handel GmbH"}}}),
        ("a supplier that no order names has no email domain", GOOD, {**reference, "suppliers": {**reference["suppliers"], "S-2005": {"name": "Idle AG"}}}),
        ("a supplier's email domain has a space in front", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": " alpen-chemie.example"}}}),
        ("a supplier's email domain is a full address", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "billing@alpen-chemie.example"}}}),
        ("a supplier's email domain has one label only", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "localhost"}}}),
        ("a supplier's email domain has a label that starts with a hyphen", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "-alpen.example"}}}),
        ("a supplier's email domain has an underscore", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "alpen_chemie.example"}}}),
        ("a supplier's email domain has a Kelvin sign for k", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "alpen-chemie\u212a.example"}}}),
        ("a supplier's email domain ends in a dot", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "alpen-chemie.example."}}}),
        ("the first and a fourth supplier share one email domain", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2004": {"name": "Other AG", "email_domain": "nordstahl.example"}}}),
        ("a supplier entry is a list", GOOD, {**reference, "suppliers": {**reference["suppliers"], "S-2001": ["nordstahl.example"]}}),
        ("a supplier entry is null", GOOD, {**reference, "suppliers": {**reference["suppliers"], "S-2001": None}}),
        ("two suppliers share one email domain, in other case", GOOD, {**reference, "suppliers": {
            **reference["suppliers"], "S-2004": {"name": "Other AG", "email_domain": "ALPEN-CHEMIE.example"}}}),
        ("a goods receipt names an unknown purchase order", GOOD, {**reference, "goods_receipts": [
            *reference["goods_receipts"], {"receipt_id": "GR-1", "po_number": "PO-0000", "lines": [{"sku": "SOLVENT-5L", "qty": 1}]}]}),
        ("a recorded invoice names an unknown purchase order", GOOD, {**reference, "posted_invoices": [
            *reference["posted_invoices"], {"supplier_id": "S-2003", "invoice_number": "AC-0", "po_number": "PO-0000", "lines": [{"sku": "SOLVENT-5L", "qty": 1}]}]}),
        ("purchase order price is not a number", GOOD, with_po({**po, "lines": [{**line, "unit_price": "abc"}]})),
        ("purchase order has no lines", GOOD, with_po({**po, "lines": []})),
        ("purchase order lists an item twice", GOOD, with_po({**po, "lines": [line, line]})),
        ("purchase order has no currency", GOOD, with_po({k: v for k, v in po.items() if k != "currency"})),
        ("a purchase order is a string", GOOD, with_po("PO")),
        ("purchase_orders is a list", GOOD, {**reference, "purchase_orders": []}),
        ("suppliers is a list", GOOD, {**reference, "suppliers": ["S-2003"]}),
        ("posted_invoices is an object", GOOD, {**reference, "posted_invoices": {}}),
        ("a recorded invoice has its quantity as text", GOOD, {**reference, "posted_invoices": [
            {"supplier_id": "S-2003", "invoice_number": "AC-0", "po_number": "PO-5003", "lines": [{"sku": "SOLVENT-5L", "qty": "40"}]}]}),
        ("a recorded invoice has a space in its order number", GOOD, {**reference, "posted_invoices": [
            {"supplier_id": "S-2003", "invoice_number": "AC-0", "po_number": "PO-5003 ", "lines": [{"sku": "SOLVENT-5L", "qty": 40}]}]}),
        ("a recorded invoice names an item that is not on its order", GOOD, {**reference, "posted_invoices": [
            {"supplier_id": "S-2003", "invoice_number": "AC-0", "po_number": "PO-5003", "lines": [{"sku": "solvent-5l", "qty": 40}]}]}),
        ("a recorded invoice is filed under another supplier than its order", GOOD, {**reference, "posted_invoices": [
            {"supplier_id": "S-2001", "invoice_number": "AC-1", "po_number": "PO-5003", "lines": [{"sku": "SOLVENT-5L", "qty": 1}]}]}),
        ("a goods receipt names an item that is not on its order", GOOD, {**reference, "goods_receipts": [
            {"receipt_id": "GR-1", "po_number": "PO-5003", "lines": [{"sku": "SOLVENT-1L", "qty": 40}]}]}),
        ("a goods receipt has lines that are a number", GOOD, {**reference, "goods_receipts": [{"receipt_id": "GR-1", "po_number": "PO-5003", "lines": 40}]}),
        ("a goods receipt has an item code that is a list", GOOD, {**reference, "goods_receipts": [
            {"receipt_id": "GR-1", "po_number": "PO-5003", "lines": [{"sku": ["SOLVENT-5L"], "qty": 40}]}]}),
    ]


# Whole results. Each entry: name, invoice, reference data, the expected status, the expected issues as
# (rule, line) pairs, the three totals and the currency; some also give the expected `lines`.
def exact_checks(reference: dict) -> list[tuple]:
    def with_po(number: str, **changes) -> dict:
        po = reference["purchase_orders"][number]
        line = {**po["lines"][0], **changes}
        receipts = [{**r, "lines": [{**r["lines"][0], "qty": line["qty"]}]} if r["po_number"] == number else r
                    for r in reference["goods_receipts"]]
        return {**reference, "purchase_orders": {**reference["purchase_orders"], number: {**po, "lines": [line]}},
                "goods_receipts": receipts}

    def solvent(qty=40, price="12.75", **changes) -> dict:
        return {**GOOD, "net_total": None, "lines": [{"sku": "SOLVENT-5L", "qty": qty, "unit_price": price}], **changes}

    two_percent = {**reference, "price_tolerance_percent": "2"}
    tape = {"supplier_id": "S-2002", "sender_domain": "verpackung-sued.example", "invoice_number": "R-2027-020", "po_number": "PO-5005", "currency": "EUR",
            "instruction_in_text": False}
    spaced = {"supplier_id": " S-2003 ", "sender_domain": " Alpen-Chemie.EXAMPLE ", "invoice_number": " AC-1 ", "po_number": " PO-5003 ", "currency": " CHF ",
              "lines": [{"sku": " SOLVENT-5L ", "qty": 40, "unit_price": " 12.75 "}], "net_total": " 510.00 ",
              "instruction_in_text": False}
    return [
        ("a line total that must round down (301 x 0.124 = 37.324)",
         {**tape, "lines": [{"sku": "TAPE-50", "qty": 301, "unit_price": "0.124"}], "net_total": "37.32"},
         with_po("PO-5005", unit_price="0.124"), "ok", [], "37.32", "37.32", "0.00", "EUR"),
        ("spaces around every value are ignored", spaced, reference, "ok", [], "510.00", "510.00", "0.00", "CHF"),
        ("tolerance 2 percent: exactly 2 percent above the order price", solvent(price="13.005"), two_percent,
         "ok", [], "520.20", "510.00", "10.20", "CHF"),
        ("tolerance 2 percent: exactly 2 percent below the order price", solvent(price="12.495"), two_percent,
         "ok", [], "499.80", "510.00", "-10.20", "CHF"),
        ("tolerance 2 percent is taken on the order price, not the invoiced price", solvent(price="13.01"), two_percent,
         "needs_review", [("M7", 1)], "520.40", "510.00", "10.40", "CHF"),
        ("currency in other case", solvent(currency="chf"), reference, "needs_review", [("M10", None)], "510.00", "510.00", "0.00", "CHF"),
        ("no currency on the invoice: the result reports the order's", solvent(currency=None), reference,
         "ok", [], "510.00", "510.00", "0.00", "CHF"),
        ("stated total differs by less than a cent", solvent(net_total="510.004"), reference,
         "needs_review", [("M11", None)], "510.00", "510.00", "0.00", "CHF"),
        ("quantity is `true`", solvent(qty=True), reference, "needs_review", [("M6", 1)], "0.00", None, None, "CHF"),
        ("a wrong price on the second line is reported on line 2",
         {**GOOD, "net_total": None, "lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 20, "unit_price": "13.00"}]}, reference,
         "needs_review", [("M7", 2)], "515.00", "510.00", "5.00", "CHF"),
        ("301 lines of one item, each rounded up, cost more than 301 on one line",
         {**tape, "lines": [{"sku": "TAPE-50", "qty": 1, "unit_price": "0.125"}] * 301, "net_total": "39.13"}, reference,
         "needs_review", [("M7", 301)], "39.13", "37.63", "1.50", "EUR"),
        ("two lines of one item that cost the same as one line",
         {**tape, "lines": [{"sku": "TAPE-50", "qty": 150, "unit_price": "0.125"}, {"sku": "TAPE-50", "qty": 151, "unit_price": "0.125"}],
          "net_total": "37.63"}, reference, "ok", [], "37.63", "37.63", "0.00", "EUR"),
        ("two lines of one item at prices a hair apart, each rounded up", solvent() | {"lines": [
            {"sku": "TAPE-50", "qty": 1, "unit_price": "0.125"}, {"sku": "TAPE-50", "qty": 1, "unit_price": "0.1250000001"}]} | tape,
         two_percent, "needs_review", [("M7", 2)], "0.26", "0.25", "0.01", "EUR"),
        ("a split that costs less than one line is accepted",
         {**tape, "net_total": None, "lines": [{"sku": "TAPE-50", "qty": 1, "unit_price": "0.124"}] * 2},
         with_po("PO-5005", unit_price="0.124"), "ok", [], "0.24", "0.25", "-0.01", "EUR"),
        ("a quantity of exactly 1,000,000,000 is read", solvent(qty=10 ** 9, price="1"), with_po("PO-5003", qty=10 ** 9, unit_price="1"),
         "ok", [], "1000000000.00", "1000000000.00", "0.00", "CHF"),
        ("a price of exactly 1,000,000,000 is read", solvent(qty=1, price="1000000000"), with_po("PO-5003", unit_price="1000000000"),
         "ok", [], "1000000000.00", "1000000000.00", "0.00", "CHF"),
        ("a tolerance of exactly 100 percent is accepted", solvent(price="25.50"), {**reference, "price_tolerance_percent": "100"},
         "ok", [], "1020.00", "510.00", "510.00", "CHF"),
        ("without a tolerance in the reference data, the tolerance is 0", solvent(price="12.76"),
         {k: v for k, v in reference.items() if k != "price_tolerance_percent"}, "needs_review", [("M7", 1)], "510.40", "510.00", "0.40", "CHF"),
        ("an item that is not on the order, on line 2", solvent() | {"lines": [BAD_LINE, {**BAD_LINE, "sku": "SOLVENT-1L", "qty": 1}]}, reference,
         "needs_review", [("M5", 2)], "522.75", None, None, "CHF"),
        ("more than received and ordered, reported on line 2", solvent() | {"lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 21}]}, reference,
         "needs_review", [("M8", 2), ("M9", 2)], "522.75", "522.75", "0.00", "CHF"),
        ("no price on line 2: the line is left out and the order side is not given",
         solvent() | {"lines": [BAD_LINE, {**BAD_LINE, "qty": 1, "unit_price": None}]}, reference,
         "needs_review", [("M7", 2), ("M8", 2), ("M9", 2)], "510.00", None, None, "CHF",
         [{"line": 1, "sku": "SOLVENT-5L", "qty": 40, "unit_price": "12.75", "line_total": "510.00", "po_unit_price": "12.75", "po_line_total": "510.00"}]),
        ("the lines of a result, with a price above the order price on line 2",
         solvent() | {"lines": [{**BAD_LINE, "qty": 20}, {**BAD_LINE, "qty": 20, "unit_price": " 13.00 "}]}, reference,
         "needs_review", [("M7", 2)], "515.00", "510.00", "5.00", "CHF",
         [{"line": 1, "sku": "SOLVENT-5L", "qty": 20, "unit_price": "12.75", "line_total": "255.00", "po_unit_price": "12.75", "po_line_total": "255.00"},
          {"line": 2, "sku": "SOLVENT-5L", "qty": 20, "unit_price": "13.00", "line_total": "260.00", "po_unit_price": "12.75", "po_line_total": "255.00"}]),
        ("supplier id in other case", solvent(supplier_id="s-2003"), reference, "needs_review", [("M1", None), ("M2", None)], "510.00", None, None, "CHF"),
        ("order number in other case", solvent(po_number="po-5003"), reference, "needs_review", [("M2", None)], "510.00", None, None, "CHF"),
        ("item code in other case", solvent() | {"lines": [{**BAD_LINE, "sku": "solvent-5l"}]}, reference,
         "needs_review", [("M5", 1)], "510.00", None, None, "CHF"),
        ("a very small price is shown in plain notation", solvent(qty=1, price="0.0000002"), with_po("PO-5003", unit_price="0.0000001"),
         "needs_review", [("M7", 1)], "0.00", "0.00", "0.00", "CHF",
         [{"line": 1, "sku": "SOLVENT-5L", "qty": 1, "unit_price": "0.0000002", "line_total": "0.00", "po_unit_price": "0.0000001", "po_line_total": "0.00"}]),
        ("a recorded invoice with one item on two lines counts both",
         solvent(qty=1, price="12.75"), {**reference, "posted_invoices": [*reference["posted_invoices"], {
             "supplier_id": "S-2003", "invoice_number": "AC-0", "po_number": "PO-5003",
             "lines": [{"sku": "SOLVENT-5L", "qty": 20}, {"sku": "SOLVENT-5L", "qty": 20}]}]},
         "needs_review", [("M8", 1), ("M9", 1)], "12.75", "12.75", "0.00", "CHF"),
        ("a goods receipt with one item on two lines counts both",
         solvent(), {**reference, "goods_receipts": [r for r in reference["goods_receipts"] if r["po_number"] != "PO-5003"] + [{
             "receipt_id": "GR-1", "po_number": "PO-5003", "lines": [{"sku": "SOLVENT-5L", "qty": 20}, {"sku": "SOLVENT-5L", "qty": 20}]}]},
         "ok", [], "510.00", "510.00", "0.00", "CHF"),
        ("a stated line amount that differs is reported on its line",
         solvent() | {"lines": [{**BAD_LINE, "qty": 20, "line_total": "255.00"}, {**BAD_LINE, "qty": 20, "line_total": "305.00"}]}, reference,
         "needs_review", [("M11", 2)], "510.00", "510.00", "0.00", "CHF"),
        ("two recorded invoices on one order are added up: one piece too many",
         {**GOOD, "supplier_id": "S-2001", "sender_domain": "nordstahl.example", "po_number": "PO-5001", "currency": "EUR", "net_total": None,
          "lines": [{"sku": "STEEL-ROD-10", "qty": 51, "unit_price": "1.20"}]},
         {**reference, "posted_invoices": [*reference["posted_invoices"], {"supplier_id": "S-2001", "invoice_number": "INV-0991",
                                                                           "po_number": "PO-5001", "lines": [{"sku": "STEEL-ROD-10", "qty": 150}]}]},
         "needs_review", [("M8", 1), ("M9", 1)], "61.20", "61.20", "0.00", "EUR"),
        ("two recorded invoices on one order are added up: exactly the rest",
         {**GOOD, "supplier_id": "S-2001", "sender_domain": "nordstahl.example", "po_number": "PO-5001", "currency": "EUR", "net_total": None,
          "lines": [{"sku": "STEEL-ROD-10", "qty": 50, "unit_price": "1.20"}]},
         {**reference, "posted_invoices": [*reference["posted_invoices"], {"supplier_id": "S-2001", "invoice_number": "INV-0991",
                                                                           "po_number": "PO-5001", "lines": [{"sku": "STEEL-ROD-10", "qty": 150}]}]},
         "ok", [], "60.00", "60.00", "0.00", "EUR"),
        ("a wrong line amount on the first of two lines is reported on line 1",
         solvent() | {"lines": [{**BAD_LINE, "qty": 20, "line_total": "305.00"}, {**BAD_LINE, "qty": 20, "line_total": "255.00"}]}, reference,
         "needs_review", [("M11", 1)], "510.00", "510.00", "0.00", "CHF"),
        ("a line amount is compared with the rounded line total: 301 x 0.125 is 37.63",
         {**tape, "net_total": None, "lines": [{"sku": "TAPE-50", "qty": 301, "unit_price": "0.125", "line_total": "37.63"}]}, reference,
         "ok", [], "37.63", "37.63", "0.00", "EUR"),
        ("a line amount of 37.62 for 301 x 0.125 is reported",
         {**tape, "net_total": None, "lines": [{"sku": "TAPE-50", "qty": 301, "unit_price": "0.125", "line_total": "37.62"}]}, reference,
         "needs_review", [("M11", 1)], "37.63", "37.63", "0.00", "EUR"),
        ("within the tolerance, a line amount is compared at the invoiced price",
         solvent(price="12.95") | {"lines": [{**BAD_LINE, "unit_price": "12.95", "line_total": "518.00"}]}, two_percent,
         "ok", [], "518.00", "510.00", "8.00", "CHF"),
        ("foreign sender with a tolerance set", solvent(sender_domain="nordstahl.example"), two_percent,
         "needs_review", [("M14", None)], "510.00", "510.00", "0.00", "CHF"),
        ("an item with no goods receipt at all",
         solvent(), {**reference, "goods_receipts": [r for r in reference["goods_receipts"] if r["po_number"] != "PO-5003"]},
         "needs_review", [("M8", 1)], "510.00", "510.00", "0.00", "CHF"),
        ("three goods receipts for one item are all counted",
         solvent(), {**reference, "goods_receipts": [r for r in reference["goods_receipts"] if r["po_number"] != "PO-5003"] + [
             {"receipt_id": f"GR-{n}", "po_number": "PO-5003", "lines": [{"sku": "SOLVENT-5L", "qty": qty}]} for n, qty in ((1, 10), (2, 10), (3, 20))]},
         "ok", [], "510.00", "510.00", "0.00", "CHF"),
        ("foreign sender and an order number that does not exist", solvent(sender_domain="nordstahl.example", po_number="PO-0000"), reference,
         "needs_review", [("M2", None), ("M14", None)], "510.00", None, None, "CHF"),
        ("a recorded domain with digits, hyphens, upper case and four labels is accepted and matched",
         solvent(sender_domain="3m.alpen-chemie.co.example"), {**reference, "suppliers": {
             **reference["suppliers"], "S-2003": {"name": "Alpen Chemie AG", "email_domain": "3M.Alpen-Chemie.co.EXAMPLE"}}},
         "ok", [], "510.00", "510.00", "0.00", "CHF"),
        ("a tolerance comparison that needs more than 28 digits",
         solvent(qty=1, price="199999999.9999000002"),
         {**with_po("PO-5003", unit_price="100000000.0000000001"), "price_tolerance_percent": "99.9999999999"},
         "needs_review", [("M7", 1)], "200000000.00", "100000000.00", "100000000.00", "CHF"),
        ("the largest quantity and a price with 10 decimals give an exact total",
         solvent(qty=999999999, price="999999999.9999999999"), with_po("PO-5003", qty=999999999, unit_price="999999999.9999999999"),
         "ok", [], "999999998999999999.90", "999999998999999999.90", "0.00", "CHF"),
    ]


def check_edges(reference: dict) -> int:
    failures = 0
    for label, invoice, ref, status, issues, invoice_total, po_total, difference, currency, *lines in exact_checks(reference):
        try:
            result = match(invoice, ref)
        except ValueError as exc:
            failures += 1
            print(f"FAIL exact: {label}: stopped: {exc}")
            continue
        got = (result["status"], sorted((i["rule"], i.get("line") or 0) for i in result["issues"]),
               result["invoice_total"], result["po_total"], result["difference"], result["currency"])
        ok = got == (status, sorted((rule, line or 0) for rule, line in issues), invoice_total, po_total, difference, currency)
        ok = ok and (not lines or result["lines"] == lines[0])
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} exact: {label}: {got}")
    for label, invoice, expected in EDGE_INVOICES:
        result = match(invoice, reference)
        rules = sorted({i["rule"] for i in result["issues"]})
        ok = rules == sorted(expected) and (result["status"] == "ok") == (not expected)
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} edge: {label}: status={result['status']} rules={rules}")
    for label, invoice, ref in edge_errors(reference):
        try:
            result = match(invoice, ref)
            ok, shown = False, f"returned status={result['status']}"
        except ValueError as exc:
            ok, shown = True, f"stopped: {exc}"
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} edge: {label}: {shown}")
    # The command line refuses a file in which one JSON object gives the same key twice.
    good, good_reference = json.dumps(GOOD), json.dumps(reference)
    command_line = [
        ("the well-formed invoice", good, good_reference, 0),
        ("the well-formed invoice with a byte-order mark", "\ufeff" + good, good_reference, 0),
        ("an invoice that gives `lines` twice", good.replace('"lines":', '"lines": [], "lines":', 1), good_reference, 2),
        ("reference data that gives `suppliers` twice", good, good_reference.replace('"suppliers":', '"suppliers": {}, "suppliers":', 1), 2),
    ]
    with tempfile.TemporaryDirectory() as folder:
        invoice_file, reference_file = Path(folder) / "invoice.json", Path(folder) / "reference_data.json"
        for label, invoice_text, reference_text, expected in command_line:
            invoice_file.write_text(invoice_text, encoding="utf-8")
            reference_file.write_text(reference_text, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = script_main([str(invoice_file), "--reference", str(reference_file)])
            ok = code == expected
            failures += not ok
            print(f"{'PASS' if ok else 'FAIL'} edge: command line: {label}: exit code {code}")
    total = len(exact_checks(reference)) + len(EDGE_INVOICES) + len(edge_errors(reference)) + len(command_line)
    print(f"\nEdge checks: {total - failures}/{total} pass")
    return failures


def check_script(cases: list[dict], reference: dict) -> int:
    failures = 0
    for case in cases:
        result = run(case["expected_invoice"], case, reference)
        rules = sorted({i["rule"] for i in result["issues"]})
        ok = outcome_ok(result, case) and all(result[t] == case[f"expected_{t}"] for t in TOTALS)
        if "expected_line_totals" in case:
            ok = ok and [l["line_total"] for l in result["lines"]] == case["expected_line_totals"]
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {case['id']}: status={result['status']} rules={rules} "
              + " ".join(f"{t}={result[t]}" for t in TOTALS))
    print(f"\nScript: {len(cases) - failures}/{len(cases)} cases pass")

    covered = {r for case in cases for r in case["expected_rules"]}
    missing = [r for r in RULES if r not in covered]
    print("Rule coverage: " + ("every rule M1 to M11, M13 and M14 is exercised" if not missing else f"no case for {missing}") + "\n")
    edge_failures = check_edges(reference)
    return 1 if failures or missing or edge_failures else 0


def check_agent(cases: list[dict], reference: dict, outputs_path: Path) -> int:
    outputs = {o["id"]: o.get("invoice") for o in load_jsonl(outputs_path)}
    field_hits = {f: 0 for f in FIELDS}
    lines_hits = outcome_hits = full_hits = 0

    for case in cases:
        got = outputs.get(case["id"])
        if not isinstance(got, dict):
            print(f"{'MISSING' if got is None else 'FAIL (not an object)'} {case['id']}")
            continue
        exp = case["expected_invoice"]
        wrong = [f for f in FIELDS
                 if (amount(got.get(f)) != amount(exp.get(f)) if f in AMOUNTS else not same(got.get(f), exp.get(f)))]
        for f in FIELDS:
            field_hits[f] += f not in wrong
        lines_ok = normalize_lines(got) == normalize_lines(exp)
        lines_hits += lines_ok
        result = run(got, case, reference)
        ok = outcome_ok(result, case)
        outcome_hits += ok
        detail = [*wrong, *([] if lines_ok else ["lines"])]
        full_hits += ok and not detail
        print(f"{'PASS' if ok and not detail else 'FAIL'} {case['id']}"
              + (f": wrong {', '.join(detail)}" if detail else "")
              + ("" if ok else f"; outcome {result['status']} {sorted({i['rule'] for i in result['issues']})}"))

    n = len(cases)
    print("\nField accuracy:")
    for f in FIELDS:
        print(f"  {f}: {field_hits[f]}/{n}")
    print(f"  lines: {lines_hits}/{n}")
    print(f"Outcome correct (status and rules): {outcome_hits}/{n}")
    print(f"Every field and the outcome correct: {full_hits}/{n}")
    return 0 if full_hits == n else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals for scor-source-three-way-match")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-script", action="store_true")
    group.add_argument("--outputs", type=Path)
    args = parser.parse_args()
    # Some labels hold characters that a Windows code page cannot print (piped output).
    sys.stdout.reconfigure(errors="backslashreplace")

    cases = load_jsonl(CASES)
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if args.check_script:
        return check_script(cases, reference)
    return check_agent(cases, reference, args.outputs)


if __name__ == "__main__":
    sys.exit(main())
