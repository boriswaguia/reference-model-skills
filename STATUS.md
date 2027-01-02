# Status

Read this first at the start of every session; update it at the end.

## Where we are (2026-12-30)

- Three skills, all with script evals passing:
  - `scor-order-entry` (SCOR 14.0, O2.2 Receive, Enter, and Validate Order): 13/13 cases.
  - `bian-customer-case` (BIAN 14.0, Customer Case): 8/8 cases.
  - `scor-source-three-way-match` (SCOR 14.0, S2.7 Authorize Supplier Payment, with practice BP.148 3-Way Delivery Verification): 33/33 cases, 155/155 edge and exact checks, and 29/29 properties on generated invoices (`evals/properties.md`, proposed by an agent on 2026-12-30, not yet approved by the owner).
- Agent eval runs. First run on 2026-12-27, one per skill. A Claude Code subagent (model Claude Fable 5.2) was given `SKILL.md`, the script and the sample reference data, and the messages without the expected values. Scored with `--outputs`: `scor-order-entry` 11/11, `bian-customer-case` 8/8, `scor-source-three-way-match` 21/21, every field and every outcome correct. The three-way match was run again on 2026-12-30 as rules M13 and M14 and twelve cases were added: 24/24, then 27/28 (one expected value was then changed: "ordered by phone" now counts as a request in the text), then 33/33 on the final case set. These are single runs on small case sets written by the author of the skills; speed and cost were not measured, and the outputs are not kept in the repo.
- What the agents found unclear in the instructions (not fixed yet): `amount_eur` is not defined in the BIAN skill, and a disputed direct debit or double charge can be read as fraud; the order skill does not say when to fill `currency` or whether `qty` may be `null`; no skill says what to do with a message that is not an order, a complaint or an invoice.
- All three skills checked against the official sources on 2026-12-26 (one paragraph of the three-way match reference on 2026-12-27), then reviewed by an independent agent; sources, and what is machine-tested or only read once, are listed in each skill's `reference/` file. The BIAN skill had named the wrong service domain (Customer Case Management); corrected to Customer Case. The roadmap's "SCOR Source" for the three-way match turned out to be the element S2.7.
- Each skill has an OpenAPI contract in `spec/` for a backend that serves the same rules. Agents reach it as MCP tools (`validate_order`, `find_customers`, `triage_case`, `match_invoice`, `find_suppliers`). No backend exists yet.
- Known gaps (see the BIAN reference file): the legal deadlines are applied to the project's categories, not the exact scope of the articles; the PSD2 refund deadline for unauthorised payments is not computed; `received_date` is not scored by the evals; the backend has no catalog lookup for the agent.
- Known gaps of the three-way match (see its reference file): net amounts only, no tax; no dates, payment terms or bank details; no services without a goods receipt; no credit notes.
- Open: ASCM's reuse terms for SCOR content are contradictory (see `skills/scor-order-entry/reference/scor-order.md`); EUR-Lex re-check of the PSD2 and GDPR quotes; whether PSD2's replacement has been adopted.
- Public repo on GitHub (boriswaguia/reference-model-skills), Apache-2.0.

## Principles

- Skills first, then agents. Skills hold the know-how; agents prove it on real data.
- The LLM reads and writes; code calculates. Every rule has an ID. Every skill has evals.
- Everything is checkable and traceable. Every claim about a reference model or a law names its official source, version and check date. Nothing is written from memory; what could not be verified is marked unverified. Rules the project invents are labelled as its own.
- Layered review: the author agent checks its work, the owner reads the change, and a fresh reviewer that did not build it reviews it before merge. Every confirmed finding becomes an eval case or a rule. See `docs/layered-review.md`, which also holds a proposal: properties written as rules before the script. It was tried once, on 2026-12-30 on the three-way match, with the script already written: an agent that could not see the script proposed 28 properties, another wrote the generated tests. Four properties failed at first and were narrowed to what `SKILL.md` documents; no wrong result of the script was found. A review of the whole repository after the merge found two defects in `scor-order-entry` (a stated price that rounds to the catalog price, stock per line), fixed with cases ord-12 and ord-13, and that the properties noticed 35 of 45 deliberate script changes.
- Public repo: no employer, client or personal data. Fictional sample data only. Don't copy BIAN or ASCM material.

## Next

1. Repeat the agent eval with more runs and other models, and measure speed and cost. Fix the unclear instructions the first run showed.
2. Before starting each roadmap skill, look up its process or service domain in the official source and record it in the skill's `reference/` file.
3. Weekly LinkedIn post on what was built and how it scored.

## Roadmap (one skill a week)

Order: payment order repair, then returns. Alternate banking and supply chain. Done: three-way match (2026-12-26), first agent scores (2026-12-27).

The model names in this table and in the "Later" line below are working titles and are **unverified**: only the level-1 SCOR process names (Source, Return, Fulfill) have been checked against SCOR 14.0. The BIAN service domain names have not been checked against BIAN 14.0.

| Skill | Model | What it does |
|---|---|---|
| `bian-payment-order-repair` | BIAN Payment Order | Complete or correct an incomplete payment order (IBAN check in code) |
| `scor-return-triage` | SCOR Return | Classify a customer return; propose refund, replacement or rejection |
| `scor-fulfill-delay` | SCOR Fulfill | Handle a shipping delay: new date, customer message, escalation |
| `scor-supplier-confirmation` | SCOR Source | Compare a supplier's order confirmation with the purchase order |
| `bian-document-classification` | BIAN Document Services | Classify incoming documents and extract key fields |
| `bian-correspondence` | BIAN Correspondence | Draft a customer letter from case facts only |

Later: APQC cross-industry processes (finance close, HR onboarding), and the ERP's own skills (book an invoice, DATEV export).
