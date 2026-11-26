# Audit checks and severities

Severity is a triage label for the reviewing attorney, not a legal conclusion:

- **high**: changes the numbers or is likely to be raised by the defense; resolve before a demand.
- **medium**: incomplete or inconsistent; follow up.
- **low**: worth a look; usually explained by the records.
- **info**: how the audit handled something (a summary counted once, two related bills).

Script findings keep their F-number from `audit_report.md`. Narrative findings get N-numbers.

## Script checks (deterministic)

| Code | Severity | What it means | Next step |
|---|---|---|---|
| `DUPLICATE_CHARGE` | high | Same provider, date, code, charge and units on two or more lines. | Check the statement and the visit note; some codes are legitimately billed twice a day. |
| `LINE_MATH` | high | Units x unit price does not equal the charge. | Ask for a corrected statement. |
| `PAYMENT_MATH` | high | Total paid does not equal the payer columns. | Look for another payer (MedPay, PIP). |
| `BALANCE_MATH` | high | Stated balance does not equal billed - paid - adjustments - write-offs. | Ask for a corrected statement or payment ledger. |
| `TOTAL_MISMATCH` | high | Statement totals disagree with the line items. | Find the missing or extra lines. |
| `SUMMARY_MISMATCH` | high | A consolidated summary disagrees with its bills. | Reconcile the two documents. The bills are counted. |
| `UNVERIFIED_SUMMARY` | high / medium | A summary has no verified consolidation quote. High: excluded beside other bills. Medium: the only evidence, counted. | Confirm whether it restates bills or is a separate account. |
| `CHARGE_WITHOUT_RECORD` | high | A billed date has no clinical record from that provider. | Request the visit note, or dispute the charge. |
| `INITIAL_TREATMENT_DELAY` | high | First documented care came more than the threshold after the loss. | Look for earlier care; ask the client. |
| `TREATMENT_GAP` | medium / high | No documented care for more than the threshold (high above twice it). | Check for missing records and for an explanation in the next note. |
| `RECORD_WITHOUT_BILL` | medium | An encounter has no bill line. | Request an updated itemized bill; specials may rise. |
| `ENCOUNTER_BEFORE_LOSS` | medium | An encounter is dated before the date of loss. | Possible prior treatment or a date error. |
| `PAYMENTS_UNKNOWN` | medium / low | No payment figure for a provider (low when a balance is stated). | Request the payment ledger or EOBs. |
| `RECORD_AMOUNT_ONLY` | medium | The only billing evidence is an amount in a clinical record. | Request the itemized bill. |
| `SUMMARY_ONLY` | medium | The only billing evidence is a consolidated summary. | Request the itemized bill. |
| `SUMMARY_UNCHECKED` | medium | A summary shares no figure with its bills. | Reconcile by hand. |
| `POSSIBLE_SAME_PROVIDER` | info / medium | Two provider names loosely match. Medium when one is billed only by summary. | Confirm they are separate accounts; never merge on amount. |
| `INVALID_AMOUNT`, `INVALID_DATE`, `INVALID_TYPE`, `MISSING_AMOUNT`, `MISSING_PROVIDER`, `PAYMENT_WITH_CHARGE` | medium | Input problems. | Fix the row and re-run. |
| `PROVIDER_GAP` | low | Long interval between visits to one provider while others saw the patient. | Check the plan's follow-up interval. |
| `MISSING_DOS`, `UNDATED_ENCOUNTER`, `NO_ITEMIZATION`, `LIEN_AMOUNT_MISSING` | low | Missing detail. | Request it if it matters. |
| `SUMMARY_RECONCILED`, `REPEATED_EXTRACTION`, `RECORD_AMOUNT_IGNORED`, `MIXED_ACCOUNTS`, `CREDIT_BALANCE` | info | How the audit counted something. | None. |

## Narrative checks (Claude reads the records)

Quote word for word, cite file and page, and say what the record says, not what it implies.
Use `scripts/scan_records.py` to find candidate passages, then read the whole page around each
hit. A phrase match is not a finding.

| Code | Default severity | Look for | Write |
|---|---|---|---|
| `PRIOR_INJURY` | high | Earlier injury, complaint or treatment to the same body part: "history of", "prior", "previous episode", earlier chiropractic or PT. | The quote, the body part, the date or year, the provider, and whether the record says it resolved. |
| `PRE_EXISTING_CONDITION` | high if the same body part, else medium | Chronic or degenerative findings: degenerative disc disease, spondylosis, arthritis, osteophytes, "chronicity indeterminate". | Quote the imaging or exam language. Do not call a finding acute or old beyond what the record says. |
| `CAUSATION_STATEMENT` | info if supportive; high if contrary, equivocal or framed as aggravation | "caused by", "causally related", "result of", "aggravated", "exacerbated", "reasonable degree of medical probability/certainty", "consistent with". | The quote. Note that "consistent with" is weaker than a causation opinion. Do not judge whether an opinion is legally sufficient. |
| `INCONSISTENT_HISTORY` | high | Providers' histories that disagree: prior injuries denied by one and reported by another; mechanism (rear-end vs side impact); loss of consciousness; onset of symptoms; body parts complained of; seat-belt use. | Each conflicting quote with its cite, side by side. |
| `MISSING_PROVIDER` | medium | A provider named in the records with no records or bills in the file: referrals, primary-care follow-up, ambulance, prior treaters, pharmacies. | Who, why they matter, and the cite. Add a follow-up request. |
| `GAP_EXPLANATION` | info | Missed visits, no-shows, cancellations, a reason for a gap (childcare, work, insurance, travel), or home exercise during a gap. | The quote and which gap it explains. |
| `LIEN_CHECK` | medium | A lien or reimbursement claim whose dates or amounts do not match the ledger, or that includes questioned charges. | The mismatch and the cite. |

Optional narrative items, when the records contain them: work restrictions and time off,
MMI, impairment ratings, recommended future care (only as documented; never estimate).

## Injury list

When the chronology needs an injury list, consolidate repeated descriptions of the same injury
with the rules in `references/injuries-and-providers.md`. Never merge a resolved prior episode
with the current injury, and never merge left and right.
