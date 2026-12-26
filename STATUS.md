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
3. Next skill candidates: SCOR Source (three-way match), SCOR Return (returns triage), BIAN Payment Order (repair incomplete orders).
4. Weekly LinkedIn post on what was built and how it scored.
