# Layered review and property-first rules

Written 2026-12-30. How work in this repository is checked, and a way of working to try next. The first part describes what already happened here; the second part is a proposal, tried once so far (see the end of that part).

## Layered review

Each layer is trusted to do its job and is still checked by someone who did not do it.

| Layer | Who | What it catches |
|---|---|---|
| 1 | The author agent, with its own evals | What the author thought of |
| 2 | The repository owner, reading the change | Whether it is what was planned |
| 3 | A fresh reviewer that did not build it and is not given the author's conclusions | What the author and the author's tests both assumed |

Other names for the same idea: four-eyes principle, separation of duties, independent verification.

### Why layer 3 exists: the case from pull request 2

The skill `scor-source-three-way-match` passed all its evals and the author agent reported it clean. A fresh reviewer then found, among other things:

- **Rounding.** An item priced at 0.125 and invoiced as 301 one-unit lines totals 39.13 against an order value of 37.63. The script reported a difference of 0.00, because it rounded the order side line by line as well. The author's code and the author's tests shared one assumption, so they confirmed each other.
- **Silence.** The skill ignored a request such as "pay to our new bank account" but did not report it to a person. This became rule M13.
- **Test quality.** Of 40 deliberate changes to the script, the evals noticed 28.

This is not specific to AI. A person reviewing their own code can miss the same things for the same reason.

### One finding, one check

A review only reduces errors over time if every confirmed finding becomes a permanent eval case or rule. An agent does not remember the last review.

## Three testing terms

| Term | What it is | Where it showed up here |
|---|---|---|
| Property testing | State a rule that must hold for every input; a tool generates many inputs to try to break it | Would have found the rounding gap: "splitting one line into several must never change the total" |
| Fuzz testing | Send random or malformed input to find crashes | The reviewer tried malformed input and got no crash |
| Mutation testing | Change the code on purpose and count how many changes the tests notice | 28 of 40 |

Review and generated tests complement each other. A reader found the missing bank-account rule; no generated input could have. A generator would have found the rounding gap without anyone thinking of it.

## Proposal: properties written as rules first (tried once)

Before the script for a new skill is written:

1. An agent proposes the properties the script must satisfy, in plain sentences with IDs, next to the rules. Examples for a matching skill: the result does not depend on the order of the lines; splitting a line never changes a total; adding an unknown item never turns `needs_review` into `ok`.
2. The repository owner approves the properties. They are part of the specification, so they are a person's decision.
3. A different session writes the script. It does not edit the properties.
4. The properties run as generated tests. A mutation check shows whether they can fail.

Points to watch:

- A property that restates the implementation proves nothing. Each one should be checkable without looking at the code.
- Not every rule has a property. "Report a bank-account change" is a rule about reading, and it still needs a reader and an eval case.
- That agents write better properties than people is an assumption to test, not a known fact. One way: let an agent and a person each write properties for the same skill, then compare how many seeded bugs each set catches.

### First try: three-way match, 2026-12-30

Not as proposed: the script already existed, and the owner had not approved the properties when they were run.

- An agent that could not open the script or its tests proposed 28 properties. A second agent wrote the generated tests; it read the first 60 lines of the script, more than it was allowed.
- First run: 24 of 28 passed. The four failures were properties that said more than `SKILL.md` does. The author of the script narrowed them; a later independent review found the narrowing justified. No wrong result of the script was found.
- The same review found that the properties noticed 35 of 45 deliberate changes to the script and the eval cases 39. One miss mattered: no property said that an invoice without lines is never `ok`; the eval cases did. It became property P29.
- The review that covered the whole repository also found two defects in the oldest skill, `scor-order-entry`, which had no generated tests: a stated price that rounds to the catalog price passed (0.115 against 0.12), and stock was checked per line instead of per item.

Details of the property work are in `skills/scor-source-three-way-match/evals/properties.md`.

## Checking that this works

Keep a short ledger per pull request: findings per layer, how many were real, how many were found after merge, and which check each one became. After ten to twenty pull requests the pattern shows whether findings after merge fall and whether the same kind of finding stops recurring.
