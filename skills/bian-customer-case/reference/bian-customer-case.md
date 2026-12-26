# Where this skill fits in BIAN

BIAN (Banking Industry Architecture Network) publishes a Service Landscape of service domains, and a semantic API for each. The BIAN terms used below (functional pattern, asset type, control record, behaviour qualifier) are the labels BIAN uses on its portal (S3) and in its API tags (S1).

This skill works before one service domain: **Customer Case**. It reads a customer's message and works out facts, a priority, a routing and a reply deadline. That is part of what a bank needs in order to open a case there.

Everything below was checked against BIAN release **14.0** on **2026-12-26**. This repo uses BIAN names and short quotes only; it does not copy BIAN material.

## Sources

| ID | Source | Release | URL |
|---|---|---|---|
| S1 | BIAN semantic API, `CustomerCase.yaml` | 14.0.0 | https://raw.githubusercontent.com/bian-official/public/main/release14.0.0/semantic-apis/oas3%20/yamls/CustomerCase.yaml |
| S2 | BIAN semantic API, `CustomerCaseManagement.yaml` | 14.0.0 | https://raw.githubusercontent.com/bian-official/public/main/release14.0.0/semantic-apis/oas3%20/yamls/CustomerCaseManagement.yaml |
| S3 | BIAN Service Landscape portal | 14.0 | https://bian.org/servicelandscape-14-0-0/ |
| S4 | BIAN v14.0 Release Notes, v1.0, 20 Feb 2026 | 14.0 | https://bian.org/wp-content/uploads/2026/02/BIAN-v14.0-Release-Notes-v1.0_-Final-Version.pdf |
| S5 | Directive (EU) 2015/2366 (PSD2), Official Journal text, CELEX 32015L2366 | as published | http://publications.europa.eu/resource/cellar/dd85ef2e-a953-11e5-b528-01aa75ed71a1.0006.03/DOC_1 |
| S6 | Regulation (EU) 2016/679 (GDPR), Official Journal text, CELEX 32016R0679 | as published | http://publications.europa.eu/resource/cellar/3e485e15-11bd-11e6-ba9a-01aa75ed71a1.0006.03/DOC_1 |

The folder name in S1 and S2 contains a trailing space (`oas3%20`). The BIAN GitHub repository is under the Apache License 2.0 (https://github.com/bian-official/public/blob/main/LICENSE). No licence statement was found for the portal (S3), so only names are taken from it.

How each row was checked: rows citing S1, S2, S5 or S6 are tested by a program against the fetched source. Rows citing S3 or S4 were read once by a person or agent and are **not machine-verified**.

## What BIAN says

| Claim | Exact BIAN wording | Source |
|---|---|---|
| Service domain | "Customer Case" | S1 (`title`), S3 object 29502 |
| What it does | "This service domain handles the initiation, tracking, resolution and reporting on customer cases (issues that typically require corrective response to some financial transaction)" | S1 (`description`) |
| Business area | "Sales and Service" | S3 object 216807 |
| Business domain | "Servicing" | S3 object 216792 |
| Functional pattern | "Process" | S3 object 29502 |
| Asset type | "Customer Case" | S3 object 40732 |
| Control record | "Customer Case Procedure" | S1 (tag `CR - CustomerCaseProcedure`), S3 |
| Operation that opens a case | `POST /CustomerCase/Initiate`, operationId `Initiate`: "InCR Initiate a customer case procedure" | S1 |
| Other operations on the control record | Update, Control, Exchange, Execute, Request, Retrieve | S1 |
| Behaviour qualifiers | Analysis, Determination, Resolution | S1 (tags `BQ - Analysis`, `BQ - Determination`, `BQ - Resolution`) |
| Size of the landscape | 322 service domains in 38 business domains | S4, p. 6, figure 1 |

### What BIAN defines close to triage

BIAN gives no triage rules, no priority values for a case and no deadline values. It does define the following, which this skill does not use:

| BIAN element | What it is | Source |
|---|---|---|
| `CustomerCaseType` | A field of the Initiate request, with the values Card, Loan, Fraud, Payment, Market, Security, Other | S1 (schema `Casetypevalues`) |
| `CustomerCaseResolutionSchedule` | A field of the Initiate request for a schedule. BIAN gives it no values | S1 |
| Behaviour qualifier Rules | In Customer Case Management, the place for case resolution rules. BIAN gives no rule content | S2 (tag `BQ - Rules`) |

### Not the same as "Customer Case Management"

BIAN has a separate service domain called "Customer Case Management" (S2). BIAN describes it as "Track and assess case load and resolution activity - allocate resources as necessary to optimize case resolution performance" (S2): it oversees case handling as a whole, not an individual case. Its control record is "Customer Case Management Plan" (S2, tag `CR - CustomerCaseManagementPlan`) and its functional pattern is "Manage" (S3). Its API has no Initiate operation. Earlier versions of this repo named that domain by mistake. A third domain, "Case Root Cause Analysis", analyses resolved cases (S3 object 39622).

## Mapping to the skill

This mapping is this project's reading of BIAN. BIAN does not describe a triage step.

| BIAN (source) | In this skill |
|---|---|
| Initiate request, `CustomerCaseProcedure` (S1) | The skill supplies part of it: a category, a reply deadline and a routing. It does not supply the customer, product, transaction or contact-record references that the request also holds (`CustomerReference`, `ProductInstanceReference`, `ProductTransactionReference`, `CustomerContactRecordReference`) |
| `CustomerCaseType` (S1) | Not used. The skill has its own six categories; only "Payment" and "Other" exist in both lists |
| Operation: Initiate (S1) | The step after this skill. The skill does not call it; creating the case is the bank's system and a person's decision |
| Behaviour qualifiers Analysis, Determination, Resolution (S1) | Treated as out of scope: the skill stops before the case is worked on. S1 gives these qualifiers no usable definition, so this placement is the project's judgement |

## What is this project's own, not BIAN's

- the six categories (`payment`, `account`, `credit`, `data_protection`, `service`, `other`);
- rules C1 to C7, the priority levels and the route names;
- which category gets which legal deadline (see below);
- the split of work between the LLM, the script and a person;
- the API in `spec/openapi.yaml` (`POST /cases/triage`). It is not BIAN's semantic API and does not follow its path or naming style.

## Legal deadlines used by the rules

| Rule | Legal text | Source |
|---|---|---|
| C4 | PSD2, Article 101. Paragraph 1 covers complaints "concerning the rights and obligations arising under Titles III and IV of this Directive". Paragraph 2: providers must "make every possible effort to reply", "within an adequate timeframe and at the latest within 15 business days of receipt of the complaint". If that is impossible for reasons beyond the provider's control, "it shall be required to send a holding reply", and "the deadline for receiving the final reply shall not exceed 35 business days". | S5 |
| C4 | PSD2, Article 4(37): "'business day' means a day on which the relevant payment service provider of the payer or the payment service provider of the payee involved in the execution of a payment transaction is open for business as required for the execution of a payment transaction" | S5 |
| C5 | GDPR, Article 12(3): for "a request under Articles 15 to 22", "without undue delay and in any event within one month of receipt of the request. That period may be extended by two further months where necessary" | S6 |
| C1 | PSD2, Article 73(1), on unauthorised payment transactions: the provider refunds "immediately, and in any event no later than by the end of the following business day". The script does **not** compute this deadline | S5 |

Gaps between these texts and what the script does:

- **Scope of C4.** The script applies 15 business days to every case in the project's `payment` category. Article 101 covers complaints about rights and obligations under Titles III and IV of the directive. The two sets are not the same: a complaint in another category (for example about account charges) may fall under Article 101 and still get the internal deadline of rule C6.
- **Scope of C5.** The script applies one month to every case in the project's `data_protection` category. Article 12(3) covers requests under Articles 15 to 22 only, not every data protection complaint.
- **Internal deadline.** C6 (10 business days) is a default chosen by this project, not a legal deadline. If it is configured above 15, a complaint that falls under Article 101 but sits in another category would get a deadline later than the legal limit.
- **Business days.** The script counts Monday to Friday. The directive's definition depends on the days the provider is open for business. Public holidays are not handled.
- **Unauthorised transactions.** For suspected fraud the script returns only the complaint-reply deadline of C4. The refund deadline of Article 73(1) is much shorter and is not computed.
- **Extensions.** The 35-business-day and two-month extensions are not modelled.
- **Directive, not directly applicable law.** Article 101(2) begins "Member States shall require": the binding rule is each Member State's own law, which may also be more favourable to the customer.
- **Receipt date.** Both texts count from receipt. The script counts from `received_date`, which must be the date the bank received the message, supplied by the channel.

Not verified:

- EUR-Lex was unavailable on 2026-12-26, so the texts were read from the EU Publications Office (S5, S6), in the original Official Journal version. Later amendments or corrections to these articles were not checked.
- How a period of "one month" is counted (first day, weekends, holidays) is not sourced. The script adds one calendar month to the receipt date.
- PSD2 is due to be replaced. A Council document of 17 April 2026 (https://data.consilium.europa.eu/doc/document/ST-8220-2026-INIT/en/pdf) describes a proposed directive "repealing Directives 2015/2366/EU and 2009/110/EC". Whether it has been adopted and published was not confirmed.

Check all of this against current national law and the bank's policy before production use.

## Who does what

| Work | Who |
|---|---|
| Reading the message, choosing the category, summarizing | The LLM |
| Priority, routing, deadline | The script (deterministic) |
| Deciding refunds, reversals, credit questions | A person |

## How to judge it

These measures are this project's own, not BIAN's.

- **Correctness:** share of cases with the right category and flags; share of escalations missed (the most important number: a missed fraud case costs far more than a false alarm).
- **Speed:** time from message received to case routed.
- **Cost:** cost per case.
- **Ease of use:** share of cases a person didn't have to re-classify.
