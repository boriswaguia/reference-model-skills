# Status

Read this first at the start of every session; update it at the end.

## Where we are (2026-12-26)

- Two skills, both with script evals passing:
  - `scor-order-entry` (SCOR Order): 10/10 cases.
  - `bian-customer-case` (BIAN Customer Case Management): 8/8 cases.
- No agent eval run yet (no agent outputs scored).
- Public repo on GitHub (boriswaguia/reference-model-skills), Apache-2.0.

## Principles

- Skills first, then agents. Skills hold the know-how; agents prove it on real data.
- The LLM reads and writes; code calculates. Every rule has an ID. Every skill has evals.
- Public repo: no employer, client or personal data. Fictional sample data only. Don't copy BIAN or ASCM material.

## Next

1. Run each skill in Claude Code on the eval messages, save the outputs, score them with `--outputs`. Publish the numbers.
2. Verify BIAN service domain and SCOR process names against official sources.
3. Weekly LinkedIn post on what was built and how it scored.

## Roadmap (one skill a week)

Order: agent scores, then three-way match, payment order repair, returns. Alternate banking and supply chain.

| Skill | Model | What it does |
|---|---|---|
| `scor-source-three-way-match` | SCOR Source | Match purchase order, goods receipt and supplier invoice; flag differences |
| `bian-payment-order-repair` | BIAN Payment Order | Complete or correct an incomplete payment order (IBAN check in code) |
| `scor-return-triage` | SCOR Return | Classify a customer return; propose refund, replacement or rejection |
| `scor-fulfill-delay` | SCOR Fulfill | Handle a shipping delay: new date, customer message, escalation |
| `scor-supplier-confirmation` | SCOR Source | Compare a supplier's order confirmation with the purchase order |
| `bian-document-classification` | BIAN Document Services | Classify incoming documents and extract key fields |
| `bian-correspondence` | BIAN Correspondence | Draft a customer letter from case facts only |

Later: APQC cross-industry processes (finance close, HR onboarding), and the ERP's own skills (book an invoice, DATEV export).
