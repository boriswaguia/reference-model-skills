# Where this skill fits in BIAN

BIAN (Banking Industry Architecture Network) splits banking into about 300 service domains. Each has a control record (the thing it manages), a functional pattern (the kind of work) and service operations (Initiate, Update, Retrieve...).

This skill covers the triage step of **Customer Case Management**, in the Sales and Service area. Its control record is the customer case. Names are summarized from memory; check them against BIAN's current Service Landscape (bian.org) and semantic APIs (github.com/bian-official/public). This repo does not copy BIAN material.

## Mapping to the skill

| BIAN | In this skill |
|---|---|
| Control record: customer case | The case JSON the LLM extracts |
| Service operation: Initiate | Creating the case after triage |
| Functional pattern | Classification (LLM) plus rule-based handling (script) |

## Who does what

| Work | Who |
|---|---|
| Reading the message, choosing the category, summarizing | The LLM |
| Priority, routing, deadline | The script (deterministic) |
| Deciding refunds, reversals, credit questions | A person |

## How to judge it

- **Correctness:** share of cases with the right category and flags; share of escalations missed (the most important number: a missed fraud case costs far more than a false alarm).
- **Speed:** time from message received to case routed.
- **Cost:** cost per case.
- **Ease of use:** share of cases a person didn't have to re-classify.
