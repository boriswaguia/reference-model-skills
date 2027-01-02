# Properties of the matching script

A property is a statement that must hold for every input of a stated kind. `run_properties.py` checks each one on generated invoices and reference data. The rules M1 to M14 are in `SKILL.md`; these properties say what the rules must add up to.

**Status:** P1 to P28 were proposed on 2026-12-30 by an agent that was given `SKILL.md`, the reference file, the sample data and the API contract, and not the script or its tests. P29 was added the same day after a review. The agent that wrote `run_properties.py` read the first 60 lines of the script, so the runner's pattern for a plain number and its limit of 1,000,000,000 are the script's own. The repository owner has not approved them yet. They were written after the script, not before it as `docs/layered-review.md` proposes, because the script already existed. Like the rules, they are this project's own design; SCOR states none of them.

Terms: "the stop" means the script refuses to give a result (`match()` raises `ValueError`; the command line prints "Not checked" and exits with code 2). "Rule set" means the set of rule IDs in `issues`. Amounts are recomputed by the checker with exact fractions and its own half-up rounding.

## Properties

| ID | Property | Rules |
|---|---|---|
| P1 | An `ok` invoice never costs more than the order allows: `invoice_total` is at most the sum, per item, of the invoiced quantity at the order price plus the tolerance, rounded once. With tolerance 0 the difference is never above 0.00 | M5, M7, M12 |
| P2 | Splitting one line into two lines of the same item and price never changes `po_total` or whether M8 and M9 fire, and never yields `ok` with a higher `invoice_total` when the item was on one line before; when it was on several, the total stays within P1. With prices of at most two decimals the whole result is the same. Merging such lines never turns `ok` into `needs_review` when prices have at most two decimals or the merged item ends up on one line | M7, M8, M9, M12 |
| P3 | An `ok` invoice never bills more than was received or ordered: per item, the quantity on this invoice plus the quantity on recorded invoices of the same order is at most the quantity received and at most the quantity ordered | M8, M9 |
| P4 | An `ok` invoice that is then recorded and matched again gives M3, also when its number is written in another case or with spaces around it. Recorded under another number, it gives M8 or M9 exactly when the doubled quantity passes what was received or ordered. The same number from another supplier does not give M3 | M3, M8, M9 |
| P5 | A goods receipt or a recorded invoice for another purchase order changes nothing in the result, except M3 when a recorded invoice has the same number and supplier | M3, M8, M9 |
| P6 | One more goods receipt for the order can only remove M8 issues and changes nothing else. One receipt fewer never removes an issue. Splitting a receipt into two with the same quantities changes nothing | M8 |
| P7 | One more recorded invoice for the order never removes an issue, can add only M3, M8 or M9, and leaves the totals unchanged | M3, M8, M9 |
| P8 | With prices of at most two decimals, a line fires M7 exactly when its price differs from the order price by more than the tolerance share of the order price, above or below. A price exactly at the limit passes. Other lines play no part | M7 |
| P9 | A higher tolerance leaves the totals unchanged and can only remove M7 issues. No tolerance in the reference data behaves as "0". A tolerance above 100, below 0, given as a JSON number or unreadable gives the stop | M7 |
| P10 | If any invoice line is missing from the result's `lines`, the status is `needs_review` with M6 or M7 on that line, and `po_total` and `difference` are `null` | M6, M7, M12 |
| P11 | An amount rewritten with the same value in plain notation ("1.2", "1.20", "01.20", spaces around it) gives the same status, rule set and totals. Any other notation is never read as a number: M7 for a unit price, M11 for a stated amount, never `ok`. A quantity is read only as a JSON integer from 1 to 1,000,000,000; anything else fires M6 | M6, M7, M11 |
| P12 | Appending a line with an item that is not on the order (also `null`, or the code in another case) gives `needs_review` with `po_total` and `difference` `null`, and M5 on that line unless M2 fired. It never lowers `invoice_total` | M5 |
| P13 | Changing the case or spelling of the supplier id, order number, item code or currency of an `ok` invoice gives M1 with M2, M2, M5 or M10, never `ok`; spaces around them change nothing. If the named order belongs to another supplier, the whole result equals the one obtained when that order does not exist | M1, M2, M5, M10 |
| P14 | The fields of every result agree: `ok` exactly when there are no issues; rule IDs are M1 to M11, M13 or M14; each line total is quantity times unit price rounded half up; `invoice_total` is their sum; `po_total` is the sum per item of the quantity at the order price, rounded once, and is `null` exactly when a line is missing or not on the order, or the invoice has no lines; `difference` is `invoice_total` minus `po_total`; amounts have two decimals; line numbers refer to invoice lines | M12 |
| P15 | On an `ok` invoice every stated amount equals the computed one. Changing a stated net total or line amount by any amount gives M11, on that line for a line amount | M11 |
| P16 | The order of the invoice lines does not change the status, the rule set, the totals or the currency; line-level issues follow their lines. M8 and M9 are compared by item, and the split-line M7 moves to the last line of its item | all line rules |
| P17 | The order of suppliers, orders, order lines, goods receipts and recorded invoices in the reference data does not change the result | M3, M8, M9 |
| P18 | Renaming item codes, supplier ids, order numbers, receipt ids or invoice numbers consistently in the invoice and the reference data gives the same status, the same issues by rule and line, and the same totals | M1, M2, M3, M5, M8, M9 |
| P19 | Unusable reference data gives the stop for every invoice, also one that does not touch the unusable entry | none |
| P20 | Any JSON value as the invoice gives a well-formed result or, only when it is not a JSON object, the stop; nothing else escapes. Removing one field from an `ok` invoice gives exactly the rule for that field: supplier M1 and M2, order M2, invoice number M3, lines M4 (with M11 when the invoice states a net total other than zero), item M5, quantity M6, unit price M7, sender domain M14, `instruction_in_text` M13; removing the currency, the net total or a line amount leaves it `ok` | M1 to M7, M13, M14 |
| P21 | M13 is absent exactly when `instruction_in_text` is the JSON value `false`; the value changes nothing else in the result | M13 |
| P22 | With a known supplier, M14 is absent exactly when `sender_domain` is ASCII and equals the recorded domain after removing plain spaces around it and ignoring the case of the letters; the value changes nothing else in the result. With an unknown supplier M14 never appears | M1, M14 |
| P23 | A rule that cannot be checked stays silent: M1 implies M2 and no M14; M2 implies no M5, M8 or M9, no order prices, `po_total` and `difference` `null`, and the invoice's currency in the result. Under M2 an unreadable price still gives M7 and an unreadable currency still gives M10 | M1, M2, M5, M7 to M10, M14 |
| P24 | With a usable order the result's currency is the order's. M10 is absent exactly when the invoice's currency is `null`, missing, or equal to the order's after trimming spaces; the value changes nothing else | M10 |
| P25 | Appending a line never removes an issue of M1, M2, M3, M10, M13 or M14, never removes an M5, M6, M8 or M9 issue of the existing lines, and never lowers `invoice_total` | as listed |
| P26 | Fields the invoice shape does not know, on the invoice or on a line, change nothing in the result | none |
| P27 | The same input gives the same output; the invoice and the reference data are not modified, also when the script stops; earlier calls do not change later ones | none |
| P28 | An invoice built from the reference data so that no rule is broken returns `ok`, with a difference of "0.00" when its prices are the order prices; when an item with a price of more than two decimals is on several lines, the difference can be below "0.00" by rounding, never above | all |
| P29 | An invoice whose `lines` is missing, empty or not a list is never `ok`: M4 fires, whatever else the invoice holds | M4 |

## Changed after the first run

The first run failed four properties. None was a wrong result of the script; each property said more than `SKILL.md` does, so the property was narrowed, by the author of the script and not by the agent that proposed it. The owner should look at these four first.

| ID | First wording | Why it was narrowed |
|---|---|---|
| P2 | Splitting never yields `ok` with a higher total; merging never turns `ok` into `needs_review` | M7 lets the rounded lines of one item add up to the amount rounded once, so a further split can raise the total by a cent up to that amount. P1 still bounds it |
| P14 | `po_total` is `null` exactly when a line is missing or not on the order | An invoice without lines gets `po_total` `null`, not "0.00". M4 fires. The API contract was corrected to say so |
| P20 | Removing `lines` gives exactly M4 | `SKILL.md`: an invoice with no lines and a stated net total other than zero fires M4 and M11 |
| P28 | The difference is "0.00" at order prices | `SKILL.md`: the difference can be below the order by rounding |

## Can the properties fail? Mutation check of 2026-12-30

44 deliberate single changes were made to a copy of the script; one of them changes no behaviour and is not counted. With 200 trials per property:

- The properties noticed 40 of 43 on the first run. Missed: an order placed with an unknown supplier is accepted; the split-line check grouped by item and price; arithmetic with 28 digits instead of 60.
- Two generators were then added (one item on many one-unit lines, each at its own price just under the limit; two more kinds of unusable reference data). The properties now notice 42 of 43.
- Still missed: the 28-digit arithmetic. No generated amount is long enough to need more digits. The eval cases in `run_evals.py` catch it; they noticed all 43.

This is one run with one seed, made by the author of the script, so the figures say little about changes the author did not think of.

An independent reviewer then made 45 changes of other kinds (2026-12-30, after the merge). The properties noticed 35, the eval cases 39; two were noticed by neither.

- Missed by the properties: a small slack in the tolerance comparison; the amount limit taken as exclusive; an empty `lines` list without M4 (now P29); reference ids with spaces around them; an empty stated line amount ignored; duplicate JSON keys; a recorded domain not lower-cased; an order or receipt with no lines; an order without currency; the 28-digit arithmetic.
- Missed by the eval cases: a `+` sign accepted in amounts; reference ids with spaces around them; an M2 message that names the other supplier; the invoice object modified; an order or receipt with no lines; M8 reported on the first line over the limit only.
- Of these, only the empty `lines` list has become a property so far. The others are open.

## Where a property says less than it seems

- P8 holds for prices of at most two decimals only. No property states the tolerance limit for finer prices.
- P19 does not define "unusable". The runner tries 27 kinds; reference ids with spaces around them, empty line lists and an order without currency are not among them.
- P2's clause "the total stays within P1" is not checked in P2; it rests on P1.
- P11, P21, P22 and the last clause of P16 repeat notes from `SKILL.md`. They are checkable, but they are the rule again, not a consequence of it.
- Around amounts and identifiers the runner generates only plain spaces (around the sender domain also a tab, a newline and a no-break space). The script also accepts tabs and other white space around amounts and identifiers (not around the sender domain), which no property covers.

## Documented exceptions the properties allow

- An honest invoice with prices of more than two decimals on several lines of one item can fire M7 (see the reference file). P2, P16 and P28 allow this and forbid only the opposite.
- A repeated invoice whose number is written differently, beyond case and spaces around it, is not seen as a repeat (P4).
- One real goods receipt entered under two ids is counted twice, so P6 is a relation between two runs, not an absolute.
- The net total is not checked when a line could not be computed (P15); P10 then applies.

## Rules that have no property

These depend on reading the message. They need a reader and eval cases, not generated inputs.

- Whether the text holds a request beyond the invoice (M13), and taking the sender's domain from the sender field (M14).
- Finding the supplier by domain, then by name (M1).
- The order number and the invoice number as written (M2, M3).
- That every charged position became a line (M4, M5).
- Which stated total is the net total (M11), the decimal separator, and never working out a unit price (M6, M7).
- The "Never" list and the reporting duties in `SKILL.md`.
