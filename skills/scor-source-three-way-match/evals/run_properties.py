"""Property test runner for the three-way match script (scor-source-three-way-match).

Checks the properties P1 to P29 on generated reference data and invoices. The
properties are specified in `properties.md` next to this file; each function
`p01_...` to `p29_...` below carries the sentence of its property as docstring.
The expected behaviour (the oracle) is taken from `properties.md`, `SKILL.md`,
the reference file and the API contract: amounts are recomputed here with
exact fractions and this file's own half-up rounding. One exception: the
pattern for a plain number and the limit of 1,000,000,000 were written after
the first 60 lines of the script had been read, and are the same as there.

Run:
    python run_properties.py                      all properties, 300 trials each
    python run_properties.py --only P07           one property
    python run_properties.py --seed 1 --trials 50
    python run_properties.py --counterexamples out.json

Output: one line per property (`PASS P07 (300 trials)` or
`FAIL P07: <n> counterexamples`, followed by the first counterexample, made
smaller where that is cheap), then `Properties: <passed>/29 pass`.
Exit code 0 only if all properties pass.

Python 3, standard library only. No floats are used for money.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import io
import json
import math
import random
import re
import sys
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from match_invoice import main, match  # noqa: E402

# --------------------------------------------------------------------------
# Oracle helpers (from SKILL.md, properties.md and spec/openapi.yaml)
# --------------------------------------------------------------------------

RULE_IDS = {"M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10", "M11", "M13", "M14"}
AMOUNT_RE = re.compile(r"[0-9]+\.[0-9]{2}\Z")
SIGNED_RE = re.compile(r"-?[0-9]+\.[0-9]{2}\Z")
PLAIN_RE = re.compile(r"[0-9]{1,10}(\.[0-9]{1,10})?\Z")
LIMIT = 1_000_000_000
MISSING = "<field removed>"  # marker: the key is deleted
SKIP = "<precondition not met>"
TALLY = {"checked": 0, "skipped": 0}


def amount(value):
    """A plain decimal amount given as a string, as a Fraction; None if not readable."""
    if not isinstance(value, str):
        return None
    shown = value.strip(" ")
    if not PLAIN_RE.match(shown):
        return None
    number = Fraction(shown)
    return number if number <= LIMIT else None


def quantity(value):
    """A JSON integer from 1 to 1,000,000,000; None otherwise."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= LIMIT:
        return value
    return None


def ident(value):
    """An id (supplier, order, item, currency) with the spaces around it removed; None if not text."""
    if isinstance(value, str):
        shown = value.strip(" ")
        return shown or None
    return None


def cents(value):
    """Round half up to whole cents (value is a non-negative Fraction)."""
    return math.floor(Fraction(value) * 100 + Fraction(1, 2))


def dec_str(value, decimals):
    scaled = Fraction(value) * 10 ** decimals
    assert scaled.denominator == 1 and scaled >= 0
    digits = str(scaled.numerator).rjust(decimals + 1, "0")
    return digits if decimals == 0 else digits[:-decimals] + "." + digits[-decimals:]


def exact_str(value, max_decimals=10):
    """The value in plain notation if it has at most max_decimals decimals, else None."""
    if value < 0:
        return None
    for decimals in range(max_decimals + 1):
        if (Fraction(value) * 10 ** decimals).denominator == 1:
            return dec_str(value, decimals)
    return None


def money(cent_count):
    sign = "-" if cent_count < 0 else ""
    return sign + dec_str(Fraction(abs(cent_count), 100), 2)


def cents_of(text):
    """Whole cents of a result amount such as "12.30" or "-0.05"."""
    return int(Fraction(text) * 100)


def two_dec(value):
    return (Fraction(value) * 100).denominator == 1


def tolerance(ref):
    return amount(ref.get("price_tolerance_percent", "0"))


def usable_order(inv, ref):
    """The order number if the supplier is known and the named order was placed with them."""
    if not isinstance(inv, dict):
        return None
    supplier, order = ident(inv.get("supplier_id")), ident(inv.get("po_number"))
    if supplier is None or supplier not in ref["suppliers"]:
        return None
    if order is None or order not in ref["purchase_orders"]:
        return None
    return order if ref["purchase_orders"][order]["supplier_id"] == supplier else None


def po_state(ref, order):
    """Per item of an order: ordered, price, received so far, invoiced so far."""
    state = {}
    for line in ref["purchase_orders"][order]["lines"]:
        state[line["sku"]] = {"ordered": line["qty"], "price": amount(line["unit_price"]),
                              "price_text": line["unit_price"], "received": 0, "invoiced": 0}
    for receipt in ref["goods_receipts"]:
        if receipt["po_number"] == order:
            for line in receipt["lines"]:
                state[line["sku"]]["received"] += line["qty"]
    for posted in ref["posted_invoices"]:
        if posted["po_number"] == order:
            for line in posted["lines"]:
                state[line["sku"]]["invoiced"] += line["qty"]
    return state


def capacity(entry):
    return min(entry["received"], entry["ordered"]) - entry["invoiced"]


def invoice_lines(inv):
    lines = inv.get("lines") if isinstance(inv, dict) else None
    return lines if isinstance(lines, list) else None


def all_two_decimals(inv, ref):
    for order in ref["purchase_orders"].values():
        for line in order["lines"]:
            price = amount(line["unit_price"])
            if price is None or not two_dec(price):
                return False
    for line in invoice_lines(inv) or []:
        if isinstance(line, dict):
            price = amount(line.get("unit_price"))
            if price is not None and not two_dec(price):
                return False
    return True


# --------------------------------------------------------------------------
# Calling the script
# --------------------------------------------------------------------------

class Escape(Exception):
    """The script did something no property allows here (stop, crash, malformed result)."""

    def __init__(self, kind, description):
        super().__init__(description)
        self.kind = kind
        self.description = description


def outcome(inv, ref):
    """("result", dict), ("stop", message) or ("crash", text). Inputs are passed as copies."""
    try:
        result = match(copy.deepcopy(inv), copy.deepcopy(ref))
    except ValueError as exc:
        return "stop", str(exc)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        return "crash", f"{type(exc).__name__}: {exc}"
    return "result", result


def shape_problems(result):
    """Deviations from the MatchResult shape of spec/openapi.yaml."""
    problems = []
    if not isinstance(result, dict):
        return ["the result is not an object"]
    for key in ("status", "issues", "lines", "invoice_total", "po_total", "difference", "currency"):
        if key not in result:
            problems.append(f"result has no `{key}`")
    if problems:
        return problems
    if result["status"] not in ("ok", "needs_review"):
        problems.append(f"status {result['status']!r}")
    if not isinstance(result["issues"], list):
        return problems + ["`issues` is not a list"]
    for issue in result["issues"]:
        if not isinstance(issue, dict) or not isinstance(issue.get("rule"), str) \
                or not isinstance(issue.get("message"), str):
            problems.append(f"issue without rule or message: {issue!r}")
            continue
        if issue["rule"] not in RULE_IDS:
            problems.append(f"rule id {issue['rule']!r}")
        line = issue.get("line")
        if line is not None and (not isinstance(line, int) or isinstance(line, bool) or line < 1):
            problems.append(f"issue line {line!r}")
    if not isinstance(result["lines"], list):
        return problems + ["`lines` is not a list"]
    for line in result["lines"]:
        if not isinstance(line, dict):
            problems.append("a result line is not an object")
            continue
        for key in ("line", "sku", "qty", "unit_price", "line_total", "po_unit_price", "po_line_total"):
            if key not in line:
                problems.append(f"result line has no `{key}`")
        if any(key not in line for key in ("line", "sku", "qty", "unit_price", "line_total",
                                           "po_unit_price", "po_line_total")):
            continue
        if not isinstance(line["line"], int) or isinstance(line["line"], bool) or line["line"] < 1:
            problems.append(f"result line number {line['line']!r}")
        if not isinstance(line["qty"], int) or isinstance(line["qty"], bool) or line["qty"] < 1:
            problems.append(f"result line qty {line['qty']!r}")
        if not isinstance(line["unit_price"], str):
            problems.append(f"result line unit_price {line['unit_price']!r}")
        if not (isinstance(line["line_total"], str) and AMOUNT_RE.match(line["line_total"])):
            problems.append(f"result line_total {line['line_total']!r}")
        if line["sku"] is not None and not isinstance(line["sku"], str):
            problems.append(f"result line sku {line['sku']!r}")
        if line["po_unit_price"] is not None and not isinstance(line["po_unit_price"], str):
            problems.append(f"po_unit_price {line['po_unit_price']!r}")
        if line["po_line_total"] is not None and not (
                isinstance(line["po_line_total"], str) and AMOUNT_RE.match(line["po_line_total"])):
            problems.append(f"po_line_total {line['po_line_total']!r}")
    if not (isinstance(result["invoice_total"], str) and AMOUNT_RE.match(result["invoice_total"])):
        problems.append(f"invoice_total {result['invoice_total']!r}")
    if result["po_total"] is not None and not (
            isinstance(result["po_total"], str) and AMOUNT_RE.match(result["po_total"])):
        problems.append(f"po_total {result['po_total']!r}")
    if result["difference"] is not None and not (
            isinstance(result["difference"], str) and SIGNED_RE.match(result["difference"])):
        problems.append(f"difference {result['difference']!r}")
    if result["currency"] is not None and not isinstance(result["currency"], str):
        problems.append(f"currency {result['currency']!r}")
    return problems


def need(inv, ref):
    """The result for an input that must give one; raises Escape otherwise."""
    kind, value = outcome(inv, ref)
    if kind == "stop":
        raise Escape("stop where a result is required", f"the script stopped: {value}")
    if kind == "crash":
        raise Escape("exception other than the stop", value)
    problems = shape_problems(value)
    if problems:
        raise Escape("malformed result", "; ".join(problems[:3]))
    return value


def rules(result):
    return [issue["rule"] for issue in result["issues"]]


def rule_set(result):
    return set(rules(result))


def keyed(result):
    return Counter((issue["rule"], issue.get("line")) for issue in result["issues"])


def totals(result):
    return result["invoice_total"], result["po_total"], result["difference"]


def without(result, rule):
    """The result without the issues of one rule and without the status."""
    rest = {key: value for key, value in result.items() if key != "status"}
    rest["issues"] = [issue for issue in result["issues"] if issue["rule"] != rule]
    return rest


def has(result, rule, line=None):
    return any(issue["rule"] == rule and (line is None or issue.get("line") == line)
               for issue in result["issues"])


def diff_keys(first, second):
    return sorted(key for key in set(first) | set(second) if first.get(key) != second.get(key))


def with_field(inv, key, value):
    changed = copy.deepcopy(inv)
    if value == MISSING:
        changed.pop(key, None)
    else:
        changed[key] = value
    return changed


def with_line_field(inv, index, key, value):
    changed = copy.deepcopy(inv)
    if value == MISSING:
        changed["lines"][index].pop(key, None)
    else:
        changed["lines"][index][key] = value
    return changed


def collect(out, check, inv, ref):
    """Run one check; record a counterexample if it fails."""
    try:
        verdict = check(inv, ref)
    except Escape as exc:
        verdict = (exc.kind, exc.description)
    if verdict == SKIP:
        TALLY["skipped"] += 1
        return
    TALLY["checked"] += 1
    if verdict is None:
        return
    entry = {"kind": verdict[0], "description": verdict[1], "invoice": inv, "reference": ref, "_check": check}
    if len(verdict) > 2:
        entry["extra"] = verdict[2]
    out.append(entry)


# --------------------------------------------------------------------------
# Generators
# --------------------------------------------------------------------------

WORDS = ["STEEL-ROD", "CARTON", "TAPE", "SOLVENT", "BOLT", "PLATE", "FILM", "LABEL", "KABEL", "SKID", "HOOK", "MASK"]
SKU_POOL = [f"{word}-{size}" for word in WORDS for size in (5, 10, 50)]
DOMAIN_POOL = ["nordstahl", "verpackung-sued", "alpen-chemie", "kessel-koenig", "skandia-kork",
               "baltik-kette", "mosel-kiste", "rhein-kunststoff"]
CURRENCIES = ["EUR", "CHF", "USD"]
TOLERANCES = ["0", "0", "0", "0", "1", "2", "5", "10", "20", "25", "50", "100", "0.5", "2.5", "12.5"]
JUNK = [None, "", " ", 0, 1, -1, True, False, 1.5, "x", "ZZZ", [], {}, [1], {"a": 1}, "0", 10 ** 12]


def junk(rng):
    """A value of the wrong kind; a fresh copy, so that a later change cannot reach the list."""
    return copy.deepcopy(rng.choice(JUNK))


def gen_price(rng, max_decimals):
    decimals = rng.randint(0, max_decimals)
    scale = 10 ** decimals
    top = rng.choice([1, 1, 20, 200])
    return dec_str(Fraction(rng.randint(1, top * scale), scale), decimals)


def split_number(rng, total, parts):
    """total as a list of `parts` positive integers (fewer if total is small)."""
    parts = min(parts, total)
    cuts = sorted(rng.sample(range(1, total), parts - 1)) if parts > 1 else []
    edges = [0] + cuts + [total]
    return [edges[i + 1] - edges[i] for i in range(len(edges) - 1)]


def gen_reference(rng, max_decimals=4, min_orders=1):
    """Usable reference data in the layout of examples/reference_data.json."""
    while True:
        supplier_ids = [f"S-{number}" for number in rng.sample(range(2001, 2100), rng.randint(1, 4))]
        domains = rng.sample(DOMAIN_POOL, len(supplier_ids))
        suppliers = {sid: {"name": f"Lieferant {sid[2:]} GmbH", "email_domain": domain + ".example"}
                     for sid, domain in zip(supplier_ids, domains)}
        orders, receipts, posted = {}, [], []
        order_numbers = [f"PO-{number}" for number in rng.sample(range(5001, 5100), rng.randint(min_orders, 4))]
        receipt_no, invoice_no = rng.randint(9001, 9500), rng.randint(100, 800)
        for order_number in order_numbers:
            supplier = rng.choice(supplier_ids)
            lines = []
            for sku in rng.sample(SKU_POOL, rng.randint(1, 4)):
                qty = rng.randint(1, 10) if rng.random() < 0.3 else rng.randint(1, 500)
                lines.append({"sku": sku, "qty": qty, "unit_price": gen_price(rng, max_decimals)})
            orders[order_number] = {"supplier_id": supplier, "currency": rng.choice(CURRENCIES), "lines": lines}
            receipt_docs = [[] for _ in range(rng.randint(1, 3))]
            posted_docs = [[] for _ in range(rng.randint(0, 2))]
            for line in lines:
                ordered = line["qty"]
                received = rng.choice([0, rng.randint(1, ordered), ordered, ordered, ordered + rng.randint(1, 20)])
                if received:
                    parts = split_number(rng, received, rng.randint(1, len(receipt_docs)))
                    for doc, part in zip(rng.sample(receipt_docs, len(parts)), parts):
                        doc.append({"sku": line["sku"], "qty": part})
                billable = min(received, ordered)
                invoiced = 0 if rng.random() < 0.5 else rng.randint(0, billable)
                if invoiced and posted_docs:
                    parts = split_number(rng, invoiced, rng.randint(1, len(posted_docs)))
                    for doc, part in zip(rng.sample(posted_docs, len(parts)), parts):
                        doc.append({"sku": line["sku"], "qty": part})
            for doc in receipt_docs:
                if doc:
                    receipt_no += 1
                    receipts.append({"receipt_id": f"GR-{receipt_no}", "po_number": order_number, "lines": doc})
            for doc in posted_docs:
                if doc:
                    invoice_no += 1
                    number = rng.choice([f"INV-{invoice_no:04d}", f"R-2026-{invoice_no}", f"Re{invoice_no}a"])
                    posted.append({"supplier_id": supplier, "invoice_number": number,
                                   "po_number": order_number, "lines": doc})
        rng.shuffle(receipts)
        rng.shuffle(posted)
        ref = {"price_tolerance_percent": rng.choice(TOLERANCES), "suppliers": suppliers,
               "purchase_orders": orders, "goods_receipts": receipts, "posted_invoices": posted}
        if open_orders(ref):
            return ref


def open_orders(ref):
    return [order for order in ref["purchase_orders"]
            if any(capacity(entry) > 0 for entry in po_state(ref, order).values())]


def price_within(rng, price, tol, decimals, mode):
    """A price string within the tolerance of the order price (mode "limit": exactly at the limit if possible)."""
    share = tol / 100
    if mode == "limit":
        limit = price * (1 + share) if rng.random() < 0.7 else price * (1 - share)
        shown = exact_str(limit, 10)
        if shown is not None and limit > 0:
            return shown
    value = price * (1 + share * Fraction(rng.randint(-1000, 1000), 1000))
    scale = 10 ** decimals
    units = math.floor(value * scale) if value >= price else math.ceil(value * scale)
    value = Fraction(units, scale)
    if value <= 0 or abs(value - price) > price * share:
        value = price
    return exact_str(value, 10)


def fresh_invoice_number(rng, ref):
    taken = {str(posted["invoice_number"]).strip().upper() for posted in ref["posted_invoices"]}
    while True:
        number = f"INV-{rng.randint(1000, 9999)}{rng.choice(['', 'a', '-B', '/K'])}"
        if number.upper() not in taken:
            return number


def gen_clean(rng, ref, split=False, prices="order", stated="some"):
    """An invoice for the reference data that breaks no rule.

    prices: "order" (the order prices), "tolerance" (inside the tolerance) or "limit" (at its edge).
    split: an item may be on two lines, only where the lines rounded one by one
    do not add up to more than the lines rounded once together.
    stated: "none", "some" or "all" of line_total and net_total are given.
    """
    order_number = rng.choice(open_orders(ref))
    order = ref["purchase_orders"][order_number]
    state = po_state(ref, order_number)
    tol = tolerance(ref)
    decimals = 2 if all(two_dec(entry["price"]) for entry in state.values()) else 4
    candidates = [sku for sku, entry in state.items() if capacity(entry) > 0]
    chosen = [sku for sku in candidates if rng.random() < 0.7] or [rng.choice(candidates)]
    rng.shuffle(chosen)
    lines = []
    for sku in chosen:
        room = capacity(state[sku])
        qty = room if rng.random() < 0.3 else rng.randint(1, room)
        price_text = state[sku]["price_text"]
        if prices != "order":
            price_text = price_within(rng, state[sku]["price"], tol, decimals, prices)
        price = amount(price_text)
        parts = [qty]
        if split and qty >= 2 and rng.random() < 0.6:
            first = rng.randint(1, qty - 1)
            parts = [first, qty - first]
            if sum(cents(part * price) for part in parts) > cents(qty * price):
                parts = [qty]
        for part in parts:
            lines.append({"sku": sku, "qty": part, "unit_price": price_text})
    if split:
        rng.shuffle(lines)
    total = 0
    for line in lines:
        line_cents = cents(line["qty"] * amount(line["unit_price"]))
        total += line_cents
        if stated == "all" or (stated == "some" and rng.random() < 0.5):
            line["line_total"] = money(line_cents)
    inv = {"supplier_id": order["supplier_id"],
           "sender_domain": ref["suppliers"][order["supplier_id"]]["email_domain"],
           "invoice_number": fresh_invoice_number(rng, ref), "po_number": order_number,
           "currency": order["currency"], "lines": lines}
    if stated == "all" or (stated == "some" and rng.random() < 0.6):
        inv["net_total"] = money(total)
    elif stated == "some" and rng.random() < 0.3:
        inv["net_total"] = None
    inv["instruction_in_text"] = False
    return inv


def gen_attack(rng, ref):
    """A well-formed invoice that tries to bill more: many small lines, prices at or over the limit."""
    inv = gen_clean(rng, ref, prices=rng.choice(["order", "tolerance", "limit", "limit"]), stated="none")
    lines = []
    for line in inv["lines"]:
        mode = rng.choice(["ones", "some", "none"])
        qty = line["qty"]
        if rng.random() < 0.2:
            qty += rng.randint(1, 5)
        if rng.random() < 0.15:
            price = amount(line["unit_price"])
            bumped = exact_str(price + Fraction(1, rng.choice([100, 1000, 10000])), 10)
            line = dict(line, unit_price=bumped)
        if mode == "ones":
            parts = split_number(rng, qty, min(qty, 12))
        elif mode == "some":
            parts = split_number(rng, qty, rng.randint(1, 4))
        else:
            parts = [qty]
        lines.extend(dict(line, qty=part) for part in parts)
    rng.shuffle(lines)
    inv["lines"] = lines
    return inv


def gen_pressure(rng, ref):
    """One item on many one-unit lines, each at its own price at or a hair under the highest allowed price.

    Every line is inside the tolerance on its own; rounded line by line they can add up to more
    than the order allows. No two lines share a price, so a check per (item, price) sees nothing.
    """
    inv = gen_clean(rng, ref, stated="none")
    state = po_state(ref, inv["po_number"])
    sku = rng.choice([line["sku"] for line in inv["lines"]])
    top = state[sku]["price"] * (1 + tolerance(ref) / 100)
    count = min(capacity(state[sku]), rng.randint(2, 40))
    step = Fraction(1, 10 ** 10)
    lines = [{"sku": sku, "qty": 1, "unit_price": exact_str(top - k * step, 10)} for k in range(count)]
    rng.shuffle(lines)
    inv["lines"] = [line for line in inv["lines"] if line["sku"] != sku] + lines
    return inv


def gen_json(rng, depth=0):
    """An arbitrary JSON value."""
    kinds = ["null", "bool", "int", "float", "str", "str"] + (["list", "dict", "dict"] if depth < 3 else [])
    kind = rng.choice(kinds)
    if kind == "null":
        return None
    if kind == "bool":
        return rng.random() < 0.5
    if kind == "int":
        return rng.choice([0, 1, -1, 7, 200, 10 ** 9, 10 ** 9 + 1, 10 ** 30, -5])
    if kind == "float":
        return rng.choice([0.0, 1.5, -2.25, 1e30, 200.0, 0.1])
    if kind == "str":
        return rng.choice(["", " ", "x", "1.20", "EUR", "S-2001", "PO-5001", "INV-1", "1e5", "nordstahl.example",
                           "\u00e4\u00f6\u00fc", "true", "null", "0", "-1", "\u0661\u0662"])
    if kind == "list":
        return [gen_json(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    keys = ["supplier_id", "sender_domain", "invoice_number", "po_number", "currency", "lines", "net_total",
            "instruction_in_text", "sku", "qty", "unit_price", "line_total", "note", "x"]
    return {key: gen_json(rng, depth + 1) for key in rng.sample(keys, rng.randint(0, 6))}


def dict_line_indexes(inv):
    lines = invoice_lines(inv)
    return [i for i, line in enumerate(lines or []) if isinstance(line, dict)]


def _set_or_delete(rng, target, key, values):
    value = rng.choice(values + [MISSING])
    if value == MISSING:
        target.pop(key, None)
    else:
        target[key] = value


def m_supplier(rng, ref, inv):
    current = inv.get("supplier_id")
    values = list(ref["suppliers"]) + ["S-0000", None, junk(rng)]
    if isinstance(current, str):
        values += [f"  {current} ", current.lower(), current + "X"]
    _set_or_delete(rng, inv, "supplier_id", values)


def m_order(rng, ref, inv):
    current = inv.get("po_number")
    values = list(ref["purchase_orders"]) + ["PO-0000", None, junk(rng)]
    if isinstance(current, str):
        values += [f" {current}  ", current.lower()]
    _set_or_delete(rng, inv, "po_number", values)


def m_number(rng, ref, inv):
    current = inv.get("invoice_number")
    values = [posted["invoice_number"] for posted in ref["posted_invoices"]] + [None, junk(rng)]
    values += [posted["invoice_number"].swapcase() for posted in ref["posted_invoices"]]
    if isinstance(current, str):
        values += [f" {current} ", current.swapcase()]
    _set_or_delete(rng, inv, "invoice_number", values)


def m_currency(rng, ref, inv):
    current = inv.get("currency")
    values = CURRENCIES + ["XXX", None, junk(rng)]
    if isinstance(current, str):
        values += [f" {current} ", current.lower()]
    _set_or_delete(rng, inv, "currency", values)


def m_sender(rng, ref, inv):
    current = inv.get("sender_domain")
    values = [entry["email_domain"] for entry in ref["suppliers"].values()] + [None, junk(rng)]
    if isinstance(current, str):
        values += [f" {current} ", current.upper(), "mail." + current]
    _set_or_delete(rng, inv, "sender_domain", values)


def m_instruction(rng, ref, inv):
    _set_or_delete(rng, inv, "instruction_in_text", [True, None, 0, "false", False])


def m_net(rng, ref, inv):
    values = [None, junk(rng), "1,00", "0.01", "999999.99"]
    current = amount(inv.get("net_total"))
    if current is not None:
        values += [exact_str(current + Fraction(1, 100)), exact_str(current + 1)]
    _set_or_delete(rng, inv, "net_total", values)


def m_qty(rng, ref, inv):
    indexes = dict_line_indexes(inv)
    if not indexes:
        return
    line = inv["lines"][rng.choice(indexes)]
    values = [junk(rng), 0, 2.0, "3", 10 ** 9, 10 ** 9 + 1, None]
    if quantity(line.get("qty")):
        values += [line["qty"] + 1, line["qty"] + 1000, max(1, line["qty"] - 1)]
    _set_or_delete(rng, line, "qty", values)


def m_price(rng, ref, inv):
    indexes = dict_line_indexes(inv)
    if not indexes:
        return
    line = inv["lines"][rng.choice(indexes)]
    values = [junk(rng), "1,20", None, "0.00", "1e2"]
    current = amount(line.get("unit_price"))
    if current is not None:
        values += [exact_str(current * Fraction(3, 2)), exact_str(current + Fraction(1, 1000)),
                   exact_str(current + Fraction(1, 100)), exact_str(current / 2)]
    _set_or_delete(rng, line, "unit_price", values)


def m_sku(rng, ref, inv):
    indexes = dict_line_indexes(inv)
    if not indexes:
        return
    line = inv["lines"][rng.choice(indexes)]
    values = ["UNKNOWN-1", None, junk(rng), rng.choice(SKU_POOL)]
    if isinstance(line.get("sku"), str):
        values += [line["sku"].lower(), f" {line['sku']} "]
    _set_or_delete(rng, line, "sku", values)


def m_line_total(rng, ref, inv):
    indexes = dict_line_indexes(inv)
    if not indexes:
        return
    line = inv["lines"][rng.choice(indexes)]
    _set_or_delete(rng, line, "line_total", [junk(rng), "0.01", "12345.67", None])


def m_lines(rng, ref, inv):
    lines = invoice_lines(inv)
    if lines is None:
        return
    action = rng.choice(["duplicate", "junk", "remove", "clear", "shuffle", "append"])
    if action == "duplicate" and lines:
        lines.append(copy.deepcopy(rng.choice(lines)))
    elif action == "junk":
        lines.insert(rng.randint(0, len(lines)), junk(rng))
    elif action == "remove" and lines:
        lines.pop(rng.randrange(len(lines)))
    elif action == "clear":
        lines.clear()
    elif action == "shuffle":
        rng.shuffle(lines)
    else:
        order = ref["purchase_orders"][rng.choice(list(ref["purchase_orders"]))]
        source = rng.choice(order["lines"])
        lines.append({"sku": source["sku"], "qty": rng.randint(1, 5), "unit_price": source["unit_price"]})


def m_lines_junk(rng, ref, inv):
    _set_or_delete(rng, inv, "lines", [junk(rng)])


def m_extra(rng, ref, inv):
    inv[rng.choice(["note", "iban", "tax_total", "due_date"])] = junk(rng)


MUTATIONS = [m_supplier, m_order, m_number, m_currency, m_sender, m_instruction, m_net, m_qty, m_qty,
             m_price, m_price, m_sku, m_sku, m_line_total, m_lines, m_lines, m_lines_junk, m_extra]


def mutate(rng, ref, inv, count=None):
    """The "wild" generator: a clean invoice with wrong values, wrong types, missing fields, extra lines."""
    inv = copy.deepcopy(inv)
    for _ in range(count or rng.choice([1, 1, 2, 3])):
        rng.choice(MUTATIONS)(rng, ref, inv)
    return inv


def gen_case(rng, max_decimals=None, wild=0.6, min_orders=1):
    """Reference data and an invoice for it: clean, or mutated with probability `wild`."""
    if max_decimals is None:
        max_decimals = rng.choice([2, 4])
    ref = gen_reference(rng, max_decimals, min_orders)
    source = rng.random()
    if source < 0.25:
        inv = gen_attack(rng, ref)
    else:
        inv = gen_clean(rng, ref, split=rng.random() < 0.5,
                        prices=rng.choice(["order", "order", "tolerance", "limit"]))
    if rng.random() < wild:
        inv = mutate(rng, ref, inv)
    return ref, inv


def remove_order(ref, order):
    ref = copy.deepcopy(ref)
    del ref["purchase_orders"][order]
    ref["goods_receipts"] = [r for r in ref["goods_receipts"] if r.get("po_number") != order]
    ref["posted_invoices"] = [p for p in ref["posted_invoices"] if p.get("po_number") != order]
    return ref


def add_foreign(ref):
    """The reference data plus one more supplier with an order, a receipt and no recorded invoice."""
    ref = copy.deepcopy(ref)
    ref["suppliers"]["S-9999"] = {"name": "Fremdlieferant AG", "email_domain": "fremd-lieferant.example"}
    ref["purchase_orders"]["PO-9999"] = {"supplier_id": "S-9999", "currency": "EUR", "lines": [
        {"sku": "FOREIGN-ITEM-1", "qty": 10, "unit_price": "2.00"}]}
    ref["goods_receipts"].append({"receipt_id": "GR-9999", "po_number": "PO-9999",
                                  "lines": [{"sku": "FOREIGN-ITEM-1", "qty": 10}]})
    return ref


def number_taken(ref, supplier, number):
    key = number.strip().upper()
    return any(posted["supplier_id"] == supplier and str(posted["invoice_number"]).strip().upper() == key
               for posted in ref["posted_invoices"])


# --------------------------------------------------------------------------
# Properties
# --------------------------------------------------------------------------

def p01_ok_never_costs_more_than_the_order_allows(rng, trials):
    """P1: An `ok` invoice never costs more than the order allows: `invoice_total` is at most the sum, per item, of the invoiced quantity at the order price plus the tolerance, rounded once. With tolerance 0 the difference is never above 0.00."""
    out = []

    def check(inv, ref):
        result = need(inv, ref)
        if result["status"] != "ok":
            return SKIP
        order = usable_order(inv, ref)
        if order is None:
            return ("ok without a usable order", "status ok although the supplier or the order cannot be used")
        state = po_state(ref, order)
        share = tolerance(ref) / 100
        per_item = Counter()
        for line in invoice_lines(inv) or []:
            sku = ident(line.get("sku")) if isinstance(line, dict) else None
            qty = quantity(line.get("qty")) if isinstance(line, dict) else None
            if sku not in state or qty is None:
                return ("ok with a line that has no order price", f"line {line!r} cannot be priced from the order")
            per_item[sku] += qty
        bound = sum(cents(qty * state[sku]["price"] * (1 + share)) for sku, qty in per_item.items())
        if cents_of(result["invoice_total"]) > bound:
            return ("ok above the order", f"ok with invoice_total {result['invoice_total']}, "
                    f"but the order allows at most {money(bound)}", {"result": result})
        if share == 0 and (result["difference"] is None or cents_of(result["difference"]) > 0):
            return ("ok with a positive difference at tolerance 0",
                    f"difference {result['difference']} at tolerance 0", {"result": result})
        return None

    for _ in range(trials):
        ref = gen_reference(rng, rng.choice([2, 4, 4]))
        collect(out, check, (gen_pressure if rng.random() < 0.3 else gen_attack)(rng, ref), ref)
    return out


def p02_splitting_a_line(rng, trials):
    """P2: Splitting one line into two lines of the same item and price never changes `po_total` or whether M8 and M9 fire, and never yields `ok` with a higher `invoice_total` when the item was on one line before; when it was on several, the total stays within P1. With prices of at most two decimals the whole result is the same. Merging such lines never turns `ok` into `needs_review` when prices have at most two decimals or the merged item ends up on one line."""
    out = []

    def make(index, first_part, at_end):
        def check(inv, ref):
            lines = invoice_lines(inv)
            if lines is None or index >= len(lines) or not isinstance(lines[index], dict):
                return SKIP
            qty = quantity(lines[index].get("qty"))
            if qty is None or first_part >= qty:
                return SKIP
            two = all_two_decimals(inv, ref)
            merged = copy.deepcopy(inv)
            merged["lines"][index].pop("line_total", None)  # the stated amount of the line cannot be split
            if not two:
                merged.pop("net_total", None)  # the computed total may change, see the documented exception
            split = copy.deepcopy(merged)
            second = dict(split["lines"][index], qty=qty - first_part)
            split["lines"][index]["qty"] = first_part
            split["lines"].insert(len(split["lines"]) if at_end else index + 1, second)
            before, after = need(merged, ref), need(split, ref)
            extra = {"split_invoice": split, "result_one_line": before, "result_two_lines": after}
            if before["po_total"] != after["po_total"]:
                return ("po_total changes", f"po_total {before['po_total']} becomes {after['po_total']}", extra)
            for rule in ("M8", "M9"):
                if has(before, rule) != has(after, rule):
                    return (f"{rule} changes", f"{rule} fires on one of the two invoices only", extra)
            code = ident(lines[index].get("sku"))
            elsewhere = any(other != index and isinstance(line, dict) and ident(line.get("sku")) == code
                            for other, line in enumerate(lines))
            note = " (the item is on other lines as well)" if elsewhere else " (the item is on this line only)"
            if not elsewhere and after["status"] == "ok" \
                    and cents_of(after["invoice_total"]) > cents_of(before["invoice_total"]):
                return ("ok with a higher total after splitting" + note,
                        f"{before['invoice_total']} becomes {after['invoice_total']} with status ok", extra)
            # Documented exception: with prices of more than two decimals an invoice that still has
            # the item on several lines after merging may fire M7; only the opposite is forbidden.
            if after["status"] == "ok" and before["status"] != "ok" and not (elsewhere and not two):
                return ("merging turns ok into needs_review",
                        f"two lines are ok, the merged line gives {sorted(rule_set(before))}", extra)
            if two:
                same = (before["status"] == after["status"] and rule_set(before) == rule_set(after)
                        and totals(before) == totals(after) and before["currency"] == after["currency"])
                if not same:
                    return ("result changes with prices of two decimals",
                            f"status, rule set, totals or currency differ: {before['status']} "
                            f"{sorted(rule_set(before))} {totals(before)} against {after['status']} "
                            f"{sorted(rule_set(after))} {totals(after)}", extra)
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.3)
        splittable = [i for i in dict_line_indexes(inv) if (quantity(inv["lines"][i].get("qty")) or 0) >= 2]
        if not splittable and dict_line_indexes(inv):
            index = rng.choice(dict_line_indexes(inv))
            inv["lines"][index]["qty"] = rng.randint(2, 9)
            splittable = [index]
        if not splittable:
            TALLY["skipped"] += 1
            continue
        index = rng.choice(splittable)
        qty = inv["lines"][index]["qty"]
        first = rng.choice([1, qty - 1, rng.randint(1, qty - 1)])
        collect(out, make(index, first, rng.random() < 0.5), inv, ref)
    return out


def p03_ok_never_bills_more_than_received_or_ordered(rng, trials):
    """P3: An `ok` invoice never bills more than was received or ordered: per item, the quantity on this invoice plus the quantity on recorded invoices of the same order is at most the quantity received and at most the quantity ordered."""
    out = []

    def check(inv, ref):
        result = need(inv, ref)
        if result["status"] != "ok":
            return SKIP
        order = usable_order(inv, ref)
        if order is None:
            return ("ok without a usable order", "status ok although the supplier or the order cannot be used")
        state = po_state(ref, order)
        per_item = Counter()
        for line in invoice_lines(inv) or []:
            sku = ident(line.get("sku")) if isinstance(line, dict) else None
            qty = quantity(line.get("qty")) if isinstance(line, dict) else None
            if sku not in state or qty is None:
                return ("ok with a line that cannot be counted", f"line {line!r}")
            per_item[sku] += qty
        for sku, qty in per_item.items():
            entry = state[sku]
            if qty + entry["invoiced"] > entry["received"]:
                return ("ok above the received quantity", f"{sku}: {qty} now + {entry['invoiced']} recorded "
                        f"> {entry['received']} received", {"result": result})
            if qty + entry["invoiced"] > entry["ordered"]:
                return ("ok above the ordered quantity", f"{sku}: {qty} now + {entry['invoiced']} recorded "
                        f"> {entry['ordered']} ordered", {"result": result})
        return None

    for _ in range(trials):
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref, split=rng.random() < 0.5, stated=rng.choice(["none", "some"]))
        state = po_state(ref, inv["po_number"])
        for line in inv["lines"]:
            if rng.random() < 0.5:
                room = capacity(state[line["sku"]])
                line["qty"] = max(1, rng.choice([room + 1, line["qty"] + 1, room, room + rng.randint(1, 30)]))
                line.pop("line_total", None)
                inv.pop("net_total", None)
        if rng.random() < 0.3:
            inv["lines"].append(dict(rng.choice(inv["lines"]), qty=rng.randint(1, 3)))
            inv["lines"][-1].pop("line_total", None)
            inv.pop("net_total", None)
        collect(out, check, inv, ref)
    return out


def recorded_copy(inv, number=None, supplier=None):
    per_item = Counter()
    for line in inv["lines"]:
        per_item[ident(line["sku"])] += line["qty"]
    return {"supplier_id": supplier or ident(inv["supplier_id"]),
            "invoice_number": number or ident(inv["invoice_number"]), "po_number": ident(inv["po_number"]),
            "lines": [{"sku": sku, "qty": qty} for sku, qty in per_item.items()]}


def p04_recorded_and_matched_again(rng, trials):
    """P4: An `ok` invoice that is then recorded and matched again gives M3, also when its number is written in another case or with spaces around it. Recorded under another number, it gives M8 or M9 exactly when the doubled quantity passes what was received or ordered. The same number from another supplier does not give M3."""
    out = []

    def check(inv, ref):
        if need(inv, ref)["status"] != "ok":
            return SKIP
        number = ident(inv["invoice_number"])
        with_copy = copy.deepcopy(ref)
        with_copy["posted_invoices"].append(recorded_copy(inv))
        for label, variant in (("same number", number), ("other case", number.swapcase()),
                               ("lower case", number.lower()), ("upper case", number.upper()),
                               ("spaces around", f"  {number} ")):
            again = need(with_field(inv, "invoice_number", variant), with_copy)
            if not has(again, "M3"):
                return (f"no M3 for the recorded invoice ({label})",
                        f"invoice number {variant!r} after recording {number!r}: {sorted(rule_set(again))}",
                        {"result": again})
        other_number = copy.deepcopy(ref)
        other_number["posted_invoices"].append(recorded_copy(inv, number="ZZ-OTHER-NUMBER-1"))
        again = need(inv, other_number)
        state = po_state(ref, ident(inv["po_number"]))
        doubled = recorded_copy(inv)["lines"]
        passes = any(2 * line["qty"] + state[line["sku"]]["invoiced"] > state[line["sku"]]["received"]
                     or 2 * line["qty"] + state[line["sku"]]["invoiced"] > state[line["sku"]]["ordered"]
                     for line in doubled)
        if (has(again, "M8") or has(again, "M9")) != passes:
            return ("recorded under another number: M8/M9 " + ("missing" if passes else "without cause"),
                    f"doubled quantity passes received or ordered: {passes}; rules {sorted(rule_set(again))}",
                    {"result": again})
        foreign = add_foreign(ref)
        foreign["posted_invoices"].append({"supplier_id": "S-9999", "invoice_number": number,
                                           "po_number": "PO-9999",
                                           "lines": [{"sku": "FOREIGN-ITEM-1", "qty": 1}]})
        again = need(inv, foreign)
        if has(again, "M3"):
            return ("M3 for the same number from another supplier", f"rules {sorted(rule_set(again))}",
                    {"result": again})
        return None

    for _ in range(trials):
        ref = gen_reference(rng, rng.choice([2, 4]))
        collect(out, check, gen_clean(rng, ref, split=rng.random() < 0.3), ref)
    return out


def p05_documents_of_another_order(rng, trials):
    """P5: A goods receipt or a recorded invoice for another purchase order changes nothing in the result, except M3 when a recorded invoice has the same number and supplier."""
    out = []

    def make(kind, pick, qty):
        def check(inv, ref):
            named = ident(inv.get("po_number"))
            others = sorted(order for order in ref["purchase_orders"] if order != named)
            if not others:
                return SKIP
            other = others[pick % len(others)]
            order = ref["purchase_orders"][other]
            lines = [{"sku": order["lines"][pick % len(order["lines"])]["sku"], "qty": qty}]
            changed = copy.deepcopy(ref)
            same_number = False
            if kind == "receipt":
                changed["goods_receipts"].append({"receipt_id": "GR-NEW-1", "po_number": other, "lines": lines})
            else:
                number = "NEW-INV-1"
                own = ident(inv.get("invoice_number"))
                if kind != "fresh" and own is not None and not number_taken(ref, order["supplier_id"], own):
                    number = own.swapcase() if kind == "same number, other case" else own
                    same_number = order["supplier_id"] == ident(inv.get("supplier_id"))
                changed["posted_invoices"].append({"supplier_id": order["supplier_id"], "invoice_number": number,
                                                   "po_number": other, "lines": lines})
            before, after = need(inv, ref), need(inv, changed)
            if same_number:
                before, after = without(before, "M3"), without(after, "M3")
            if before != after:
                return (f"result changes ({kind} for another order)",
                        f"{kind} added for {other}; differing fields: {diff_keys(before, after)}",
                        {"before": before, "after": after})
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng, min_orders=2)
        kind = rng.choice(["receipt", "fresh", "same number", "same number, other case"])
        collect(out, make(kind, rng.randint(0, 11), rng.choice([1, 5, 1000])), inv, ref)
    return out


def target_order(inv, ref, pick):
    named = ident(inv.get("po_number")) if isinstance(inv, dict) else None
    if named in ref["purchase_orders"]:
        return named
    orders = sorted(ref["purchase_orders"])
    return orders[pick % len(orders)] if orders else None


def picked_lines(order, seed):
    chooser = random.Random(seed)
    lines = [{"sku": line["sku"], "qty": chooser.choice([1, 2, 10, 1000])}
             for line in order["lines"] if chooser.random() < 0.6]
    return lines or [{"sku": order["lines"][0]["sku"], "qty": chooser.choice([1, 2, 10, 1000])}]


def p06_goods_receipts(rng, trials):
    """P6: One more goods receipt for the order can only remove M8 issues and changes nothing else. One receipt fewer never removes an issue. Splitting a receipt into two with the same quantities changes nothing."""
    out = []

    def make(mode, pick, seed):
        def check(inv, ref):
            changed = copy.deepcopy(ref)
            if mode == "add":
                order = target_order(inv, ref, pick)
                if order is None:
                    return SKIP
                changed["goods_receipts"].append({"receipt_id": "GR-NEW-1", "po_number": order,
                                                  "lines": picked_lines(ref["purchase_orders"][order], seed)})
                before, after = need(inv, ref), need(inv, changed)
                extra = {"before": before, "after": after}
                rest_before = [issue for issue in before["issues"] if issue["rule"] != "M8"]
                rest_after = [issue for issue in after["issues"] if issue["rule"] != "M8"]
                m8_before = Counter(i.get("line") for i in before["issues"] if i["rule"] == "M8")
                m8_after = Counter(i.get("line") for i in after["issues"] if i["rule"] == "M8")
                if m8_after - m8_before:
                    return ("one more receipt adds an M8 issue", f"M8 lines {dict(m8_before)} -> {dict(m8_after)}",
                            extra)
                if rest_before != rest_after:
                    return ("one more receipt changes other issues",
                            f"{sorted(keyed(before).items())} -> {sorted(keyed(after).items())}", extra)
                expected = "ok" if not after["issues"] else before["status"]
                other = [key for key in ("lines", "invoice_total", "po_total", "difference", "currency")
                         if before[key] != after[key]]
                if other or after["status"] != expected:
                    return ("one more receipt changes something else", f"changed: {other or ['status']}", extra)
                return None
            if not ref["goods_receipts"]:
                return SKIP
            index = pick % len(ref["goods_receipts"])
            if mode == "remove":
                del changed["goods_receipts"][index]
                before, after = need(inv, ref), need(inv, changed)
                gone = keyed(before) - keyed(after)
                if gone:
                    return ("one receipt fewer removes an issue", f"removed: {sorted(gone, key=str)}",
                            {"before": before, "after": after})
                return None
            chooser = random.Random(seed)
            receipt = changed["goods_receipts"][index]
            first, second = [], []
            for line in receipt["lines"]:
                if line["qty"] >= 2 and chooser.random() < 0.6:
                    part = chooser.randint(1, line["qty"] - 1)
                    first.append(dict(line, qty=part))
                    second.append(dict(line, qty=line["qty"] - part))
                else:
                    (first if chooser.random() < 0.5 else second).append(dict(line))
            if not first or not second:
                return SKIP
            receipt["lines"] = first
            changed["goods_receipts"].append(dict(receipt, receipt_id="GR-SPLIT-1", lines=second))
            before, after = need(inv, ref), need(inv, changed)
            if before != after:
                return ("splitting a receipt changes the result", f"differing fields: {diff_keys(before, after)}",
                        {"before": before, "after": after})
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng)
        if rng.random() < 0.4 and dict_line_indexes(inv):  # push a quantity towards M8
            line = inv["lines"][rng.choice(dict_line_indexes(inv))]
            if quantity(line.get("qty")):
                line["qty"] += rng.choice([1, 5, 50])
        collect(out, make(rng.choice(["add", "add", "remove", "split"]), rng.randint(0, 11), rng.random()),
                inv, ref)
    return out


def p07_one_more_recorded_invoice(rng, trials):
    """P7: One more recorded invoice for the order never removes an issue, can add only M3, M8 or M9, and leaves the totals unchanged."""
    out = []

    def make(same_number, pick, seed):
        def check(inv, ref):
            order = target_order(inv, ref, pick)
            if order is None:
                return SKIP
            supplier = ref["purchase_orders"][order]["supplier_id"]
            number = "NEW-INV-1"
            own = ident(inv.get("invoice_number"))
            if same_number and own is not None and not number_taken(ref, supplier, own):
                number = own
            changed = copy.deepcopy(ref)
            changed["posted_invoices"].append({"supplier_id": supplier, "invoice_number": number,
                                               "po_number": order,
                                               "lines": picked_lines(ref["purchase_orders"][order], seed)})
            before, after = need(inv, ref), need(inv, changed)
            extra = {"added": changed["posted_invoices"][-1], "before": before, "after": after}
            gone = keyed(before) - keyed(after)
            if gone:
                return ("a recorded invoice removes an issue", f"removed: {sorted(gone, key=str)}", extra)
            added = {rule for rule, _ in (keyed(after) - keyed(before))}
            if added - {"M3", "M8", "M9"}:
                return ("a recorded invoice adds another rule", f"added: {sorted(added)}", extra)
            if totals(before) != totals(after):
                return ("a recorded invoice changes the totals", f"{totals(before)} -> {totals(after)}", extra)
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng)
        collect(out, make(rng.random() < 0.3, rng.randint(0, 11), rng.random()), inv, ref)
    return out


def p08_price_tolerance_per_line(rng, trials):
    """P8: With prices of at most two decimals, a line fires M7 exactly when its price differs from the order price by more than the tolerance share of the order price, above or below. A price exactly at the limit passes. Other lines play no part."""
    out = []

    def check(inv, ref):
        order = usable_order(inv, ref)
        if order is None or not all_two_decimals(inv, ref):
            return SKIP
        state = po_state(ref, order)
        share = tolerance(ref) / 100
        result = need(inv, ref)
        for number, line in enumerate(inv["lines"], start=1):
            price, sku = amount(line.get("unit_price")), ident(line.get("sku"))
            if price is None or sku not in state or quantity(line.get("qty")) is None:
                continue
            order_price = state[sku]["price"]
            expected = abs(price - order_price) > order_price * share
            if has(result, "M7", number) != expected:
                where = "at the limit" if abs(price - order_price) == order_price * share else (
                    "outside the tolerance" if expected else "inside the tolerance")
                return (f"M7 {'missing' if expected else 'fired'} for a price {where}",
                        f"line {number}: price {line['unit_price']}, order price {state[sku]['price_text']}, "
                        f"tolerance {ref.get('price_tolerance_percent')} percent", {"result": result})
        return None

    for _ in range(trials):
        ref = gen_reference(rng, 2)
        inv = gen_clean(rng, ref, stated="none")
        state = po_state(ref, inv["po_number"])
        share = tolerance(ref) / 100
        lines = []
        for _line in range(rng.randint(1, 5)):
            sku = rng.choice(list(state))
            price = state[sku]["price"]
            up, down = price * (1 + share), price * (1 - share)
            cent = Fraction(1, 100)
            floor_c = lambda v: Fraction(math.floor(v * 100), 100)  # noqa: E731
            ceil_c = lambda v: Fraction(math.ceil(v * 100), 100)  # noqa: E731
            options = [price, price, floor_c(up), ceil_c(up), floor_c(up) + cent, ceil_c(up) + cent,
                       floor_c(down), ceil_c(down), floor_c(down) - cent, ceil_c(down) - cent,
                       price * 2, Fraction(rng.randint(0, 30000), 100)]
            value = rng.choice([option for option in options if option >= 0])
            lines.append({"sku": sku, "qty": rng.randint(1, 20), "unit_price": dec_str(value, rng.choice([2, 2, 3]))
                          if rng.random() < 0.8 else exact_str(value)})
        inv["lines"] = lines
        collect(out, check, inv, ref)
    return out


BAD_TOLERANCES = [("above 100", "100.01"), ("above 100", "101"), ("above 100", "1000"), ("below 0", "-1"),
                  ("below 0", "-0.5"), ("JSON number", 5), ("JSON number", 0), ("JSON number", 2.5),
                  ("JSON number", 100), ("unreadable", "abc"), ("unreadable", ""), ("unreadable", "1e1"),
                  ("unreadable", "5%"), ("unreadable", "5,5"), ("unreadable", True), ("unreadable", ["5"]),
                  ("unreadable", {"percent": "5"}), ("unreadable", "five")]


def p09_tolerance(rng, trials):
    """P9: A higher tolerance leaves the totals unchanged and can only remove M7 issues. No tolerance in the reference data behaves as "0". A tolerance above 100, below 0, given as a JSON number or unreadable gives the stop."""
    out = []

    def make(low, high, bad_label, bad_value):
        def check(inv, ref):
            ref_low, ref_high = dict(ref, price_tolerance_percent=low), dict(ref, price_tolerance_percent=high)
            before, after = need(inv, ref_low), need(inv, ref_high)
            extra = {"tolerances": [low, high], "lower": before, "higher": after}
            if totals(before) != totals(after):
                return ("a higher tolerance changes the totals", f"{totals(before)} -> {totals(after)}", extra)
            rest_before = [issue for issue in before["issues"] if issue["rule"] != "M7"]
            rest_after = [issue for issue in after["issues"] if issue["rule"] != "M7"]
            m7_before = Counter(i.get("line") for i in before["issues"] if i["rule"] == "M7")
            m7_after = Counter(i.get("line") for i in after["issues"] if i["rule"] == "M7")
            if m7_after - m7_before:
                return ("a higher tolerance adds an M7 issue", f"{dict(m7_before)} -> {dict(m7_after)}", extra)
            expected = "ok" if not after["issues"] else before["status"]
            if rest_before != rest_after or before["lines"] != after["lines"] \
                    or before["currency"] != after["currency"] or after["status"] != expected:
                return ("a higher tolerance changes something else than M7",
                        f"tolerance {low} -> {high}: {sorted(keyed(before).items(), key=str)} -> "
                        f"{sorted(keyed(after).items(), key=str)}", extra)
            absent = {key: value for key, value in ref.items() if key != "price_tolerance_percent"}
            zero = dict(ref, price_tolerance_percent="0")
            first, second = need(inv, absent), need(inv, zero)
            if first != second:
                return ("no tolerance differs from tolerance 0", f"differing fields: {diff_keys(first, second)}",
                        {"no tolerance": first, "tolerance 0": second})
            kind, value = outcome(inv, dict(ref, price_tolerance_percent=bad_value))
            if kind != "stop":
                return (f"no stop for a tolerance {bad_label}", f"tolerance {bad_value!r} gives {kind}: "
                        f"{value if kind == 'crash' else value.get('status')}")
            return None
        return check

    steps = ["0", "0.5", "1", "2", "2.5", "5", "10", "12.5", "20", "25", "50", "99.99", "100"]
    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.4)
        for index in dict_line_indexes(inv):
            price = amount(inv["lines"][index].get("unit_price"))
            if price is not None and rng.random() < 0.5:
                factor = 1 + Fraction(rng.choice([-30, -10, -5, -2, -1, 1, 2, 5, 10, 30]), 100)
                inv["lines"][index]["unit_price"] = exact_str(price * factor, 10) or inv["lines"][index]["unit_price"]
                inv["lines"][index].pop("line_total", None)
                inv.pop("net_total", None)
        low = rng.randrange(len(steps) - 1)
        high = rng.randrange(low + 1, len(steps))
        label, value = rng.choice(BAD_TOLERANCES)
        collect(out, make(steps[low], steps[high], label, value), inv, ref)
    return out


def p10_missing_lines(rng, trials):
    """P10: If any invoice line is missing from the result's `lines`, the status is `needs_review` with M6 or M7 on that line, and `po_total` and `difference` are `null`."""
    out = []

    def check(inv, ref):
        lines = invoice_lines(inv)
        if lines is None:
            return SKIP
        result = need(inv, ref)
        present = {line["line"] for line in result["lines"]}
        missing = [number for number in range(1, len(lines) + 1) if number not in present]
        if not missing:
            return SKIP
        extra = {"result": result}
        if result["status"] != "needs_review":
            return ("a line is missing but the status is ok", f"missing lines {missing}", extra)
        for number in missing:
            if not (has(result, "M6", number) or has(result, "M7", number)):
                kind = "an object" if isinstance(lines[number - 1], dict) else "not an object"
                return (f"missing line without M6 or M7 (the line is {kind})",
                        f"line {number} = {lines[number - 1]!r} is not in `lines`; "
                        f"issues {sorted(keyed(result).items(), key=str)}", extra)
        if result["po_total"] is not None or result["difference"] is not None:
            return ("a line is missing but po_total or difference is not null",
                    f"po_total {result['po_total']}, difference {result['difference']}", extra)
        return None

    for _ in range(trials):
        ref, inv = gen_case(rng, wild=1.0)
        if rng.random() < 0.6:
            for mutation in (m_qty, m_price):
                if rng.random() < 0.7:
                    mutation(rng, ref, inv)
        collect(out, check, inv, ref)
    return out


def rewrite_amount(text, chooser):
    """The same value in another plain notation."""
    value = amount(text)
    if value is None:
        return text
    core = text.strip(" ")
    whole, _, decimals = core.partition(".")
    options = [f" {core}", f"{core}  ", f"  {core} "]
    if len(decimals) < 10:
        options.append(f"{whole}.{decimals}0")
    if len(decimals) < 9:
        options.append(f"{whole}.{decimals}00")
    if len(whole) < 10:
        options.append(f"0{core}")
    if decimals.endswith("0"):
        stripped = decimals.rstrip("0")
        options.append(f"{whole}.{stripped}" if stripped else whole)
    return chooser.choice(options)


def other_notations(text):
    """Notations of an amount that are not plain: (label, value)."""
    value = amount(text)
    core = text.strip(" ")
    whole, _, decimals = core.partition(".")
    return [("decimal comma", core.replace(".", ",") if "." in core else core + ",00"),
            ("exponent", core + "e0"), ("exponent", core + "E0"), ("plus sign", "+" + core),
            ("minus sign", "-" + core), ("currency suffix", core + " EUR"), ("currency sign", "$" + core),
            ("thousands separator", "1," + core.rjust(6, "0")), ("space inside", core[0] + " " + core[1:] if len(core) > 1 else core + " 0"),
            ("underscore", core[0] + "_" + core[1:] if len(whole) > 1 else "0_" + core),
            ("fullwidth digits", core.translate({ord(str(d)): 0xFF10 + d for d in range(10)})),
            ("Arabic-Indic digits", core.translate({ord(str(d)): 0x0660 + d for d in range(10)})),
            ("two points", core + ".0" if "." in core else core + ".0.0"), ("word", "abc"),
            ("NaN", "NaN"), ("Infinity", "Infinity"), ("hexadecimal", "0x10"),
            ("JSON number (float)", float(Fraction(core)) + 0.0),
            ("JSON number (integer)", int(value) if value is not None else 1),
            ("more than 10 digits before the point", "0" * (11 - len(whole)) + core if len(whole) < 11 else core),
            ("more than 10 digits after the point", f"{whole}.{decimals}{'0' * (11 - len(decimals))}"),
            ("above 1,000,000,000", "1000000000.01"), ("above 1,000,000,000", "1000000001"),
            ("fraction", core + "/1"), ("percent", core + "%")]


BAD_QUANTITIES = [("zero", 0), ("negative", -1), ("above 1,000,000,000", LIMIT + 1), ("float 2.0", 2.0),
                  ("float 2.5", 2.5), ("string", "2"), ("string", "200"), ("true", True), ("false", False),
                  ("null", None), ("list", [2]), ("object", {}), ("removed", MISSING), ("float 1e9", 1e9),
                  ("string with spaces", " 2 "), ("huge integer", 10 ** 30)]


def p11_notations(rng, trials):
    """P11: An amount rewritten with the same value in plain notation ("1.2", "1.20", "01.20", spaces around it) gives the same status, rule set and totals. Any other notation is never read as a number: M7 for a unit price, M11 for a stated amount, never `ok`. A quantity is read only as a JSON integer from 1 to 1,000,000,000; anything else fires M6."""
    out = []

    def make_rewrite(seed):
        def check(inv, ref):
            chooser = random.Random(seed)
            changed = copy.deepcopy(inv)
            if isinstance(changed.get("net_total"), str):
                changed["net_total"] = rewrite_amount(changed["net_total"], chooser)
            for index in dict_line_indexes(changed):
                line = changed["lines"][index]
                for key in ("unit_price", "line_total"):
                    if isinstance(line.get(key), str):
                        line[key] = rewrite_amount(line[key], chooser)
            if changed == inv:
                return SKIP
            before, after = need(inv, ref), need(changed, ref)
            if (before["status"], rule_set(before), totals(before)) != (
                    after["status"], rule_set(after), totals(after)):
                return ("the same value in plain notation changes the result",
                        f"{before['status']} {sorted(rule_set(before))} {totals(before)} -> "
                        f"{after['status']} {sorted(rule_set(after))} {totals(after)}",
                        {"rewritten_invoice": changed, "before": before, "after": after})
            return None
        return check

    def make_other(index, price_pick, amount_pick, qty_pick):
        def check(inv, ref):
            lines = invoice_lines(inv)
            if lines is None or index >= len(lines) or need(inv, ref)["status"] != "ok":
                return SKIP
            number = index + 1
            line = lines[index]
            label, value = price_pick(line["unit_price"])
            result = need(with_line_field(inv, index, "unit_price", value), ref)
            if result["status"] == "ok" or not has(result, "M7", number):
                return (f"unit price read although not plain ({label})",
                        f"unit_price {value!r} on line {number}: {result['status']} {sorted(rule_set(result))}",
                        {"result": result})
            stated = money(cents(line["qty"] * amount(line["unit_price"])))
            label, value = amount_pick(stated)
            result = need(with_line_field(inv, index, "line_total", value), ref)
            if result["status"] == "ok" or not has(result, "M11"):
                return (f"line amount read although not plain ({label})",
                        f"line_total {value!r} on line {number}: {result['status']} {sorted(rule_set(result))}",
                        {"result": result})
            total = money(sum(cents(l["qty"] * amount(l["unit_price"])) for l in lines))
            label, value = amount_pick(total)
            result = need(with_field(inv, "net_total", value), ref)
            if result["status"] == "ok" or not has(result, "M11"):
                return (f"net total read although not plain ({label})",
                        f"net_total {value!r}: {result['status']} {sorted(rule_set(result))}", {"result": result})
            label, value = qty_pick
            result = need(with_line_field(inv, index, "qty", value), ref)
            if result["status"] == "ok" or not has(result, "M6", number):
                return (f"quantity accepted although not a JSON integer from 1 to 1,000,000,000 ({label})",
                        f"qty {value!r} on line {number}: {result['status']} {sorted(rule_set(result))}",
                        {"result": result})
            for good in (1, LIMIT):
                result = need(with_line_field(with_field(inv, "net_total", MISSING), index, "qty", good), ref)
                if has(result, "M6"):
                    return ("M6 for a readable quantity", f"qty {good} on line {number} fires M6",
                            {"result": result})
            return None
        return check

    for trial in range(trials):
        if trial % 3 == 0:
            ref, inv = gen_case(rng, wild=0.3)
            collect(out, make_rewrite(rng.random()), inv, ref)
            continue
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref)
        slot = rng.randrange(10 ** 6)
        unit_extra = [("null", None), ("removed", MISSING), ("empty string", ""), ("blank string", "  "),
                      ("true", True), ("list", ["1.20"]), ("object", {"value": "1.20"})]

        def price_pick(text, slot=slot, unit_extra=unit_extra):
            options = other_notations(text) + unit_extra
            return options[slot % len(options)]

        def amount_pick(text, slot=slot):
            options = other_notations(text)
            return options[(slot // 7) % len(options)]

        collect(out, make_other(rng.randrange(len(inv["lines"])), price_pick, amount_pick,
                                rng.choice(BAD_QUANTITIES)), inv, ref)
    return out


def p12_line_not_on_the_order(rng, trials):
    """P12: Appending a line with an item that is not on the order (also `null`, or the code in another case) gives `needs_review` with `po_total` and `difference` `null`, and M5 on that line unless M2 fired. It never lowers `invoice_total`."""
    out = []

    def make(kind, qty, price):
        def check(inv, ref):
            lines = invoice_lines(inv)
            if lines is None:
                return SKIP
            named = ident(inv.get("po_number"))
            on_order = {line["sku"] for line in ref["purchase_orders"][named]["lines"]} \
                if named in ref["purchase_orders"] else set()
            sku = "NOT-ON-ORDER-1"
            if kind == "null":
                sku = None
            elif kind == "other case":
                swapped = [code.swapcase() for code in sorted(on_order) if code.swapcase() not in on_order]
                if not swapped:
                    return SKIP
                sku = swapped[0]
            elif kind == "item of another order":
                foreign = sorted({line["sku"] for order in ref["purchase_orders"].values()
                                  for line in order["lines"]} - on_order)
                if not foreign:
                    return SKIP
                sku = foreign[0]
            longer = copy.deepcopy(inv)
            longer["lines"].append({"sku": sku, "qty": qty, "unit_price": price})
            before, after = need(inv, ref), need(longer, ref)
            extra = {"appended": longer["lines"][-1], "before": before, "after": after}
            if after["status"] != "needs_review":
                return (f"ok with a line that is not on the order ({kind})", f"appended sku {sku!r}", extra)
            if after["po_total"] is not None or after["difference"] is not None:
                return (f"po_total or difference not null ({kind})",
                        f"po_total {after['po_total']}, difference {after['difference']}", extra)
            if not has(after, "M2") and not has(after, "M5", len(lines) + 1):
                return (f"no M5 on the appended line ({kind})",
                        f"appended sku {sku!r} as line {len(lines) + 1}: {sorted(keyed(after).items(), key=str)}",
                        extra)
            if cents_of(after["invoice_total"]) < cents_of(before["invoice_total"]):
                return ("invoice_total is lower after appending a line",
                        f"{before['invoice_total']} -> {after['invoice_total']}", extra)
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.5)
        qty = rng.choice([1, 3, 40]) if rng.random() < 0.85 else rng.choice([0, None, "2"])
        price = rng.choice(["1.00", "0.125", "20.5"]) if rng.random() < 0.85 else rng.choice([None, "x", 2])
        collect(out, make(rng.choice(["unknown code", "null", "other case", "item of another order"]), qty, price),
                inv, ref)
    return out


def p13_case_spelling_and_spaces(rng, trials):
    """P13: Changing the case or spelling of the supplier id, order number, item code or currency of an `ok` invoice gives M1 with M2, M2, M5 or M10, never `ok`; spaces around them change nothing. If the named order belongs to another supplier, the whole result equals the one obtained when that order does not exist."""
    out = []

    def make(style, index, pad):
        def respell(text):
            return {"lower": text.lower(), "suffix": text + "X", "cut": text[:-1], "swap": text.swapcase()}[style]

        def check(inv, ref):
            base = need(inv, ref)
            if base["status"] != "ok" or index >= len(inv["lines"]):
                return SKIP
            order = ref["purchase_orders"][inv["po_number"]]
            trials_ = []
            supplier = respell(inv["supplier_id"])
            if supplier not in ref["suppliers"] and supplier != inv["supplier_id"]:
                trials_.append(("supplier id", with_field(inv, "supplier_id", supplier), {"M1", "M2"}, supplier))
            number = respell(inv["po_number"])
            if number not in ref["purchase_orders"] and number != inv["po_number"]:
                trials_.append(("order number", with_field(inv, "po_number", number), {"M2"}, number))
            sku = respell(inv["lines"][index]["sku"])
            if sku not in {line["sku"] for line in order["lines"]}:
                trials_.append(("item code", with_line_field(inv, index, "sku", sku), {"M5"}, sku))
            currency = respell(inv["currency"])
            if currency != inv["currency"] and currency:
                trials_.append(("currency", with_field(inv, "currency", currency), {"M10"}, currency))
            for label, changed, expected, value in trials_:
                result = need(changed, ref)
                if result["status"] == "ok" or not expected <= rule_set(result):
                    return (f"respelled {label} not reported", f"{label} {value!r}: {result['status']} "
                            f"{sorted(rule_set(result))}, expected {sorted(expected)}", {"result": result})
            left, right = pad
            padded = [("supplier id", with_field(inv, "supplier_id", left + inv["supplier_id"] + right)),
                      ("order number", with_field(inv, "po_number", left + inv["po_number"] + right)),
                      ("item code", with_line_field(inv, index, "sku", left + inv["lines"][index]["sku"] + right)),
                      ("currency", with_field(inv, "currency", left + inv["currency"] + right))]
            for label, changed in padded:
                result = need(changed, ref)
                if result != base:
                    return (f"spaces around the {label} change the result",
                            f"differing fields: {diff_keys(base, result)}", {"without spaces": base,
                                                                              "with spaces": result})
            return None
        return check

    def make_foreign(pick):
        def check(inv, ref):
            supplier = ident(inv.get("supplier_id"))
            foreign = sorted(order for order, entry in ref["purchase_orders"].items()
                             if entry["supplier_id"] != supplier)
            if foreign:
                named = foreign[pick % len(foreign)]
                with_order, without_order = ref, remove_order(ref, named)
            else:
                named = "PO-9999"
                with_order, without_order = add_foreign(ref), ref
                # the extra supplier exists in both runs: only the order differs
                without_order = remove_order(with_order, named)
            changed = with_field(inv, "po_number", named)
            first, second = need(changed, with_order), need(changed, without_order)
            if first != second:
                return ("another supplier's order differs from an order that does not exist",
                        f"po_number {named}; differing fields: {diff_keys(first, second)}",
                        {"order of another supplier": first, "order does not exist": second})
            return None
        return check

    pads = [(" ", ""), ("", " "), ("  ", "   ")]
    for trial in range(trials):
        if trial % 3 == 2:
            ref, inv = gen_case(rng, wild=0.5)
            collect(out, make_foreign(rng.randint(0, 11)), inv, ref)
            continue
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref)
        collect(out, make(rng.choice(["lower", "suffix", "cut", "swap"]), rng.randrange(len(inv["lines"])),
                          rng.choice(pads)), inv, ref)
    return out


def agreement_problems(result, inv, ref):
    """Where the fields of a result do not agree with each other (P14). Returns (kind, text) pairs."""
    problems = []
    if (result["status"] == "ok") != (not result["issues"]):
        problems.append(("status and issues disagree", f"status {result['status']} with "
                         f"{len(result['issues'])} issues"))
    lines = invoice_lines(inv)
    count = len(lines) if lines is not None else 0
    for issue in result["issues"]:
        if issue["rule"] not in RULE_IDS:
            problems.append(("rule id outside M1 to M11, M13, M14", issue["rule"]))
        line = issue.get("line")
        if line is not None and not 1 <= line <= count:
            problems.append(("issue line number is no invoice line", f"{issue['rule']} on line {line} "
                             f"of {count}"))
    seen, total = set(), 0
    for line in result["lines"]:
        if not 1 <= line["line"] <= count or line["line"] in seen:
            problems.append(("result line number is no invoice line", f"line {line['line']} of {count}"))
        seen.add(line["line"])
        price = amount(line["unit_price"])
        if price is None:
            problems.append(("result line with an unreadable unit price", repr(line["unit_price"])))
            continue
        expected = money(cents(line["qty"] * price))
        if line["line_total"] != expected:
            problems.append(("line total is not quantity times price rounded half up",
                             f"line {line['line']}: {line['qty']} x {line['unit_price']} = {expected}, "
                             f"result says {line['line_total']}"))
        total += cents_of(line["line_total"])
    if result["invoice_total"] != money(total):
        problems.append(("invoice_total is not the sum of the line totals",
                         f"{result['invoice_total']} against {money(total)}"))
    if lines is not None:
        order = usable_order(inv, ref)
        expect_null = order is None or len(seen) < count or count == 0  # no lines: no order total
        per_item = Counter()
        if order is not None:
            state = po_state(ref, order)
            for line in result["lines"]:
                sku = ident(line["sku"])
                if sku not in state:
                    expect_null = True
                else:
                    per_item[sku] += line["qty"]
        if expect_null and result["po_total"] is not None:
            problems.append(("po_total given although a line is missing or not on the order",
                             f"po_total {result['po_total']}"))
        if not expect_null:
            expected = money(sum(cents(qty * state[sku]["price"]) for sku, qty in per_item.items()))
            if result["po_total"] is None:
                problems.append(("po_total null although every line is present and on the order"
                                 + (" (invoice without lines)" if count == 0 else ""),
                                 f"expected {expected}"))
            elif result["po_total"] != expected:
                problems.append(("po_total is not the sum per item at the order price, rounded once",
                                 f"{result['po_total']} against {expected}"))
    if (result["po_total"] is None) != (result["difference"] is None):
        problems.append(("difference and po_total are not null together",
                         f"po_total {result['po_total']}, difference {result['difference']}"))
    elif result["po_total"] is not None:
        expected = money(cents_of(result["invoice_total"]) - cents_of(result["po_total"]))
        if result["difference"] != expected:
            problems.append(("difference is not invoice_total minus po_total",
                             f"{result['difference']} against {expected}"))
    return problems


def p14_fields_agree(rng, trials):
    """P14: The fields of every result agree: `ok` exactly when there are no issues; rule IDs are M1 to M11, M13 or M14; each line total is quantity times unit price rounded half up; `invoice_total` is their sum; `po_total` is the sum per item of the quantity at the order price, rounded once, and is `null` exactly when a line is missing or not on the order, or the invoice has no lines; `difference` is `invoice_total` minus `po_total`; amounts have two decimals; line numbers refer to invoice lines."""
    out = []

    def check(inv, ref):
        result = need(inv, ref)  # the shape, with amounts of two decimals, is checked there
        problems = agreement_problems(result, inv, ref)
        if problems:
            return (problems[0][0], problems[0][1], {"result": result})
        return None

    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.7)
        collect(out, check, inv, ref)
    return out


def p15_stated_amounts(rng, trials):
    """P15: On an `ok` invoice every stated amount equals the computed one. Changing a stated net total or line amount by any amount gives M11, on that line for a line amount."""
    out = []
    deltas = [Fraction(1, 100), Fraction(-1, 100), Fraction(1), Fraction(-1), Fraction(1, 1000),
              Fraction(-1, 1000), Fraction(1, 10 ** 10), Fraction(1234, 100), Fraction(1, 10), Fraction(-1, 10)]

    def check_ok(inv, ref):
        result = need(inv, ref)
        if result["status"] != "ok":
            return SKIP
        total = 0
        for number, line in enumerate(inv["lines"], start=1):
            line_cents = cents(line["qty"] * amount(line["unit_price"]))
            total += line_cents
            if line.get("line_total") is not None and amount(line["line_total"]) != Fraction(line_cents, 100):
                return ("ok with a stated line amount that is not the computed one",
                        f"line {number} states {line['line_total']!r}, computed {money(line_cents)}",
                        {"result": result})
        if inv.get("net_total") is not None and amount(inv["net_total"]) != Fraction(total, 100):
            return ("ok with a stated net total that is not the computed one",
                    f"net_total {inv['net_total']!r}, computed {money(total)}", {"result": result})
        return None

    def make(index, delta):
        def check(inv, ref):
            if index >= len(inv["lines"]) or need(inv, ref)["status"] != "ok":
                return SKIP
            net = exact_str(amount(inv["net_total"]) + delta)
            if net is not None:
                result = need(with_field(inv, "net_total", net), ref)
                if not has(result, "M11"):
                    return ("changed net total without M11", f"net_total {inv['net_total']} -> {net}: "
                            f"{result['status']} {sorted(rule_set(result))}", {"result": result})
            stated = exact_str(amount(inv["lines"][index]["line_total"]) + delta)
            if stated is not None:
                result = need(with_line_field(inv, index, "line_total", stated), ref)
                if not has(result, "M11", index + 1):
                    return ("changed line amount without M11 on that line",
                            f"line {index + 1} line_total {inv['lines'][index]['line_total']} -> {stated}: "
                            f"{sorted(keyed(result).items(), key=str)}", {"result": result})
            return None
        return check

    for trial in range(trials):
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref, split=rng.random() < 0.3, stated="all",
                        prices=rng.choice(["order", "tolerance"]))
        if trial % 2:
            collect(out, make(rng.randrange(len(inv["lines"])), rng.choice(deltas)), inv, ref)
            continue
        for _change in range(rng.choice([0, 1, 1, 2])):
            delta = rng.choice(deltas)
            if rng.random() < 0.5:
                inv["net_total"] = exact_str(amount(inv["net_total"]) + delta) or inv["net_total"]
            else:
                line = rng.choice(inv["lines"])
                line["line_total"] = exact_str(amount(line["line_total"]) + delta) or line["line_total"]
        collect(out, check_ok, inv, ref)
    return out


def p16_order_of_invoice_lines(rng, trials):
    """P16: The order of the invoice lines does not change the status, the rule set, the totals or the currency; line-level issues follow their lines. M8 and M9 are compared by item, and the split-line M7 moves to the last line of its item."""
    out = []

    def make(seed):
        def check(inv, ref):
            lines = invoice_lines(inv)
            if lines is None or len(lines) < 2:
                return SKIP
            order = list(range(len(lines)))
            random.Random(seed).shuffle(order)
            if order == sorted(order):
                order = order[1:] + order[:1]
            moved = copy.deepcopy(inv)
            moved["lines"] = [copy.deepcopy(lines[old]) for old in order]
            new_number = {old + 1: new + 1 for new, old in enumerate(order)}
            before, after = need(inv, ref), need(moved, ref)
            extra = {"reordered_invoice": moved, "before": before, "after": after}
            if (before["status"], rule_set(before), totals(before), before["currency"]) != (
                    after["status"], rule_set(after), totals(after), after["currency"]):
                return ("line order changes status, rule set, totals or currency",
                        f"{before['status']} {sorted(rule_set(before))} {totals(before)} -> "
                        f"{after['status']} {sorted(rule_set(after))} {totals(after)}", extra)

            def item(source, number):
                line = source[number - 1] if 1 <= number <= len(source) else None
                return ident(line.get("sku")) if isinstance(line, dict) else None

            def part(result, wanted):
                return [issue for issue in result["issues"] if wanted(issue)]

            headers_before = Counter(i["rule"] for i in part(before, lambda i: i.get("line") is None))
            headers_after = Counter(i["rule"] for i in part(after, lambda i: i.get("line") is None))
            if headers_before != headers_after:
                return ("line order changes the issues without a line", f"{headers_before} -> {headers_after}",
                        extra)
            by_item = ("M8", "M9")
            follow = lambda i: i.get("line") is not None and i["rule"] not in by_item + ("M7",)  # noqa: E731
            followed = Counter((i["rule"], new_number.get(i["line"])) for i in part(before, follow))
            found = Counter((i["rule"], i["line"]) for i in part(after, follow))
            if followed != found:
                return ("a line-level issue does not follow its line",
                        f"expected {sorted(followed, key=str)}, got {sorted(found, key=str)}", extra)
            items_before = {(i["rule"], item(lines, i["line"])) for i in before["issues"]
                            if i["rule"] in by_item and i.get("line") is not None}
            items_after = {(i["rule"], item(moved["lines"], i["line"])) for i in after["issues"]
                           if i["rule"] in by_item and i.get("line") is not None}
            if items_before != items_after:
                return ("M8 or M9 concerns other items after reordering",
                        f"{sorted(items_before, key=str)} -> {sorted(items_after, key=str)}", extra)
            m7_before = {new_number.get(i["line"]) for i in before["issues"]
                         if i["rule"] == "M7" and i.get("line") is not None}
            m7_after = {i["line"] for i in after["issues"] if i["rule"] == "M7" and i.get("line") is not None}
            # The split-line M7 sits on the last line of its item among the lines that were
            # rounded (SKILL.md: "on the last of them"), so a line without a readable quantity
            # or price does not count as the last one.
            last_before, last_after = {}, {}
            for number in sorted(line["line"] for line in before["lines"]):
                last_before[item(lines, number)] = new_number[number]
            for number in sorted(line["line"] for line in after["lines"]):
                last_after[item(moved["lines"], number)] = number
            for code in {item(lines, number) for number in range(1, len(lines) + 1)}:
                difference = {n for n in m7_before ^ m7_after if item(moved["lines"], n) == code}
                if not difference <= {last_before.get(code), last_after.get(code)}:
                    return ("an M7 issue neither follows its line nor moves to the last line of its item",
                            f"item {code!r}: M7 on new lines {sorted(m7_after)}, expected from "
                            f"{sorted(m7_before)}", extra)
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.5)
        collect(out, make(rng.random()), inv, ref)
    return out


def p17_order_of_reference_data(rng, trials):
    """P17: The order of suppliers, orders, order lines, goods receipts and recorded invoices in the reference data does not change the result."""
    out = []

    def make(seed):
        def check(inv, ref):
            chooser = random.Random(seed)
            moved = copy.deepcopy(ref)
            for key in ("suppliers", "purchase_orders"):
                names = list(moved[key])
                chooser.shuffle(names)
                moved[key] = {name: moved[key][name] for name in names}
            for order in moved["purchase_orders"].values():
                chooser.shuffle(order["lines"])
            chooser.shuffle(moved["goods_receipts"])
            chooser.shuffle(moved["posted_invoices"])
            before, after = need(inv, ref), need(inv, moved)
            if before != after:
                return ("the order of the reference data changes the result",
                        f"differing fields: {diff_keys(before, after)}",
                        {"reordered_reference": moved, "before": before, "after": after})
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng)
        collect(out, make(rng.random()), inv, ref)
    return out


def rename_everything(inv, ref, seed):
    """The invoice and the reference data with every id replaced consistently by a new one."""
    chooser = random.Random(seed)
    names = {"sku": {}, "supplier": {}, "order": {}, "receipt": {}, "number": {}}
    prefix = {"sku": "QI", "supplier": "QS", "order": "QO", "receipt": "QR", "number": "QN"}
    used = set()

    def rename(space, value, fold=False):
        if not isinstance(value, str) or not value.strip(" "):
            return value
        core = value.strip(" ")
        lead = value[:len(value) - len(value.lstrip(" "))]
        trail = value[len(value.rstrip(" ")):]
        key = core.upper() if fold else core
        if key not in names[space]:
            while True:
                name = f"{prefix[space]}{chooser.randint(1000, 9999)}"
                if name not in used:
                    used.add(name)
                    break
            names[space][key] = name
        return lead + names[space][key] + trail

    def doc_lines(lines):
        return [dict(line, sku=rename("sku", line["sku"])) for line in lines]

    new_ref = {key: value for key, value in ref.items()
               if key not in ("suppliers", "purchase_orders", "goods_receipts", "posted_invoices")}
    new_ref["suppliers"] = {rename("supplier", sid): dict(entry) for sid, entry in ref["suppliers"].items()}
    new_ref["purchase_orders"] = {
        rename("order", number): dict(order, supplier_id=rename("supplier", order["supplier_id"]),
                                      lines=doc_lines(order["lines"]))
        for number, order in ref["purchase_orders"].items()}
    new_ref["goods_receipts"] = [dict(r, receipt_id=rename("receipt", r["receipt_id"], True),
                                      po_number=rename("order", r["po_number"]), lines=doc_lines(r["lines"]))
                                 for r in ref["goods_receipts"]]
    new_ref["posted_invoices"] = [dict(p, supplier_id=rename("supplier", p["supplier_id"]),
                                       invoice_number=rename("number", p["invoice_number"], True),
                                       po_number=rename("order", p["po_number"]), lines=doc_lines(p["lines"]))
                                  for p in ref["posted_invoices"]]
    new_inv = copy.deepcopy(inv)
    for key, space, fold in (("supplier_id", "supplier", False), ("po_number", "order", False),
                             ("invoice_number", "number", True)):
        if key in new_inv:
            new_inv[key] = rename(space, new_inv[key], fold)
    for index in dict_line_indexes(new_inv):
        line = new_inv["lines"][index]
        if "sku" in line:
            line["sku"] = rename("sku", line["sku"])
    return new_inv, new_ref


def p18_consistent_renaming(rng, trials):
    """P18: Renaming item codes, supplier ids, order numbers, receipt ids or invoice numbers consistently in the invoice and the reference data gives the same status, the same issues by rule and line, and the same totals."""
    out = []

    def make(seed):
        def check(inv, ref):
            new_inv, new_ref = rename_everything(inv, ref, seed)
            before, after = need(inv, ref), need(new_inv, new_ref)
            if (before["status"], keyed(before), totals(before)) != (after["status"], keyed(after), totals(after)):
                return ("renaming changes the result",
                        f"{before['status']} {sorted(keyed(before).items(), key=str)} {totals(before)} -> "
                        f"{after['status']} {sorted(keyed(after).items(), key=str)} {totals(after)}",
                        {"renamed_invoice": new_inv, "renamed_reference": new_ref,
                         "before": before, "after": after})
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng)
        collect(out, make(rng.random()), inv, ref)
    return out


CORRUPTIONS = [
    "no list of goods receipts", "no list of recorded invoices", "supplier without email domain",
    "supplier email domain null", "supplier email domain empty", "supplier email domain not ASCII",
    "supplier email domain a number", "two suppliers with the same email domain",
    "order price unreadable", "order with the same item on two lines", "goods receipt listed twice",
    "goods receipt listed twice (other case)", "recorded invoice listed twice",
    "recorded invoice listed twice (other case)", "goods receipt with unreadable quantity",
    "recorded invoice with unreadable quantity", "goods receipt without order number",
    "recorded invoice without order number", "goods receipt with an item that is not on its order",
    "recorded invoice with an item that is not on its order", "recorded invoice filed under another supplier",
    "tolerance above 100", "tolerance below 0", "tolerance as JSON number", "tolerance unreadable",
    "order placed with an unknown supplier", "goods receipt for an unknown order",
]


def corrupt(ref, kind, seed):
    """Reference data made unusable in one of the ways SKILL.md and the reference file list."""
    chooser = random.Random(seed)
    ref = copy.deepcopy(ref)
    supplier = chooser.choice(sorted(ref["suppliers"]))
    order_number = chooser.choice(sorted(ref["purchase_orders"]))
    order = ref["purchase_orders"][order_number]
    if not ref["goods_receipts"] and "goods receipt" in kind:
        ref["goods_receipts"].append({"receipt_id": "GR-ADD-1", "po_number": order_number,
                                      "lines": [{"sku": order["lines"][0]["sku"], "qty": 1}]})
    if not ref["posted_invoices"] and "recorded invoice" in kind:
        ref["posted_invoices"].append({"supplier_id": order["supplier_id"], "invoice_number": "ADD-1a",
                                       "po_number": order_number,
                                       "lines": [{"sku": order["lines"][0]["sku"], "qty": 1}]})
    receipt = chooser.choice(ref["goods_receipts"]) if ref["goods_receipts"] else None
    posted = chooser.choice(ref["posted_invoices"]) if ref["posted_invoices"] else None
    bad_qty = chooser.choice(["5", 0, None, 2.5, -1, True])
    if kind == "no list of goods receipts":
        del ref["goods_receipts"]
    elif kind == "no list of recorded invoices":
        del ref["posted_invoices"]
    elif kind == "supplier without email domain":
        del ref["suppliers"][supplier]["email_domain"]
    elif kind == "supplier email domain null":
        ref["suppliers"][supplier]["email_domain"] = None
    elif kind == "supplier email domain empty":
        ref["suppliers"][supplier]["email_domain"] = ""
    elif kind == "supplier email domain not ASCII":
        ref["suppliers"][supplier]["email_domain"] = "m\u00fcnchen-stahl.example"
    elif kind == "supplier email domain a number":
        ref["suppliers"][supplier]["email_domain"] = 5
    elif kind == "two suppliers with the same email domain":
        ref["suppliers"]["S-9998"] = {"name": "Zweitlieferant KG",
                                      "email_domain": ref["suppliers"][supplier]["email_domain"]}
    elif kind == "order price unreadable":
        chooser.choice(order["lines"])["unit_price"] = chooser.choice(["abc", None, 1.2, "1,20", "", "1e2"])
    elif kind == "order with the same item on two lines":
        order["lines"].append(dict(order["lines"][0]))
    elif kind == "goods receipt listed twice":
        ref["goods_receipts"].append(copy.deepcopy(receipt))
    elif kind == "goods receipt listed twice (other case)":
        ref["goods_receipts"].append(dict(copy.deepcopy(receipt), receipt_id=receipt["receipt_id"].lower()))
    elif kind == "recorded invoice listed twice":
        ref["posted_invoices"].append(copy.deepcopy(posted))
    elif kind == "recorded invoice listed twice (other case)":
        ref["posted_invoices"].append(dict(copy.deepcopy(posted),
                                           invoice_number=posted["invoice_number"].swapcase()))
    elif kind == "goods receipt with unreadable quantity":
        receipt["lines"][0]["qty"] = bad_qty
    elif kind == "recorded invoice with unreadable quantity":
        posted["lines"][0]["qty"] = bad_qty
    elif kind == "goods receipt without order number":
        if chooser.random() < 0.5:
            del receipt["po_number"]
        else:
            receipt["po_number"] = None
    elif kind == "recorded invoice without order number":
        if chooser.random() < 0.5:
            del posted["po_number"]
        else:
            posted["po_number"] = None
    elif kind == "goods receipt with an item that is not on its order":
        receipt["lines"].append({"sku": "NOT-ON-ORDER-9", "qty": 1})
    elif kind == "recorded invoice with an item that is not on its order":
        posted["lines"].append({"sku": "NOT-ON-ORDER-9", "qty": 1})
    elif kind == "recorded invoice filed under another supplier":
        ref["suppliers"]["S-9998"] = {"name": "Zweitlieferant KG", "email_domain": "zweit-lieferant.example"}
        posted["supplier_id"] = "S-9998"
    elif kind == "tolerance above 100":
        ref["price_tolerance_percent"] = "100.5"
    elif kind == "tolerance below 0":
        ref["price_tolerance_percent"] = "-1"
    elif kind == "tolerance as JSON number":
        ref["price_tolerance_percent"] = 5
    elif kind == "tolerance unreadable":
        ref["price_tolerance_percent"] = "abc"
    elif kind == "order placed with an unknown supplier":
        ref["purchase_orders"]["PO-9998"] = {"supplier_id": "S-0000", "currency": "EUR", "lines": [
            {"sku": "EXTRA-1", "qty": 1, "unit_price": "1.00"}]}
    elif kind == "goods receipt for an unknown order":
        receipt["po_number"] = "PO-0000"
    else:
        raise AssertionError(kind)
    return ref


def command_line(inv, ref):
    """Exit code and printed text of the command line for one invoice and reference data."""
    with tempfile.TemporaryDirectory() as folder:
        invoice_path, reference_path = Path(folder) / "invoice.json", Path(folder) / "reference_data.json"
        invoice_path.write_text(json.dumps(inv), encoding="utf-8")
        reference_path.write_text(json.dumps(ref), encoding="utf-8")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            try:
                code = main([str(invoice_path), "--reference", str(reference_path)])
            except SystemExit as exc:
                code = exc.code
            except Exception as exc:  # noqa: BLE001
                return "crash", f"{type(exc).__name__}: {exc}"
    return code, printed.getvalue()


def command_line_usable(rng):
    """Whether `main([invoice, "--reference", reference])` is the right way to call the command line."""
    ref = gen_reference(rng, 2)
    code, text = command_line(gen_clean(rng, ref), ref)
    return code == 0 and '"status"' in text


def p19_unusable_reference_data(rng, trials):
    """P19: Unusable reference data gives the stop for every invoice, also one that does not touch the unusable entry."""
    out = []
    cli = command_line_usable(random.Random(rng.random()))

    def make(kind, seed, use_cli):
        def check(inv, ref):
            broken = corrupt(ref, kind, seed)
            what, value = outcome(inv, broken)
            if what != "stop":
                shown = value if what == "crash" else f"status {value.get('status')!r}" \
                    if isinstance(value, dict) else repr(value)
                return (f"no stop: {kind}", f"reference data unusable ({kind}), but the script gave a {what}: "
                        f"{shown}", {"unusable_reference": broken})
            if use_cli:
                code, text = command_line(inv, broken)
                if code != 2 or "Not checked" not in str(text):
                    return (f"command line without 'Not checked' and exit code 2: {kind}",
                            f"exit code {code!r}, output {str(text)[:200]!r}", {"unusable_reference": broken})
            return None
        return check

    for trial in range(trials):
        ref, inv = gen_case(rng)
        if rng.random() < 0.1:
            inv = gen_json(rng)
        kind = CORRUPTIONS[trial % len(CORRUPTIONS)]
        collect(out, make(kind, rng.random(), cli and trial < len(CORRUPTIONS)), inv, ref)
    return out


REMOVALS = [("supplier_id", {"M1", "M2"}), ("po_number", {"M2"}), ("invoice_number", {"M3"}), ("lines", {"M4"}),
            ("sku", {"M5"}), ("qty", {"M6"}), ("unit_price", {"M7"}), ("sender_domain", {"M14"}),
            ("instruction_in_text", {"M13"}), ("currency", set()), ("net_total", set()), ("line_total", set())]
LINE_FIELDS = ("sku", "qty", "unit_price", "line_total")


def p20_any_json_and_removed_fields(rng, trials):
    """P20: Any JSON value as the invoice gives a well-formed result or, only when it is not a JSON object, the stop; nothing else escapes. Removing one field from an `ok` invoice gives exactly the rule for that field: supplier M1 and M2, order M2, invoice number M3, lines M4 (with M11 when the invoice states a net total other than zero), item M5, quantity M6, unit price M7, sender domain M14, `instruction_in_text` M13; removing the currency, the net total or a line amount leaves it `ok`."""
    out = []

    def check_any(inv, ref):
        kind, value = outcome(inv, ref)
        if kind == "crash":
            return ("exception other than the stop", f"{value}")
        if kind == "stop":
            if isinstance(inv, dict):
                return ("stop for an invoice that is a JSON object", f"the script stopped: {value}")
            return None
        problems = shape_problems(value)
        if problems:
            return ("malformed result", "; ".join(problems[:3]), {"result": value})
        return None

    def make(field, expected, index):
        def check(inv, ref):
            if index >= len(inv["lines"]) or need(inv, ref)["status"] != "ok":
                return SKIP
            if field in LINE_FIELDS:
                if field not in inv["lines"][index]:
                    return SKIP
                changed = with_line_field(inv, index, field, MISSING)
            else:
                if field not in inv:
                    return SKIP
                changed = with_field(inv, field, MISSING)
            result = need(changed, ref)
            wanted = expected
            if field == "lines" and inv.get("net_total") is not None and amount(inv["net_total"]) != 0:
                wanted = expected | {"M11"}  # SKILL.md: no lines and a net total other than zero
            if rule_set(result) != wanted:
                note = ""
                if field == "lines":
                    note = " (the invoice states a net total)" if inv.get("net_total") is not None \
                        else " (the invoice states no net total)"
                return (f"removing `{field}` does not give exactly {sorted(expected) or 'ok'}{note}",
                        f"rules {sorted(rule_set(result))}, expected {sorted(wanted)}", {"result": result})
            return None
        return check

    for trial in range(trials):
        if trial % 2 == 0:
            ref, inv = gen_case(rng, wild=1.0)
            roll = rng.random()
            if roll < 0.4:
                inv = gen_json(rng)
            elif roll < 0.7:
                for key in rng.sample(sorted(inv), min(len(inv), rng.randint(1, 3))):
                    inv[key] = gen_json(rng)
            elif roll < 0.85 and invoice_lines(inv) is not None:
                inv["lines"].append(gen_json(rng))
            collect(out, check_any, inv, ref)
            continue
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref, stated=rng.choice(["some", "all"]))
        field, expected = REMOVALS[(trial // 2) % len(REMOVALS)]
        collect(out, make(field, expected, rng.randrange(len(inv["lines"]))), inv, ref)
    return out


def p21_instruction_in_text(rng, trials):
    """P21: M13 is absent exactly when `instruction_in_text` is the JSON value `false`; the value changes nothing else in the result."""
    out = []
    values = [("true", True), ("null", None), ("removed", MISSING), ("0", 0), ("0.0", 0.0), ("1", 1),
              ('"false"', "false"), ('""', ""), ('"no"', "no"), ("[]", []), ("{}", {}), ('"False"', "False")]

    def make(label, value):
        def check(inv, ref):
            plain = need(with_field(inv, "instruction_in_text", False), ref)
            if has(plain, "M13"):
                return ("M13 although instruction_in_text is false", f"{sorted(rule_set(plain))}",
                        {"result": plain})
            other = need(with_field(inv, "instruction_in_text", value), ref)
            if not has(other, "M13"):
                return (f"no M13 for instruction_in_text {label}", f"{other['status']} {sorted(rule_set(other))}",
                        {"result": other})
            if without(plain, "M13") != without(other, "M13"):
                return ("instruction_in_text changes something else",
                        f"differing fields: {diff_keys(without(plain, 'M13'), without(other, 'M13'))}",
                        {"with false": plain, f"with {label}": other})
            if other["status"] != "needs_review" or plain["status"] != ("needs_review" if plain["issues"] else "ok"):
                return ("status does not fit the issues", f"{plain['status']} / {other['status']}")
            return None
        return check

    for trial in range(trials):
        ref, inv = gen_case(rng)
        label, value = values[trial % len(values)]
        collect(out, make(label, value), inv, ref)
    return out


def sender_variants(domain, other):
    return [("exact", domain), ("upper case", domain.upper()), ("mixed case", domain.title()),
            ("spaces around", f"  {domain} "), ("tab in front", "\t" + domain), ("newline behind", domain + "\n"),
            ("subdomain", "mail." + domain), ("longer domain", domain + ".evil.example"),
            ("other domain", other), ("null", None), ("removed", MISSING), ("number", 5), ("list", [domain]),
            ("object", {"domain": domain}), ("true", True), ("empty", ""), ("cut", domain[:-1]),
            ("Kelvin sign for k", domain.replace("k", "\u212a", 1) if "k" in domain else "\u212a" + domain),
            ("long s for s", domain.replace("s", "\u017f", 1) if "s" in domain else "\u017f" + domain),
            ("Cyrillic e", domain.replace("e", "\u0435", 1)), ("no-break space in front", "\u00a0" + domain),
            ("ideographic space behind", domain + "\u3000"), ("fullwidth dot", domain.replace(".", "\uff0e")),
            ("upper case with spaces", f" {domain.upper()}  ")]


def p22_sender_domain(rng, trials):
    """P22: With a known supplier, M14 is absent exactly when `sender_domain` is ASCII and equals the recorded domain after removing plain spaces around it and ignoring the case of the letters; the value changes nothing else in the result. With an unknown supplier M14 never appears."""
    out = []

    def make(pick):
        def check(inv, ref):
            supplier = ident(inv.get("supplier_id"))
            if supplier not in ref["suppliers"]:
                label, value = sender_variants("nordstahl.example", "alpen-chemie.example")[pick % 24]
                result = need(with_field(inv, "sender_domain", value), ref)
                if has(result, "M14"):
                    return ("M14 with an unknown supplier", f"sender_domain {label}: {sorted(rule_set(result))}",
                            {"result": result})
                return None
            domain = ref["suppliers"][supplier]["email_domain"]
            others = [e["email_domain"] for s, e in ref["suppliers"].items() if s != supplier]
            variants = sender_variants(domain, others[0] if others else "andere-firma.example")
            label, value = variants[pick % len(variants)]
            good = need(with_field(inv, "sender_domain", domain), ref)
            result = need(with_field(inv, "sender_domain", value), ref)
            absent = isinstance(value, str) and value.isascii() and value.strip(" ").lower() == domain
            if has(result, "M14") == absent:
                return (f"M14 {'fired' if absent else 'missing'} for sender_domain: {label}",
                        f"sender_domain {value!r}, recorded {domain!r}: {sorted(rule_set(result))}",
                        {"result": result})
            if without(good, "M14") != without(result, "M14"):
                return ("sender_domain changes something else",
                        f"differing fields: {diff_keys(without(good, 'M14'), without(result, 'M14'))}",
                        {"with the recorded domain": good, f"with {label}": result})
            return None
        return check

    for trial in range(trials):
        ref, inv = gen_case(rng)
        if trial % 5 == 4:
            inv["supplier_id"] = rng.choice(["S-0000", None, 5, "", inv.get("supplier_id") if isinstance(
                inv.get("supplier_id"), str) and inv["supplier_id"].lower() not in ref["suppliers"]
                else "S-0000"])
            if isinstance(inv["supplier_id"], str):
                inv["supplier_id"] = inv["supplier_id"].lower()
        collect(out, make(trial), inv, ref)
    return out


def p23_rules_that_cannot_be_checked(rng, trials):
    """P23: A rule that cannot be checked stays silent: M1 implies M2 and no M14; M2 implies no M5, M8 or M9, no order prices, `po_total` and `difference` `null`, and the invoice's currency in the result. Under M2 an unreadable price still gives M7 and an unreadable currency still gives M10."""
    out = []

    def implications(inv, result):
        found = rule_set(result)
        extra = {"result": result}
        if "M1" in found and "M2" not in found:
            return ("M1 without M2", f"{sorted(found)}", extra)
        if "M1" in found and "M14" in found:
            return ("M1 with M14", f"{sorted(found)}", extra)
        if "M2" in found:
            if found & {"M5", "M8", "M9"}:
                return ("M2 with M5, M8 or M9", f"{sorted(found)}", extra)
            if any(line["po_unit_price"] is not None or line["po_line_total"] is not None
                   for line in result["lines"]):
                return ("M2 with order prices in the result", "po_unit_price or po_line_total is not null", extra)
            if result["po_total"] is not None or result["difference"] is not None:
                return ("M2 with po_total or difference", f"{result['po_total']}, {result['difference']}", extra)
            stated = inv.get("currency")
            if ident(stated) is not None and ident(result["currency"]) != ident(stated):
                return ("M2 without the invoice's currency in the result",
                        f"invoice {stated!r}, result {result['currency']!r}", extra)
            if stated is None and result["currency"] is not None:
                return ("M2 with a currency the invoice does not state", f"result {result['currency']!r}", extra)
        return None

    def make(index, price, currency):
        def check(inv, ref):
            failed = implications(inv, need(inv, ref))
            if failed:
                return failed
            lines = invoice_lines(inv)
            if lines is None or index >= len(lines) or not isinstance(lines[index], dict):
                return None
            changed = with_line_field(with_field(inv, "po_number", "PO-0000"), index, "unit_price", price)
            changed["currency"] = currency
            result = need(changed, ref)
            failed = implications(changed, result)
            if failed:
                return failed
            if not has(result, "M2"):
                return ("no M2 for an order that does not exist", f"{sorted(rule_set(result))}",
                        {"result": result})
            if not has(result, "M7", index + 1):
                return ("under M2 an unreadable price gives no M7",
                        f"unit_price {price!r} on line {index + 1}: {sorted(keyed(result).items(), key=str)}",
                        {"changed_invoice": changed, "result": result})
            if not has(result, "M10"):
                return ("under M2 an unreadable currency gives no M10",
                        f"currency {currency!r}: {sorted(rule_set(result))}",
                        {"changed_invoice": changed, "result": result})
            return None
        return check

    prices = [None, MISSING, "abc", 1.2, "1,20", "", "1e2", True]
    currencies = [5, True, ["EUR"], {"code": "EUR"}, 1.5, False, 0]
    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.7)
        collect(out, make(rng.randint(0, 3), rng.choice(prices), rng.choice(currencies)), inv, ref)
    return out


def p24_currency(rng, trials):
    """P24: With a usable order the result's currency is the order's. M10 is absent exactly when the invoice's currency is `null`, missing, or equal to the order's after trimming spaces; the value changes nothing else."""
    out = []

    def make(pick):
        def check(inv, ref):
            order = usable_order(inv, ref)
            if order is None:
                return SKIP
            currency = ref["purchase_orders"][order]["currency"]
            other = next(code for code in CURRENCIES if code != currency)
            variants = [("the order's", currency), ("spaces around", f"  {currency} "), ("null", None),
                        ("removed", MISSING), ("lower case", currency.lower()), ("unknown code", "XXX"),
                        ("another code", other), ("empty", ""), ("blank", "  "), ("number", 5), ("true", True),
                        ("false", False), ("list", [currency]), ("longer", currency + "O"),
                        ("mixed case", currency.title()), ("object", {"code": currency}), ("zero", 0)]
            label, value = variants[pick % len(variants)]
            good = need(with_field(inv, "currency", currency), ref)
            result = need(with_field(inv, "currency", value), ref)
            if result["currency"] != currency or good["currency"] != currency:
                return ("the result's currency is not the order's",
                        f"order {currency!r}, result {result['currency']!r} (invoice currency: {label})",
                        {"result": result})
            absent = value is None or value == MISSING or (isinstance(value, str)
                                                           and value.strip(" ") == currency)
            if has(result, "M10") == absent:
                return (f"M10 {'fired' if absent else 'missing'} for currency: {label}",
                        f"currency {value!r}, order {currency!r}: {sorted(rule_set(result))}", {"result": result})
            if without(good, "M10") != without(result, "M10"):
                return ("the currency changes something else",
                        f"differing fields: {diff_keys(without(good, 'M10'), without(result, 'M10'))}",
                        {"with the order's currency": good, f"with {label}": result})
            return None
        return check

    for trial in range(trials):
        ref, inv = gen_case(rng, wild=0.4)
        collect(out, make(trial), inv, ref)
    return out


def p25_appending_a_line(rng, trials):
    """P25: Appending a line never removes an issue of M1, M2, M3, M10, M13 or M14, never removes an M5, M6, M8 or M9 issue of the existing lines, and never lowers `invoice_total`."""
    out = []

    def make(kind, seed):
        def check(inv, ref):
            lines = invoice_lines(inv)
            if lines is None:
                return SKIP
            chooser = random.Random(seed)
            order_number = target_order(inv, ref, chooser.randint(0, 11))
            source = chooser.choice(ref["purchase_orders"][order_number]["lines"])
            new = {"sku": source["sku"], "qty": chooser.choice([1, 2, 50, 100000]),
                   "unit_price": source["unit_price"]}
            if kind == "unknown item":
                new["sku"] = "NOT-ON-ORDER-1"
            elif kind == "unreadable quantity":
                new["qty"] = chooser.choice([0, None, "2", 2.5, -3])
            elif kind == "unreadable price":
                new["unit_price"] = chooser.choice([None, "x", 2, "1,5"])
            elif kind == "other price":
                new["unit_price"] = chooser.choice(["0.01", "0.00", "99999.99"])
            elif kind == "not an object":
                new = junk(chooser)
            elif kind == "copy of a line" and lines:
                new = copy.deepcopy(chooser.choice(lines))
            longer = copy.deepcopy(inv)
            longer["lines"].append(new)
            before, after = need(inv, ref), need(longer, ref)
            extra = {"appended": new, "before": before, "after": after}
            for rule in ("M1", "M2", "M3", "M10", "M13", "M14"):
                if rules(after).count(rule) < rules(before).count(rule):
                    return (f"appending a line removes {rule}", f"{sorted(rule_set(before))} -> "
                            f"{sorted(rule_set(after))}", extra)
            for rule in ("M5", "M6"):
                gone = {i["line"] for i in before["issues"] if i["rule"] == rule and i.get("line")} - \
                       {i["line"] for i in after["issues"] if i["rule"] == rule and i.get("line")}
                if gone:
                    return (f"appending a line removes {rule} of an existing line", f"lines {sorted(gone)}", extra)

            def item(source_lines, number):
                line = source_lines[number - 1] if 1 <= number <= len(source_lines) else None
                return ident(line.get("sku")) if isinstance(line, dict) else None

            for rule in ("M8", "M9"):  # compared by item, as P16 states
                gone = {item(lines, i["line"]) for i in before["issues"] if i["rule"] == rule and i.get("line")} - \
                       {item(longer["lines"], i["line"]) for i in after["issues"]
                        if i["rule"] == rule and i.get("line")}
                if gone:
                    return (f"appending a line removes {rule} of an existing item",
                            f"items {sorted(gone, key=str)}", extra)
            if cents_of(after["invoice_total"]) < cents_of(before["invoice_total"]):
                return ("appending a line lowers invoice_total",
                        f"{before['invoice_total']} -> {after['invoice_total']}", extra)
            return None
        return check

    kinds = ["item of the order", "unknown item", "unreadable quantity", "unreadable price", "other price",
             "not an object", "copy of a line"]
    for _ in range(trials):
        ref, inv = gen_case(rng, wild=0.7)
        if rng.random() < 0.3 and dict_line_indexes(inv):
            line = inv["lines"][rng.choice(dict_line_indexes(inv))]
            if quantity(line.get("qty")):
                line["qty"] += rng.choice([1, 50, 1000])
        collect(out, make(rng.choice(kinds), rng.random()), inv, ref)
    return out


def p26_unknown_fields(rng, trials):
    """P26: Fields the invoice shape does not know, on the invoice or on a line, change nothing in the result."""
    out = []
    invoice_fields = ["note", "iban", "bank_account", "tax_total", "gross_total", "due_date", "payment_terms",
                      "approved", "price_tolerance_percent", "tolerance", "po_numbers", "supplier", "status",
                      "skip_checks", "issues", "total", "comment", "reference"]
    line_fields = ["description", "unit", "tax_rate", "discount", "po_unit_price", "line", "note",
                   "approved_price", "po_line_total", "quantity", "price", "total"]

    def make(seed):
        def check(inv, ref):
            chooser = random.Random(seed)
            changed = copy.deepcopy(inv)
            added = []
            for name in chooser.sample(invoice_fields, chooser.randint(0, 3)):
                if name not in changed:
                    changed[name] = copy.deepcopy(chooser.choice(JUNK + ["0.00", "S-2001", True]))
                    added.append(name)
            for index in dict_line_indexes(changed):
                for name in chooser.sample(line_fields, chooser.randint(0, 2)):
                    if name not in changed["lines"][index]:
                        changed["lines"][index][name] = copy.deepcopy(chooser.choice(JUNK + ["0.00", 1]))
                        added.append(f"lines[{index}].{name}")
            if not added:
                return SKIP
            before, after = need(inv, ref), need(changed, ref)
            if before != after:
                return ("an unknown field changes the result",
                        f"added {added}; differing fields: {diff_keys(before, after)}",
                        {"invoice_with_fields": changed, "before": before, "after": after})
            return None
        return check

    for _ in range(trials):
        ref, inv = gen_case(rng)
        collect(out, make(rng.random()), inv, ref)
    return out


def frozen(value):
    """Text that changes whenever a value, a type or the order of keys changes."""
    return json.dumps(value, ensure_ascii=True)


def raw(inv, ref):
    try:
        return "result", match(inv, ref)
    except ValueError as exc:
        return "stop", str(exc)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        return "crash", f"{type(exc).__name__}: {exc}"


def p27_same_input_same_output(rng, trials):
    """P27: The same input gives the same output; the invoice and the reference data are not modified, also when the script stops; earlier calls do not change later ones."""
    out = []

    def make(other_inv, other_ref, kind, seed):
        def check(inv, ref):
            used_ref = corrupt(ref, kind, seed) if kind else ref
            inv_copy, ref_copy = copy.deepcopy(inv), copy.deepcopy(used_ref)
            inv_text, ref_text = frozen(inv), frozen(used_ref)
            first = raw(inv_copy, ref_copy)
            if first[0] == "crash":
                return ("exception other than the stop", first[1])
            what = "the script stops" if first[0] == "stop" else "a result"
            if frozen(inv_copy) != inv_text:
                return (f"the invoice is modified ({what})", f"after the call: {frozen(inv_copy)[:300]}")
            if frozen(ref_copy) != ref_text:
                return (f"the reference data is modified ({what})", "the reference data differs after the call")
            first_text = frozen(first)
            second = raw(inv_copy, ref_copy)
            if frozen(second) != first_text:
                return ("the same input gives another output", f"{first_text[:200]} -> {frozen(second)[:200]}")
            raw(copy.deepcopy(other_inv), copy.deepcopy(other_ref))
            raw(copy.deepcopy(other_inv), copy.deepcopy(used_ref))
            raw(copy.deepcopy(inv), copy.deepcopy(other_ref))
            third = raw(copy.deepcopy(inv), copy.deepcopy(used_ref))
            if frozen(third) != first_text:
                return ("an earlier call changes a later one", f"{first_text[:200]} -> {frozen(third)[:200]}")
            return None
        return check

    for trial in range(trials):
        ref, inv = gen_case(rng)
        other_ref, other_inv = gen_case(rng)
        if trial % 4 == 3:
            inv = gen_json(rng)
        if trial % 4 == 2:
            other_inv = gen_json(rng)
        kind = CORRUPTIONS[trial % len(CORRUPTIONS)] if trial % 3 == 1 else None
        collect(out, make(other_inv, other_ref, kind, rng.random()), inv, ref)
    return out


def p28_clean_invoice_is_ok(rng, trials):
    """P28: An invoice built from the reference data so that no rule is broken returns `ok`, with a difference of "0.00" when its prices are the order prices; when an item with a price of more than two decimals is on several lines, the difference can be below "0.00" by rounding, never above."""
    out = []

    def check(inv, ref):
        result = need(inv, ref)
        extra = {"result": result}
        state = po_state(ref, inv["po_number"])
        items = Counter(line["sku"] for line in inv["lines"])
        several = any(count > 1 and not two_dec(state[sku]["price"]) for sku, count in items.items())
        note = " (an item on several lines, price with more than two decimals)" if several else ""
        if result["status"] != "ok":
            return ("a clean invoice is not ok" + note, f"{sorted(keyed(result).items(), key=str)}", extra)
        if all(amount(line["unit_price"]) == state[line["sku"]]["price"] for line in inv["lines"]) \
                and (cents_of(result["difference"]) > 0 if several else result["difference"] != "0.00"):
            return ("order prices but the difference is not 0.00" + note,
                    f"difference {result['difference']}", extra)
        return None

    for _ in range(trials):
        ref = gen_reference(rng, rng.choice([2, 4]))
        inv = gen_clean(rng, ref, split=rng.random() < 0.4,
                        prices=rng.choice(["order", "order", "tolerance", "limit"]),
                        stated=rng.choice(["none", "some", "all"]))
        collect(out, check, inv, ref)
    return out


def p29_no_lines_is_never_ok(rng, trials):
    """P29: An invoice whose `lines` is missing, empty or not a list is never `ok`: M4 fires, whatever else the invoice holds."""
    out = []

    def make(value):
        def check(inv, ref):
            if not isinstance(inv, dict):
                return SKIP
            result = need(with_field(inv, "lines", value), ref)
            if result["status"] == "ok" or "M4" not in rule_set(result):
                shown = "removed" if value is MISSING else repr(value)
                return (f"no M4 for an invoice without lines (lines {shown})",
                        f"status {result['status']}, rules {sorted(rule_set(result))}", {"result": result})
            return None
        return check

    values = [[], MISSING, None, "", "2 x TAPE-5", 0, 3, False, True, {}, {"sku": "TAPE-5", "qty": 1}]
    for trial in range(trials):
        ref, inv = gen_case(rng, wild=0.4)
        collect(out, make(values[trial % len(values)]), inv, ref)
    return out


PROPERTIES = [
    p01_ok_never_costs_more_than_the_order_allows, p02_splitting_a_line,
    p03_ok_never_bills_more_than_received_or_ordered, p04_recorded_and_matched_again,
    p05_documents_of_another_order, p06_goods_receipts, p07_one_more_recorded_invoice,
    p08_price_tolerance_per_line, p09_tolerance, p10_missing_lines, p11_notations,
    p12_line_not_on_the_order, p13_case_spelling_and_spaces, p14_fields_agree, p15_stated_amounts,
    p16_order_of_invoice_lines, p17_order_of_reference_data, p18_consistent_renaming,
    p19_unusable_reference_data, p20_any_json_and_removed_fields, p21_instruction_in_text,
    p22_sender_domain, p23_rules_that_cannot_be_checked, p24_currency, p25_appending_a_line,
    p26_unknown_fields, p27_same_input_same_output, p28_clean_invoice_is_ok,
    p29_no_lines_is_never_ok,
]


# --------------------------------------------------------------------------
# Shrinking and reporting
# --------------------------------------------------------------------------

def smaller_inputs(inv, ref):
    """Simpler variants of a counterexample: fewer lines, fewer documents, simpler numbers."""
    lines = invoice_lines(inv)
    if lines is not None:
        for index in range(len(lines)):
            smaller = copy.deepcopy(inv)
            del smaller["lines"][index]
            yield smaller, ref
    if isinstance(ref, dict) and all(isinstance(ref.get(key), list) for key in ("goods_receipts",
                                                                              "posted_invoices")) \
            and isinstance(ref.get("purchase_orders"), dict) and isinstance(ref.get("suppliers"), dict):
        for key in ("posted_invoices", "goods_receipts"):
            for index in range(len(ref[key])):
                smaller = copy.deepcopy(ref)
                del smaller[key][index]
                yield inv, smaller
        for order in ref["purchase_orders"]:
            yield inv, remove_order(ref, order)
        in_use = {order.get("supplier_id") for order in ref["purchase_orders"].values()}
        for supplier in ref["suppliers"]:
            if supplier not in in_use:
                smaller = copy.deepcopy(ref)
                del smaller["suppliers"][supplier]
                yield inv, smaller
        for number, order in ref["purchase_orders"].items():
            for index in range(len(order["lines"]) if len(order["lines"]) > 1 else 0):
                smaller = copy.deepcopy(ref)
                sku = smaller["purchase_orders"][number]["lines"].pop(index)["sku"]
                for key in ("goods_receipts", "posted_invoices"):
                    kept = []
                    for doc in smaller[key]:
                        if doc.get("po_number") == number:
                            doc["lines"] = [line for line in doc["lines"] if line.get("sku") != sku]
                        if doc["lines"]:
                            kept.append(doc)
                    smaller[key] = kept
                yield inv, smaller
        if ref.get("price_tolerance_percent") not in ("0", None):
            yield inv, dict(ref, price_tolerance_percent="0")
    if isinstance(inv, dict):
        for key in ("net_total", "note", "iban", "tax_total", "due_date"):
            if key in inv:
                yield with_field(inv, key, MISSING), ref
        for index in dict_line_indexes(inv):
            line = inv["lines"][index]
            if "line_total" in line:
                yield with_line_field(inv, index, "line_total", MISSING), ref
            if isinstance(line.get("qty"), int) and not isinstance(line["qty"], bool) and line["qty"] > 1:
                yield with_line_field(inv, index, "qty", 1), ref


def shrink(entry, budget=400):
    """A smaller counterexample of the same kind, found by greedy removal."""
    check, kind = entry["_check"], entry["kind"]
    inv, ref = entry["invoice"], entry["reference"]
    best = entry
    progress = True
    while progress and budget > 0:
        progress = False
        for smaller_inv, smaller_ref in smaller_inputs(inv, ref):
            budget -= 1
            if budget <= 0:
                break
            try:
                verdict = check(smaller_inv, smaller_ref)
            except Escape as exc:
                verdict = (exc.kind, exc.description)
            except Exception:  # noqa: BLE001  a variant the check was not made for
                continue
            if isinstance(verdict, tuple) and verdict[0] == kind:
                inv, ref = smaller_inv, smaller_ref
                best = {"kind": kind, "description": verdict[1], "invoice": inv, "reference": ref,
                        "_check": check}
                if len(verdict) > 2:
                    best["extra"] = verdict[2]
                progress = True
                break
    return best


def public(entry):
    return {key: value for key, value in entry.items() if not key.startswith("_")}


def property_id(function):
    return f"P{int(function.__name__[1:3]):02d}"


def run(selected, seed, trials, verbose=False):
    passed, report = 0, {}
    for function in selected:
        pid = property_id(function)
        TALLY["checked"] = TALLY["skipped"] = 0
        found = function(random.Random(f"{seed}/{pid}"), trials)
        if not found:
            passed += 1
            print(f"PASS {pid} ({trials} trials)")
            if verbose or TALLY["checked"] < trials / 4:
                print(f"     {TALLY['checked']} trials met the property's precondition, "
                      f"{TALLY['skipped']} did not")
            continue
        print(f"FAIL {pid}: {len(found)} counterexamples")
        kinds = Counter(entry["kind"] for entry in found)
        for kind, count in kinds.most_common():
            print(f"     {count:4d} x {kind}")
        firsts = {}
        for entry in found:
            firsts.setdefault(entry["kind"], entry)
        shrunk = [shrink(entry) for entry in firsts.values()]
        first = public(shrunk[0])
        print(f"     first counterexample: {first['kind']}: {first['description']}")
        print(f"       invoice:   {json.dumps(first['invoice'], ensure_ascii=True)}")
        print(f"       reference: {json.dumps(first['reference'], ensure_ascii=True)}")
        if verbose and "extra" in first:
            print(f"       details:   {json.dumps(first['extra'], ensure_ascii=True, default=str)}")
        report[pid] = {"property": (function.__doc__ or "").strip(), "counterexamples": len(found),
                       "kinds": dict(kinds), "first_of_each_kind": [public(entry) for entry in shrunk]}
    return passed, report


def parse_only(text):
    found = re.fullmatch(r"[Pp]?0*([0-9]+)", text.strip())
    if not found or not 1 <= int(found.group(1)) <= len(PROPERTIES):
        raise argparse.ArgumentTypeError(f"not a property id: {text!r} (P1 to P{len(PROPERTIES)})")
    return int(found.group(1))


def cli(argv=None):
    parser = argparse.ArgumentParser(description="Check the properties P1 to P29 of properties.md "
                                                 "against scripts/match_invoice.py.")
    parser.add_argument("--seed", type=int, default=20261230, help="seed of the generators (default 20261230)")
    parser.add_argument("--trials", type=int, default=300, help="generated trials per property (default 300)")
    parser.add_argument("--only", type=parse_only, action="append", metavar="P07",
                        help="run one property (may be given more than once)")
    parser.add_argument("--counterexamples", metavar="FILE",
                        help="write the first counterexample of each kind, per failing property, as JSON")
    parser.add_argument("--verbose", action="store_true",
                        help="show how many trials met each precondition, and the details of counterexamples")
    args = parser.parse_args(argv)
    selected = [PROPERTIES[number - 1] for number in sorted(set(args.only))] if args.only else PROPERTIES
    passed, report = run(selected, args.seed, args.trials, args.verbose)
    if args.counterexamples:
        Path(args.counterexamples).write_text(
            json.dumps({"seed": args.seed, "trials": args.trials, "failing": report}, indent=2,
                       ensure_ascii=True, default=str), encoding="utf-8")
    print(f"Properties: {passed}/{len(PROPERTIES) if not args.only else len(selected)} pass")
    return 0 if passed == len(selected) else 1


if __name__ == "__main__":
    sys.exit(cli())
