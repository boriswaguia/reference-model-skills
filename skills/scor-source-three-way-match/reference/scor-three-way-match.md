# Where this skill fits in SCOR

SCOR is the Supply Chain Operations Reference Digital Standard (SCOR DS), published by ASCM. This sentence rests on S3 and is not machine-verified.

This skill covers part of one process element of the **Source** process: **S2.7 Authorize Supplier Payment**, in Direct Procure. It compares a supplier's invoice with the purchase order and the goods receipts and reports the differences. It does not authorize or issue a payment.

Checked on **2026-12-26** (the BP.005 paragraph on 2026-12-27) against the SCOR Digital Standard as published on ASCM's site that day. ASCM's introduction document (S3) calls it SCOR Version 14.0. This repo uses SCOR codes, names and short attributed quotes only; it does not copy ASCM material.

## Sources

| ID | Source | Version | URL |
|---|---|---|---|
| S1 | SCOR Digital Standard site, process, metric, practice and skill pages | see S3 | https://scor.ascm.org (page paths below) |
| S2 | The data file the site loads its pages from | not stated in the file | https://scor.ascm.org/api/scor/cache |
| S3 | "Intro and Front Matter - SCOR Digital Standard" (PDF), cover "SCOR Version 14.0", footer "© 2025 ASCM" | 14.0 | https://scor.ascm.org/api/files/27 |

The pages in S1 are drawn by a script in the browser, so the text was read from S2. Page paths are the `url` values S2 gives for each element.

How each row was checked: rows citing S2 are tested by a program against the fetched file. Rows citing S3 were read once and are **not machine-verified**. The version number 14.0 comes from S3 only; S2 carries no version.

## What SCOR says

| Claim | Exact SCOR code and wording | Source |
|---|---|---|
| The Source process | S Source: "The Source process describes the activities associated with procuring, ordering, scheduling the ordering, delivery, receipt, and transfer of products and/or services." | S2, `/processes/source/S` |
| Level 2 under Source | S1 Strategic Source; S2 Direct Procure; S3 Indirect Procure; S4 Source Return | S2 |
| Direct Procure | S2 Direct Procure: "The process associated with the procurement of products or services that forms the final product, such as raw materials used in the transformation process to make finished products and services sold to consumers." | S2, `/processes/source/S2` |
| The element this skill covers | S2.7 Authorize Supplier Payment: "The process of authorizing payments and paying suppliers for products or services. This process includes invoice collection, invoice matching with receiving, and the issuance of payment." | S2, `/processes/source/S2.7` |
| Its place in Direct Procure | S2 lists seven elements, S2.1 to S2.7. S2.7 is the last; S2.4 Receive Product and S2.5 Inspect and Verify come before it | S2, `/processes/source/S2` |
| The same element in Indirect Procure | S3.7 Authorize Supplier Payment has the same definition, word for word | S2, `/processes/source/S3.7` |

### What SCOR links to S2.7

SCOR's page for S2.7 lists these linked items (S2, `/processes/source/S2.7`):

| Kind | Code and name |
|---|---|
| Metric | RS.3.6 Authorize Supplier Payment Cycle Time |
| Metric | AM.2.3 Days Payable Outstanding |
| Practice | BP.148 3-Way Delivery Verification |
| Practice | BP.305 Digital Invoice and Payments Processing |
| Skill | HS.0001 3-Way Receiving Match |
| Skill | HS.0034 Discrepancy Reporting and Resolution |
| Skill | HS.0087 Payment Processing |
| Skill | HS.0092 Pricing Management |
| Skill | HS.0184 Reconciliation |

The two metrics are the only metrics on the S2.7 page. The page for S3.7 lists RS.3.6 only. The S2.7 page lists ten practices and nineteen skills in all; the ones not named above are not used here.

What SCOR says about the linked items (S2):

| Code and name | Exact wording | Page |
|---|---|---|
| BP.148 3-Way Delivery Verification | "3-Way Delivery Verification is the practice of comparing the information on purchase orders, receipts, and invoices to ensure that the correct items were received and invoiced." | `/practices/best practices by category/BP.148` |
| HS.0001 3-Way Receiving Match | "Knowledge of the process of reconciling invoices with purchase orders and goods received documents to authorize payment of invoices." | `/people/skills/HS.0001` |
| BP.305 Digital Invoice and Payments Processing | Its definition includes "automate two-way and three-way matching" | `/practices/best practices by category/BP.305` |
| RS.3.6 Authorize Supplier Payment Cycle Time | "The average time associated with authorizing payment to suppliers." | `/performance/responsiveness/RS.3.6` |

Higher-level metrics in the same chains (S2):

| Code and name | Relation |
|---|---|
| RS.2.2 Source Cycle Time | Its page lists RS.3.6 among its level-3 metrics |
| RS.1.1 Customer Order Fulfillment Cycle Time | Level 1; RS.2.2 sits under it |
| AM.1.1 Cash-to-Cash Cycle Time | Level 1; AM.2.3 sits under it |

One metric that fits the subject is not linked to this element: RL.3.30 Percentage of Faultless Invoices. Its definition gives as examples of invoice defects "wrong customer information, wrong product information, wrong price, wrong quantity, wrong terms, or wrong date"; wrong product, price and quantity are what rules M5 and M7 to M9 look for. But SCOR links it to S2.4, S2.5, S3.4, S3.5, F2.9 and F3.12, not to S2.7 or S3.7. This file therefore does not list it as a metric of the element; that a failed match points to a faulty invoice in the sense of RL.3.30 is the project's reading.

SCOR has one practice with "Match" in its name: BP.188 Supply Chain Management Object Synchronization (3- or 4-Way Match). SCOR does not link it to S2.7 and it is not used here.

One more practice that SCOR links to S2.7 mentions the subject: BP.005 Self-Invoicing. Its definition says that for a company that self-invoices, "reconciliation processes, such as three-way verification prior to payment of invoices, are no longer required". Self-invoicing is not handled by this skill.

Not verified: the inputs and outputs in the S2.7 workflow diagram. It is an image and could not be read as text.

## Mapping to the skill

This mapping is this project's reading of SCOR.

| SCOR (source) | In this skill |
|---|---|
| S2.7 "invoice collection" (S2) | Reading one invoice that has already arrived: the LLM extracts it. The skill does not fetch invoices from a mailbox or portal |
| S2.7 "invoice matching with receiving" (S2) | Rule M8 compares the quantity invoiced with the quantity received. The definition of S2.7 names receiving only; it does not mention the purchase order |
| BP.148 "comparing the information on purchase orders, receipts, and invoices" (S2) | The three-way comparison as a whole. The purchase order side (rules M2, M5, M7, M9, M10) rests on BP.148 and HS.0001, not on the definition of S2.7 |
| BP.148 "to ensure that the correct items were received and invoiced" (S2) | Rule M5 (the item is on the order) and rule M8 (it was received). Whether the goods are of the right quality is S2.5 Inspect and Verify and is not checked |
| S2.7 "authorizing payments" and "the issuance of payment" (S2) | Not done. A result of `ok` means the three documents agree; a person or the company's system authorizes and pays |
| BP.305 "automate two-way and three-way matching" (S2) | The script automates the comparison. The rest of BP.305 (invoice formats and channels, exception routing, financing) is not done |
| HS.0184 Reconciliation (S2) | SCOR defines it as "analyzing two or more sets of records to ensure their figures are accurate and in agreement". Comparing the three documents and reporting each difference with a rule ID is this project's way of doing that; SCOR states no such rules |
| HS.0034 Discrepancy Reporting and Resolution (S2) | Linked to S2.7 by SCOR, but its definition is about "defective and missing products", not invoice differences. The link to this skill is by name only |
| HS.0092 Pricing Management (S2) | Linked to S2.7 by SCOR, but its definition is about the ability to "analyze and set prices". Rule M7 only compares the invoiced price with the order price; the link is by name only |
| RS.3.6 (S2) | Treating the time from invoice received to match result as part of this cycle time is the project's reading |
| AM.2.3 (S2) | An invoice held back by a failed match is paid later, which affects this metric. This link is the project's reasoning |
| S3.7 (S2) | The same rules would apply. The sample data and the evals cover purchased goods with a goods receipt only; invoices for services, rent or utilities have no goods receipt and are not handled |

## What is this project's own, not SCOR's

SCOR defines the process element and links metrics, practices and skills to it. It states no matching rules: neither the definition of S2.7 nor the definition of BP.148 names a tolerance, a duplicate check or a rule for totals. These parts are this project's design:

- rules M1 to M14, including the duplicate check (M3), the optional price tolerance (M7), the check on an item split over several lines (M7), the flag for a request in the invoice text (M13), the comparison of the sender's email domain with the supplier's (M14) and the upper limits on quantities and amounts (1,000,000,000, and 10 digits before and after the decimal point);
- counting quantities over all earlier invoices and all goods receipts of the same purchase order (M8, M9);
- rounding each line total to two decimals, half up;
- the invoice JSON shape and the reference data layout, and stopping without a result when the reference data is unusable;
- the split of work between the LLM, the script and a person;
- the API in `spec/openapi.yaml`.

## What the script does not check

These gaps are known and deliberate.

- Tax (VAT). Only net amounts are compared. No tax rate or tax rule is checked, and no legal invoice requirement is checked.
- Invoice date, due date, payment terms and discounts.
- Bank details. A change of bank account in an invoice is never acted on.
- Freight, packaging and other charges that are not a line of the purchase order: such a line is reported under M5.
- Units of measure. The quantity on the invoice, the order and the receipt are assumed to be in the same unit.
- Quality. A received quantity counts in full even if inspection later rejects part of it.
- Credit notes and returns to the supplier.
- A purchase order that lists the same item on more than one line: the script stops without a result.
- A repeated invoice whose number is written differently. Invoice numbers are compared after trimming and upper-casing only, so "R-2026/118" is not seen as a repeat of "R-2026-118".
- An invoice that rounds only its grand total. The script rounds each line, so such an invoice can fire M11 by a cent.
- Item codes, order numbers, supplier IDs and currency codes written in another case or spelling. Spaces before and after are ignored; otherwise they must match exactly, and a mismatch is reported, never accepted.
- Goods receipts and recorded invoices that do not fit a purchase order: one without an order number, with an item that is not on its order, or (for a recorded invoice) filed under another supplier makes the whole reference data unusable, and the script stops. Recorded invoices for services without an order therefore have to be left out of the reference data.
- Amounts in other notations (thousands separators, exponents), amounts given as JSON numbers instead of strings, and amounts with more than 10 digits before or after the decimal point. They count as unreadable and are reported.
- A goods receipt that was entered twice under two different ids. The script stops only when the same receipt id is listed twice; two ids are counted as two receipts, which can hide a difference under M8.
- Fields the invoice JSON shape does not know. The script ignores them.
- An item billed in small quantities over many invoices. Within one invoice, rule M7 catches lines that are rounded up one by one. Across invoices the script cannot: recorded invoices carry quantities only, no amounts. With a unit price of 0.125, 301 invoices of one piece each cost 39.13 instead of 37.63.
- An honest invoice with a unit price of more than two decimals on several lines of one item fires M7 when the lines, each rounded, add up to a cent or more above the same lines rounded once. The script cannot tell such an invoice from a padded one.
- Requests in the invoice text, such as a new bank account. The script cannot read the text. Rule M13 rests on the LLM setting `instruction_in_text`; if the LLM misses a request, the script does not see it.
- Whether the sender is genuine. Rule M14 compares `sender_domain` with the domain recorded for the supplier, but the LLM reads that domain from the message, and an email sender can be forged. The script does not check how the message was delivered.
- The amount the invoice asks for, unless it is given as the net total or as a line amount. M11 has otherwise nothing to compare, and the computed total is all there is. A total that includes tax, and the tax itself, are never compared: an invoice with correct net amounts and an inflated amount payable comes back `ok`. `SKILL.md` has the LLM quote such a total as not checked.
- Suppliers that invoice from more than one email domain, through an invoicing service, from a subdomain, or on paper. One domain is recorded per supplier, so each of these fires M14 and goes to a person. So does a supplier with an internationalised domain unless it is recorded, and read by the LLM, in its ASCII (punycode) form. Two suppliers that share a domain, or a supplier without one, make the reference data unusable and the script stops.
- The currency, when the LLM extracted none. M10 is then not checked and the result reports the purchase order's currency.
- A repeated invoice whose number was extracted with extra words, such as "R-2026-118 (second copy)". It is not seen as a repeat unless M8 or M9 catch the quantity.

## Use of SCOR content

ASCM's statements about reuse do not agree with each other; see `skills/scor-order-entry/reference/scor-order.md`. This file keeps to codes, names and short attributed quotes. Whether that is enough for a public, Apache-2.0 repository is **not verified**; the maintainer decided on 2026-12-26 to keep the quotes.

## Who does what

| Work | Who |
|---|---|
| Reading the invoice, finding the supplier, the order number and the lines | The LLM |
| Comparing with the purchase order and the goods receipts | The script (deterministic) |
| Computing line totals, the invoice total and the difference | The script |
| Approving a difference, authorizing and issuing the payment | A person |

## How to judge it

These four measures are this project's own.

- **Correctness:** share of invoices extracted with every field right; share of differences caught.
- **Speed:** time from invoice received to match result.
- **Cost:** cost per invoice (model calls plus review time).
- **Ease of use:** share of invoices that need no human correction.
