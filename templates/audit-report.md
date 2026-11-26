# Medical Records Audit: [CLIENT NAME]

**CONFIDENTIAL. ATTORNEY WORK PRODUCT. DRAFT FOR ATTORNEY REVIEW.**

> Not legal advice. Every entry is a draft for a licensed attorney to check against the source
> records. Figures come from `scripts/audit_ledger.py`; quotes are verbatim with file and page.
> Items marked **verify** were uncertain in the source. Medical records are protected health
> information: this audit was prepared locally, and no records went to a third-party service
> without authorization.

| Field | Value |
|---|---|
| Client | [CLIENT NAME] |
| Date of birth | [DOB] |
| Date of loss | [YYYY-MM-DD] |
| Matter | [MATTER NAME / FILE NO.] |
| Prepared | [DATE] by [PREPARER] for [ATTORNEY] |
| Records reviewed through | [LATEST RECORD DATE] |
| Gap threshold | [30] days |

## 1. Sources reviewed

One row per file. Note unreadable pages and duplicate copies here; they are coverage gaps.

| # | File | Pages | Kind | Provider | Notes |
|---|---|---|---|---|---|
| 1 | [file] | [1-n] | clinical / billing / billing_summary / lien_notice / other | [provider] | [unreadable pages, duplicate copy of #, report date differs from exam date] |

## 2. Treatment chronology

One row per encounter, oldest first. Use the visit date, never a report, signature or statement
date. Encounters before the date of loss go first under their own heading.

| Date | Provider | Visit | Key findings and diagnoses (ICD-10 where stated) | Source |
|---|---|---|---|---|
| [YYYY-MM-DD] | [provider] | [ER / Initial Evaluation / Follow-up / PT / Imaging / Surgery / Specialist / Other] | [complaint, objective findings, diagnoses, treatment, plan] | [file p. n] |

## 3. Billing ledger by provider

Copy from `provider_ledger.csv` / `audit_report.md`. Do not retype amounts by hand.
`unknown` and `not listed` mean the bills do not state the figure; neither is zero.

| Provider | Dates billed | Billed | Insurance paid | Patient paid | Other paid | Adjustments | Write-offs | Balance | Flags |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| [provider] | [first to last] | [$] | [$] | [$] | [$] | [$] | [$] | [$] | [codes] |
| **Total** | | **[$]** | **[$]** | **[$]** | **[$]** | **[$]** | **[$]** | **[$]** | |

CPT / HCPCS and ICD-10 codes per line are in `reconciliation.csv`.

## 4. Audit findings

Script findings keep their F-numbers; narrative findings get N-numbers. Order by severity.
Severity is a triage label for the reviewing attorney, not a legal conclusion.

| ID | Severity | Check | Provider | Date | Finding | Source |
|---|---|---|---|---|---|---|
| [F01 / N01] | [high / medium / low / info] | [CODE] | [provider] | [date] | [one or two plain sentences; quote verbatim for narrative findings] | [file p. n or line ids] |

## 5. Specials summary (draft for the demand)

- Past medical specials, billed and counted once: [$]
- Paid to date: [$] (insurance [$], patient [$], other [$ or not listed])
- Adjustments and write-offs: [$]
- Outstanding provider balances: [$] [note any stated balance that does not compute]
- Liens and reimbursement claims, asserted (separate, not added): [$] [lienholder, status]
- Resolve before the demand goes out:
  - [possible duplicate charges, charges without records, unbilled encounters, math errors]
- Future medical: [only what a provider documented; otherwise "none documented"]
- Whether the demand presents billed or paid amounts depends on the jurisdiction's
  collateral-source and paid-versus-incurred rules. **Verify** before relying on either figure.

## 6. Follow-up requests

| Provider | Request | Why | Finding |
|---|---|---|---|
| [provider] | [records for dates / itemized bill / payment ledger / prior records] | [reason] | [F/N id] |

Request letters: `templates/request-records-letter.md`, `templates/request-itemized-bill-letter.md`.

## 7. Method and limits

- Line items extracted per `references/extraction-guide.md`; reconciled by
  `scripts/audit_ledger.py [version]` with `--gap-days [n]` and `--date-of-loss [date]`.
- Not checked: coding validity, reasonableness of charges, medical necessity, and anything in
  records that were not produced. An interval in the produced records is not proof that no
  care occurred.
