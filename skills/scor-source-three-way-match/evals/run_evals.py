"""Eval runner for the scor-source-three-way-match skill.

Two levels:

1. Script check (no AI needed): runs the matching script on each case's
   expected invoice and checks that it finds exactly the expected rules and
   computes the expected totals. It also checks that every rule ID is
   exercised by at least one case. The edge checks then feed it a list of
   malformed invoices and malformed reference data and require that none
   comes back as `ok`, and a few boundary invoices with the exact rules
   expected; the list is in this file and is not exhaustive.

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
FIELDS = ("supplier_id", "invoice_number", "po_number", "currency", "net_total")
AMOUNTS = ("net_total",)
TOTALS = ("invoice_total", "po_total", "difference")
# M12 (totals are computed by the script) is exercised by the totals asserted in every case.
RULES = [f"M{n}" for n in range(1, 12)]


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
    return sorted(((l.get("sku"), l.get("qty"), amount(l.get("unit_price"))) for l in invoice.get("lines") or []), key=repr)


GOOD = {"supplier_id": "S-2003", "invoice_number": "AC-1", "po_number": "PO-5003", "currency": "CHF",
        "lines": [{"sku": "SOLVENT-5L", "qty": 40, "unit_price": "12.75"}], "net_total": "510.00"}
BAD_LINE = {"sku": "SOLVENT-5L", "qty": 40, "unit_price": "12.75"}

CARTONS = {"supplier_id": "S-2002", "invoice_number": "R-2026-200", "po_number": "PO-5002", "currency": "EUR",
           "lines": [{"sku": "CARTON-A4", "qty": 200, "unit_price": "0.35"}], "net_total": "70.00"}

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


def check_edges(reference: dict) -> int:
    failures = 0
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
    total = len(EDGE_INVOICES) + len(edge_errors(reference)) + len(command_line)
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
    print("Rule coverage: " + ("every rule M1 to M11 is exercised" if not missing else f"no case for {missing}") + "\n")
    edge_failures = check_edges(reference)
    return 1 if failures or missing or edge_failures else 0


def check_agent(cases: list[dict], reference: dict, outputs_path: Path) -> int:
    outputs = {o["id"]: o["invoice"] for o in load_jsonl(outputs_path)}
    field_hits = {f: 0 for f in FIELDS}
    lines_hits = outcome_hits = full_hits = 0

    for case in cases:
        got = outputs.get(case["id"])
        if got is None:
            print(f"MISSING {case['id']}")
            continue
        exp = case["expected_invoice"]
        wrong = [f for f in FIELDS
                 if (amount(got.get(f)) != amount(exp.get(f)) if f in AMOUNTS else got.get(f) != exp.get(f))]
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

    cases = load_jsonl(CASES)
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if args.check_script:
        return check_script(cases, reference)
    return check_agent(cases, reference, args.outputs)


if __name__ == "__main__":
    sys.exit(main())
