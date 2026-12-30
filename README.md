# Reference model skills

Skills that teach AI agents the core processes of a business, built on industry reference models: **BIAN** for banking, **SCOR** for supply chain, and more to come.

## Why

Most open-source AI agents cover code, marketing and customer support. The core of the value chain (orders, procurement, stock, shipping, banking operations) is mostly empty. Those processes have strict rules, and a mistake costs real money.

Industry reference models already map that work: its processes, service domains and metrics. These skills build on that map and add the checks an AI agent needs to do the work.

## Skills first, then agents

- **A skill** packages the know-how: the procedure, the rules, scripts for anything that must be exact, and test cases. Skills follow the open [Agent Skills](https://agentskills.io) format, so any agent that supports that format can load them.
- **An agent** puts skills to work on real data, adding tools (databases, email, APIs), permissions, an audit trail and a named owner.

This repo holds the skills. Agents that use them come later, demonstrated on real data.

## Three rules every skill follows

1. **The LLM reads and writes; code calculates.** The LLM extracts facts from unstructured text. A script checks every rule and computes every amount, date and deadline. Same input, same output.
2. **Every rule has an ID.** Rules are listed in `SKILL.md` with IDs (O1, C4...). The script reports which rules fired, and the evals check them.
3. **Every skill has evals.** Two levels: the script is tested on known facts (no AI needed), and the agent is tested on real-looking messages, field by field. A skill is judged on correctness, speed, cost and ease of use.

## Skills

| Skill | Reference model | What it does | Rules |
|---|---|---|---|
| [scor-order-entry](skills/scor-order-entry) | SCOR 14.0: O2.2 Receive, Enter, and Validate Order | Turns a customer order email into a checked sales order | O1–O9 |
| [bian-customer-case](skills/bian-customer-case) | BIAN 14.0: Customer Case | Triages a bank customer complaint: category, escalation, legal deadline | C1–C7 |
| [scor-source-three-way-match](skills/scor-source-three-way-match) | SCOR 14.0: S2.7 Authorize Supplier Payment, with practice BP.148 3-Way Delivery Verification | Matches a supplier invoice against the purchase order and the goods receipts | M1–M14 |

Coming next, one a week: payment order repair (BIAN), returns triage (SCOR Return), shipping delays (SCOR Fulfill), and more. See [STATUS.md](STATUS.md).

## Try it

Copy a skill folder into your agent's skills folder (for Claude Code: `.claude/skills/`), then give the agent a message from `evals/cases.jsonl`.

Run the script checks (Python 3.10+, standard library only):

```
python skills/scor-order-entry/evals/run_evals.py --check-validator
python skills/bian-customer-case/evals/run_evals.py --check-script
python skills/scor-source-three-way-match/evals/run_evals.py --check-script
python skills/scor-source-three-way-match/evals/run_properties.py
```

To score an agent, save its extractions as JSONL (`{"id": ..., "order": {...}}`, `{"id": ..., "case": {...}}` or `{"id": ..., "invoice": {...}}`) and run the same script with `--outputs your_file.jsonl`.

## Status and caveats

- Early work, built in public: one skill at a time.
- Claims about a reference model are meant to be traceable: each skill's `reference/` file lists the official source, the version (BIAN 14.0, SCOR 14.0) and the date it was checked, says which claims were tested by a program against the source and which were only read once, and marks what could not be verified. This repo uses names, codes and short quotes; it does not copy BIAN or ASCM material.
- The reference models define processes, service domains and metrics. The rules in each skill (O1–O9, C1–C7, M1–M14) and the APIs in `spec/` are this project's own design.
- The three-way match compares net amounts only. It checks no tax, no payment terms and no bank details, and it never approves a payment; the full list is in that skill's `reference/` file.
- Legal deadlines (PSD2, GDPR) are quoted with their sources in the BIAN skill's `reference/` file, together with the known gaps between the legal texts and what the script computes. Check them against current law and your own policy before any production use.
- Sample data is fictional.

## License

Apache-2.0. See [LICENSE](LICENSE).
