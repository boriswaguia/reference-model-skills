---
name: scor-order-entry
description: Enter a customer sales order from an email, PDF or message, following the SCOR "Order" process. Use when a customer order arrives as unstructured text and must become a checked order record. The LLM extracts the order; a script checks every business rule and computes all amounts.
---

# SCOR Order: enter a customer order

You turn an incoming customer order (email, PDF text, chat message) into a structured order, then run the validation script. You never compute prices, totals or stock yourself: the script does.

## Steps

1. **Extract** the order from the text into this JSON shape. Copy values exactly as written; do not guess.

   ```json
   {
     "customer_id": "C-1001",
     "currency": "EUR",
     "requested_date": "2027-01-15",
     "lines": [
       {"sku": "BOLT-M8", "qty": 200, "unit_price": 0.12}
     ]
   }
   ```

   - `customer_id`: look it up from the sender or the text using the customer list in the master data. If you can't find it with certainty, use `null`.
   - `unit_price`: only if the customer states a price. Otherwise `null`.
   - `requested_date`: ISO date if the customer gives one, otherwise `null`.
   - Anything you can't read with certainty: `null`, never a guess.

2. **Validate** by running:

   ```
   python scripts/validate_order.py order.json --master master_data.json --today YYYY-MM-DD
   ```

   The script prints a JSON result with `status` (`ok` or `needs_review`), the issues found (with rule IDs), and the totals it computed.

3. **Act on the result.**
   - `ok`: present the order and the computed total for confirmation, or create it if your tools and permissions allow.
   - `needs_review`: do not create the order. List each issue in plain words with its rule ID, and say what you need from the customer or a colleague.

4. **Never**
   - change the script's totals or ignore an issue;
   - accept a price that differs from the catalog without a person's approval (rule O5);
   - invent a customer, SKU, quantity or date.

## Rules checked by the script

| ID | Rule |
|---|---|
| O1 | The customer exists in the master data |
| O2 | The order has at least one line |
| O3 | Every SKU exists in the catalog |
| O4 | Every quantity is a whole number greater than 0 |
| O5 | A price stated by the customer equals the catalog price |
| O6 | Stock covers every line (otherwise partial delivery needs approval) |
| O7 | The order currency equals the customer's currency |
| O8 | The requested date is not in the past |

Totals are always computed by the script from catalog prices (rule O9).

## Files

- `scripts/validate_order.py`: the checks and the totals (Python, standard library only).
- `reference/scor-order.md`: where this fits in SCOR and which metrics judge it.
- `examples/master_data.json`: sample customers, catalog and stock. Replace with the company's real data or a tool that reads it.
- `evals/`: test cases and the eval runner.
