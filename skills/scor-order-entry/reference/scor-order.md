# Where this skill fits in SCOR

SCOR is the Supply Chain Operations Reference Digital Standard (SCOR DS), published by ASCM (Association for Supply Chain Management).

This skill covers part of one process element of the **Order** process: **O2.2 Receive, Enter, and Validate Order**, for business customers. It turns a customer's request into a checked order record.

Checked on **2026-12-26** against the SCOR Digital Standard as published on ASCM's site that day. ASCM's introduction document (S3) calls it SCOR Version 14.0. This repo uses SCOR codes, names and short attributed quotes only; it does not copy ASCM material.

## Sources

| ID | Source | Version | URL |
|---|---|---|---|
| S1 | SCOR Digital Standard site, process and metric pages | see S3 | https://scor.ascm.org (page paths below) |
| S2 | The data file the site loads its pages from | not stated in the file | https://scor.ascm.org/api/scor/cache |
| S3 | "Intro and Front Matter - SCOR Digital Standard" (PDF), cover "SCOR Version 14.0", footer "© 2025 ASCM" | 14.0 | https://scor.ascm.org/api/files/27 |

The pages in S1 are drawn by a script in the browser, so the text was read from S2. Page paths are the `url` values S2 gives for each element.

How each row was checked: rows citing S2 are tested by a program against the fetched file. Rows citing S3 were read once and are **not machine-verified**. The version number 14.0 comes from S3 only; S2 carries no version.

## What SCOR says

| Claim | Exact SCOR code and wording | Source |
|---|---|---|
| Name of the model | "Supply Chain Operations Reference Digital Standard (SCOR DS)" | S3 |
| Top of the process hierarchy | OE Orchestrate Supply Chain: "Orchestrate is the only SCOR section that has a Level 0" | S2, `/processes/introduction/proc_intr_intr_to_proc` |
| Level-1 processes | "six major Level-1 processes – Plan, Order, Source, Transform, Fulfill, and Return" | S2, same page |
| The Order process | O Order: "The order process describes the activities associated with the customer purchase of products and services, including attributes such as locations, payment methods, pricing, fulfillment status, and any other order data." | S2, `/processes/order/O` |
| Level 2 under Order | O1 Order B2C; O2 Order B2B; O3 Order Intra-Company | S2 |
| The element this skill covers | O2.2 Receive, Enter, and Validate Order: "The process of entering customer orders in the business's system, identifying on-hand and scheduled inventory, and reserving it for specific orders." | S2, `/processes/order/O2.2` |
| The element after it | O2.3 Confirm Inventory Availability and Delivery Date | S2, `/processes/order/O2.3` |

### What SCOR links to O2.2

SCOR's page for O2.2 lists these linked items (S2, `/processes/order/O2.2`):

| Kind | Code and name |
|---|---|
| Metric | RL.3.1 Delivery Item Accuracy to the Customer |
| Metric | RL.3.2 Delivery Quantity Accuracy to the Customer |
| Metric | RS.3.4 Receive, Configure, Enter, and Validate Order Cycle Time |
| Metric | RS.3.106 Receive, Enter and Validate Order Cycle Time |
| Skill | HS.0092 Pricing Management |
| Skill | HS.0095 Product and Configuration Validation |
| Skill | HS.0098 Product Information Management (Product Data Management (PDM)) |

The page lists further metrics (RL.3.13, RL.3.14, RL.3.16, RS.3.97) and practices that are not used here.

Higher-level metrics in the same chains (S2):

| Code and name | Relation |
|---|---|
| RS.2.1 Order Cycle Time | Its page lists RS.3.4 among its level-3 metrics. It does not list RS.3.106 |
| RS.1.1 Customer Order Fulfillment Cycle Time | Level 1; RS.2.1 sits under it |
| RL.1.1 Perfect Customer Order Fulfillment | Level 1. SCOR links it to the Order process (O) as a whole, not to O2 or O2.2 |

ASCM is not fully consistent in its metric names: the introduction page shortens RL.1.1 to "Perfect Order Fulfillment" and RS.1.1 to "Order Fulfillment Cycle Time". This repo uses the code plus the name on the metric's own page.

Not verified: the inputs and outputs in the O2.2 workflow diagram. It is an image and could not be read as text.

## Mapping to the skill

This mapping is this project's reading of SCOR.

| SCOR (source) | In this skill |
|---|---|
| O2.2 "entering customer orders in the business's system" (S2) | Extraction of the order by the LLM, then the checks in the script. The skill prepares the order; a person or the company's system creates it |
| O2.2 "identifying on-hand and scheduled inventory" (S2) | Rule O6 compares the quantity with on-hand stock only. It does not look at scheduled inventory. O2.3 also covers identifying inventory, so rule O6 touches both elements |
| O2.2 "reserving it for specific orders" (S2) | Not done. The skill reserves nothing |
| O2.3 Confirm Inventory Availability and Delivery Date (S2) | Not done. The skill commits no delivery date; rule O8 only rejects a requested date that is invalid or in the past |
| HS.0092, HS.0095, HS.0098 (S2) | SCOR names pricing, product validation and product information as skills for O2.2. Rules O3 and O5 are this project's way of checking product and price; SCOR states no such rules |
| RL.3.1, RL.3.2 (S2) | Wrong items or quantities entered at this step would lower these accuracy metrics. This link is the project's reasoning |
| RS.3.4, RS.3.106 (S2) | SCOR defines both as "The average time associated with receiving and verifying an order at the customer site." Treating the time from message received to order ready as part of them is the project's reading |

## What is this project's own, not SCOR's

SCOR defines the process element and links metrics and skills to it. It states no checking rules: the definition of O2.2 does not name checks on the customer, the items or the price. These parts are this project's design:

- rules O1 to O9;
- the order JSON shape and the reference data layout;
- the split of work between the LLM, the script and a person;
- the API in `spec/openapi.yaml`.

## Use of SCOR content

ASCM's statements about reuse do not agree with each other. The site and the footer of S3 say "CC BY-NC-ND 4.0"; the cover of S3 says "No portion of this document may be reproduced under any circumstances." ASCM's terms of use page could not be read on 2026-12-26. This file keeps to codes, names and short attributed quotes. Whether that is enough for a public, Apache-2.0 repository is **not verified**; the maintainer decided on 2026-12-26 to keep the quotes.

## Who does what

| Work | Who |
|---|---|
| Reading the email or PDF, finding the customer and lines | The LLM |
| Checking rules, prices, stock, dates | The script (deterministic) |
| Computing line totals and the order total | The script |
| Approving exceptions (price differences, partial delivery) | A person |

## How to judge it

These four measures are this project's own.

- **Correctness:** share of orders extracted with every field right; share of rule violations caught.
- **Speed:** time from email received to order ready.
- **Cost:** cost per order (model calls plus review time).
- **Ease of use:** share of orders that need no human correction.
