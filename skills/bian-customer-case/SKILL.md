---
name: bian-customer-case
description: Triage a bank customer complaint or request, following the BIAN Customer Case Management service domain. Use when a customer message (email, letter, chat) must become a classified case with a category, escalation flags and a response deadline. The LLM reads and classifies; a script applies the escalation rules and computes the deadline.
---

# BIAN Customer Case: triage a complaint

You turn a customer message into a case record, then run the triage script. You never decide the deadline or the escalation yourself: the script does, from the facts you extract.

## Steps

1. **Extract** these facts from the message. Use only what the message says; `false` or `null` when it doesn't say.

   ```json
   {
     "received_date": "2027-01-04",
     "category": "payment",
     "summary": "Card payment of 89.90 EUR charged twice on 2 Jan",
     "fraud_suspected": false,
     "vulnerable_customer": false,
     "regulator_or_lawyer_mentioned": false,
     "amount_eur": 89.90
   }
   ```

   `category` is one of:
   - `payment`: payments, transfers, cards, direct debits
   - `account`: account opening, closing, fees, statements
   - `credit`: loans, credit lines, credit decisions
   - `data_protection`: personal data, access requests, consent
   - `service`: staff, waiting times, branch, app or website
   - `other`

   Set `fraud_suspected` if the customer reports a transaction they did not make or authorize. Set `vulnerable_customer` if the message mentions illness, bereavement, financial hardship or similar. Set `regulator_or_lawyer_mentioned` if they mention a regulator, ombudsman, lawyer or court.

2. **Triage** by running:

   ```
   python scripts/triage_case.py case.json
   ```

   The script prints the priority, the escalation route, the rule IDs that fired and the response deadline.

3. **Act on the result.**
   - Route the case as the script says, with its rule IDs.
   - Draft an acknowledgement to the customer that states the deadline. Do not promise an outcome (refund, reversal) unless a person has decided it.

4. **Never**
   - lower a priority or skip an escalation the script set;
   - tell the customer a different deadline than the script computed;
   - give a credit decision or legal opinion.

## Rules applied by the script

| ID | Rule |
|---|---|
| C1 | Suspected fraud: priority urgent, route to fraud team the same day |
| C2 | Regulator, ombudsman or lawyer mentioned: route to complaints management and legal |
| C3 | Vulnerable customer: flag for a trained specialist |
| C4 | Payment complaints: reply within 15 business days (EU PSD2, Article 101) |
| C5 | Data protection requests: reply within one month (GDPR, Article 12(3)) |
| C6 | Other complaints: reply within the bank's internal deadline (10 business days by default, configurable) |
| C7 | Amounts above 1,000 EUR: priority at least high |

Check the legal deadlines against current law and the bank's own policy before production use. The business-day count skips weekends only; add public holidays for the bank's country.

## Files

- `scripts/triage_case.py`: the rules and the deadline (Python, standard library only).
- `reference/bian-customer-case.md`: where this fits in BIAN.
- `evals/`: test cases and the eval runner.
