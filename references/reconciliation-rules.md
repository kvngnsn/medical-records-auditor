# Reconciliation rules

What `scripts/audit_ledger.py` (and `docs/ledger.js`) does, in order. The money rules are
ported from the AttorneyOS medical-billing module and the lessons of a September 2026 repair of
its medical-records view. Snapshot Nov 2026.

## Lessons carried over

These came from real failures in the source app:

1. **Missing money is unknown, never zero.** A blank payment is not a $0 payment, and a blank
   balance does not mean the whole bill is outstanding. Totals that include an unknown are
   reported as unknown, with the known part shown separately.
2. **Count each charge once.** A consolidated summary, a statement's totals block and the line
   items all describe the same charges. Only verified bill-summary records are reconciled
   against bills; a summary is never added on top of the bills it restates.
3. **A visit and its bill are not two charges.** Amounts printed in clinical records count only
   when the provider has no bill at all.
4. **Adjustments are not payments.** Payments and adjustments reduce the balance; they never
   reduce the original charges.
5. **Never merge on amount alone.** Two invoices for the same price are not duplicates.
   Repeated extraction of the same printed line collapses; similar charges from different
   sources are flagged for review, not merged.
6. **Keep facility and physician bills apart.** "Emergency Hospital" and "Emergency
   Physicians" bills are different accounts even for the same visit.
7. **Report dates are not visit dates,** and summary references are not extra visits.
   Legitimate repeated therapy visits are kept.
8. **Gaps are per provider and overall,** computed from clinical encounters (not bills) before
   any filtering. An interval in the produced records is not proof that no care occurred.
9. **An asserted reimbursement claim is not an agreed payoff,** a new charge or an addition to
   provider balances.
10. **Keep credits.** A negative balance stays negative; it is not clamped to zero.
11. **Flag conflicts, do not overwrite them.** A stated balance that does not compute is kept as
    stated and flagged with the computed figure.

## Steps

1. **Parse.** Headers normalized; money to integer cents (half a cent rounds up); dates to ISO.
   Unparseable values become unknown and raise `INVALID_AMOUNT` / `INVALID_DATE`.
2. **Row payments.** `paid` if stated; otherwise the filled payer columns (charge, payment and
   record rows) or insurance + patient when both are stated (statement and summary rows).
3. **Summary evidence.** A `BILL_SUMMARY` row is verified only if its `summary_evidence` contains
   *consolidated / reconciles / summarizes* and *provider account(s) / underlying bill(s) /
   existing bills or charges / bills*, and, when `--records-dir` holds the source text, the
   quote appears in it (`evidence_check`: `source-text`, `keywords-only` or `failed`).
4. **Repeated extraction.** Two rows identical in every field, including the same source file,
   page and printed line, are one row (`REPEATED_EXTRACTION`).
5. **Line checks.** Missing charge, missing service date, units x unit price, total paid against
   the payer columns, and line balance against billed - paid - adjustments - write-offs.
6. **Record amounts.** A `RECORD` row's amounts count only when its provider has no billing rows
   (`RECORD_AMOUNT_ONLY`); otherwise they are ignored (`RECORD_AMOUNT_IGNORED`).
7. **Group.** By provider (exact name, letters and digits only), then by account when every row
   for that provider has one. If some rows lack an account, the provider is reconciled as one
   account so a statement can never be counted beside its own lines (`MIXED_ACCOUNTS`).
8. **Reconcile each account** from up to three views, in priority order:
   1. itemized: `BILL` lines plus `PAYMENT` rows;
   2. statement: `STATEMENT_TOTAL` rows;
   3. summary: verified `BILL_SUMMARY` rows (or an unverified one if it is the only evidence).

   Each figure (billed, each payer, paid, adjustments, write-offs, balance) comes from the first
   view that states it. Every other view that states the same figure is compared:
   `TOTAL_MISMATCH` (statement vs lines), `SUMMARY_MISMATCH`, or `SUMMARY_RECONCILED`.
   An unverified summary beside other evidence is excluded (`UNVERIFIED_SUMMARY`, high).
9. **Balance.** Stated balance if any; otherwise billed - paid - adjustments - write-offs when
   all are known. A stated balance that does not compute is `BALANCE_MATH`.
10. **Duplicates.** Counted `BILL` lines with the same provider, service date, code (or
    description), charge and units are `DUPLICATE_CHARGE`. All are still counted, because the
    provider billed them; the finding carries the possible overcharge.
11. **Encounters and gaps.** Encounter dates come from `RECORD` rows; with none, from billed
    service dates. With `--date-of-loss`, earlier encounters are `ENCOUNTER_BEFORE_LOSS` and
    are left out of gap math, and a first visit more than the threshold after the loss is
    `INITIAL_TREATMENT_DELAY`. Intervals over the threshold are `TREATMENT_GAP` (medium; high
    over twice the threshold) and, per provider, `PROVIDER_GAP` (low). A provider gap with the
    same start and end as an overall gap is reported once.
12. **Records against bills** (only when `RECORD` rows exist). Provider names are paired with the
    loose matcher in `references/injuries-and-providers.md`, dates must match exactly.
    `CHARGE_WITHOUT_RECORD`: a billed date with no encounter. `RECORD_WITHOUT_BILL`: an
    encounter with no bill line (skipped for providers billed only by statement or summary).
13. **Name check.** Providers whose names loosely match are `POSSIBLE_SAME_PROVIDER` (medium if
    one is billed only through a summary, because it may restate the other).
14. **Liens** are listed with asserted and negotiated amounts and never added.
15. **Totals and specials.** Provider totals sum the accounts; grand totals sum the providers.
    Any unknown makes the total unknown, and the known part and the missing providers are
    reported.

## Limits

- Exact dates only: a facility bill dated at admission will not pair with a record dated at
  discharge. Check `CHARGE_WITHOUT_RECORD` findings for admissions.
- Name matching is loose (`Dr. Kim` = `Dr. Lee Kim`) and can pair two different "Dr. Smith"s.
  Use the billing entity's name on every row.
- The script does not judge coding, medical necessity or whether a charge is reasonable.
