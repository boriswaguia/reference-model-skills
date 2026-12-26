# Where this skill fits in SCOR

SCOR (Supply Chain Operations Reference) is the reference model for supply chains, maintained by ASCM. Its Digital Standard has seven top-level processes: Orchestrate, Plan, Order, Source, Transform, Fulfill, Return.

This skill covers one step of **Order**: turning a customer's request into a checked order record. Process names here are summarized from memory; check them against ASCM's current SCOR Digital Standard.

## Who does what

| Work | Who |
|---|---|
| Reading the email or PDF, finding the customer and lines | The LLM |
| Checking rules, prices, stock, dates | The script (deterministic) |
| Computing line totals and the order total | The script |
| Approving exceptions (price differences, partial delivery) | A person |

## How to judge it (metrics)

Judge the skill on the same things operations management always measures:

- **Correctness:** share of orders extracted with every field right; share of rule violations caught.
- **Speed:** time from email received to order ready.
- **Cost:** cost per order (model calls plus review time).
- **Ease of use:** share of orders that need no human correction.

In SCOR terms these feed order fulfillment cycle time and perfect order fulfillment.
