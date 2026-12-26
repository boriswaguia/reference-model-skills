# Status

Read this first at the start of every session; update it at the end.

## Where we are (2026-12-26)

- Three skills, all with script evals passing:
  - `scor-order-entry` (SCOR 14.0, O2.2 Receive, Enter, and Validate Order): 11/11 cases.
  - `bian-customer-case` (BIAN 14.0, Customer Case): 8/8 cases.
  - `scor-source-three-way-match` (SCOR 14.0, S2.7 Authorize Supplier Payment, with practice BP.148 3-Way Delivery Verification): 21/21 cases, 34/34 edge checks.
- No agent eval run yet (no agent outputs scored).
- All three skills checked against the official sources on 2026-12-26, then reviewed by an independent agent; sources, and what is machine-tested or only read once, are listed in each skill's `reference/` file. The BIAN skill had named the wrong service domain (Customer Case Management); corrected to Customer Case. The roadmap's "SCOR Source" for the three-way match turned out to be the element S2.7.
- Each skill has an OpenAPI contract in `spec/` for a backend that serves the same rules. Agents reach it as MCP tools (`validate_order`, `find_customers`, `triage_case`, `match_invoice`, `find_suppliers`). No backend exists yet.
- Known gaps (see the BIAN reference file): the legal deadlines are applied to the project's categories, not the exact scope of the articles; the PSD2 refund deadline for unauthorised payments is not computed; `received_date` is not scored by the evals; the backend has no catalog lookup for the agent.
- Known gaps of the three-way match (see its reference file): net amounts only, no tax; no dates, payment terms or bank details; no services without a goods receipt; no credit notes.
- Open: ASCM's reuse terms for SCOR content are contradictory (see `skills/scor-order-entry/reference/scor-order.md`); EUR-Lex re-check of the PSD2 and GDPR quotes; whether PSD2's replacement has been adopted.
- Public repo on GitHub (boriswaguia/reference-model-skills), Apache-2.0.

## Principles

- Skills first, then agents. Skills hold the know-how; agents prove it on real data.
- The LLM reads and writes; code calculates. Every rule has an ID. Every skill has evals.
- Everything is checkable and traceable. Every claim about a reference model or a law names its official source, version and check date. Nothing is written from memory; what could not be verified is marked unverified. Rules the project invents are labelled as its own.
- Public repo: no employer, client or personal data. Fictional sample data only. Don't copy BIAN or ASCM material.

## Next

1. Run each skill in Claude Code on the eval messages, save the outputs, score them with `--outputs`. Publish the numbers.
2. Before starting each roadmap skill, look up its process or service domain in the official source and record it in the skill's `reference/` file.
3. Weekly LinkedIn post on what was built and how it scored.

## Roadmap (one skill a week)

Order: agent scores, then payment order repair, returns. Alternate banking and supply chain. Done: three-way match (2026-12-26).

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
