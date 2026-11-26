# Specials summary for a demand

The summary turns the ledger into numbers an attorney can put in a demand letter. It is a draft;
the attorney decides what to claim. Rules below come from the AttorneyOS medical-damages view
and its records-audit template (snapshot Nov 2026), plus the reconciliation rules in this repo.

## Lines to report

| Line | Source | Rule |
|---|---|---|
| Past medical specials (billed) | `totals.billed` | Each charge once. Statement totals and summaries are cross-checks, not additions. |
| Paid to date | `totals.paid`, with insurance, patient and other payers | Adjustments are not payments. Unknown payer figures are "unknown" or "not listed", never $0. |
| Adjustments and write-offs | `totals.adjustments`, `totals.write_offs` | Reported separately from payments. |
| Outstanding balances | `totals.balance` | As stated on the bills. If a stated balance does not compute, show both figures and mark **verify**. |
| Liens and reimbursement claims | `liens` | Asserted amount, negotiated amount only if agreed. Never added to specials or balances. |
| Future medical | the records | Only what a provider documented (recommended surgery, injections, therapy). Never estimate. Keep it separate from past specials. |

## Before the demand goes out

List every open item that could change a number:

- possible duplicate charges (`DUPLICATE_CHARGE` amounts);
- charges without a matching record (`CHARGE_WITHOUT_RECORD` amounts);
- stated balances that do not compute (`BALANCE_MATH` differences);
- encounters without a bill (`RECORD_WITHOUT_BILL`): specials may rise once billed;
- providers with no payment data (`PAYMENTS_UNKNOWN`);
- totals that are partial because a figure is unknown (show the known part and who is missing).

Give the adjusted figure if the flagged items come out, next to the as-billed figure, so the
attorney can choose. Do not silently drop flagged charges.

## Billed or paid: verify

Whether a demand may present the amounts billed, the amounts paid, or both depends on the
jurisdiction's collateral-source and paid-versus-incurred rules and on the payer (private
insurance, Medicare, Medicaid, letter of protection). The source app did not encode those rules,
and this skill does not decide them. Report both figures and mark the choice **verify**.

## Lien notes

- An asserted amount is a claim, not a payoff. Report it as asserted until there is a written
  agreement.
- Check the claim against the ledger: dates of service, providers and payments. A claim that
  includes a disputed charge, or exceeds the payments in the ledger, is a `LIEN_CHECK`
  narrative finding.
- Liens are paid from a recovery; they do not increase specials or provider balances.

## Records-audit tracker fields

The AttorneyOS records-audit template tracked these per provider; carry them into the
follow-up table when relevant: records requested / received / complete, bills requested /
received, gross billed, payments by source (health insurance, Medicare or Medicaid, MedPay or
PIP, patient), write-offs and adjustments, outstanding balance, letter of protection on file,
lien holder, negotiated amount, status (paid, pending, in negotiation, disputed).
