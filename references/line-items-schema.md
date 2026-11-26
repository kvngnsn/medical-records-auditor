# Line-item schema

Input for `scripts/audit_ledger.py` and the browser demo. One CSV (or JSON) row per printed
line. Several files can be passed at once; they are combined in order. A worked example is in
`examples/case/bills.csv` and `examples/case/encounters.csv`.

## Columns

Every column is optional except `provider` (and `billed` on charge lines). Unknown columns are
ignored. Header names are case-insensitive. Spaces, hyphens and camelCase all work, so
`Date of Service`, `date-of-service` and `dateOfService` all mean `date_of_service`.

| Column | Meaning | Format |
|---|---|---|
| `line_id` | Your reference for the row. Blank: `R001`, `R002`, ... Repeats get `#2`. | text |
| `record_type` | What the row is (table below). Blank means `BILL`. | text |
| `provider` | Facility or practice exactly as it bills. Use the same spelling on bills and encounters. | text |
| `account` | Account or statement number. Optional. | text |
| `date_of_service` | Service date only. Never the accident, statement, report or signature date. | `YYYY-MM-DD` (also `M/D/YYYY`) |
| `cpt` | CPT or HCPCS code, if printed. Do not guess. | `99284`, `J1885` |
| `icd10` | ICD-10 codes, if printed. Several allowed. | `S13.4XXA; M25.512` |
| `description` | Service, visit or row text. | text |
| `units` | Units billed. Blank means 1 for the units x price check. | number |
| `unit_price` | Price per unit, if printed. | money |
| `billed` | Original charge, before payments and adjustments. | money |
| `insurance_paid` | Payments by health insurance, Medicare or Medicaid. | money |
| `patient_paid` | Payments by the patient. | money |
| `other_paid` | Other payers (MedPay, PIP, auto carrier). | money |
| `paid` | Total payments, if the bill states one. | money |
| `adjustments` | Contractual adjustments and other non-payment reductions. Adjustments are not payments. | money |
| `write_offs` | Write-offs the bill lists separately from adjustments. Blank means none listed separately. | money |
| `balance` | Remaining balance as stated. Do not compute it yourself. | money |
| `lien_asserted` | `LIEN` rows: amount claimed. | money |
| `lien_negotiated` | `LIEN` rows: agreed payoff, only if agreed in writing. | money |
| `summary_evidence` | `BILL_SUMMARY` rows: verbatim sentence saying the document consolidates or reconciles existing provider bills. | text |
| `source_file` | File the row came from. | path relative to the records folder |
| `source_page` | Page in that file. | `3` or `1-2` |
| `source_line` | Line number on the printed statement, if you can tell. Lets the script spot a line entered twice. | text |

Money accepts `1250.75`, `$1,250.75`, `-12.50` and `(12.50)`. **A blank amount is unknown, not
zero.** Write `0` or `0.00` only when the bill prints zero.

## Record types

| `record_type` | Use for | Counted in totals? |
|---|---|---|
| `BILL` | One charged line on an itemized bill. | Yes. |
| `PAYMENT` | A posted payment, adjustment or write-off with no charge (EOB line, "insurance payment", "contractual adjustment"). | Yes, as a payment or reduction. |
| `STATEMENT_TOTAL` | The totals block a provider prints on its own statement (total charges, payments, balance due). | Only for figures the line items do not supply. Otherwise a cross-check. |
| `BILL_SUMMARY` | A separate consolidated ledger that restates other bills (a hospital's consolidated statement, a billing company's account summary). Needs `summary_evidence`. | Only when it is the only evidence. Otherwise a cross-check, never an addition. |
| `RECORD` | A clinical encounter from the medical records (visit, ER, imaging, surgery, PT session). Money columns usually blank. | No, unless the provider has no bill at all. |
| `LIEN` | A lien or reimbursement claim (health plan, Medicare, Medicaid, hospital lien, letter of protection payoff demand). | Never. Listed separately. |

Aliases: `BILLS`, `CHARGE`, `MEDICAL_BILL` mean `BILL`; `ADJUSTMENT`, `CREDIT` mean `PAYMENT`;
`TOTAL`, `STATEMENT` mean `STATEMENT_TOTAL`; `RECORDS`, `ENCOUNTER`, `IMAGING`, `OPERATIVE`,
`DISCHARGE`, `AMBULANCE` mean `RECORD`. Anything else is reported as `INVALID_TYPE` and ignored.

## How blank payer columns are read

- On `BILL`, `PAYMENT` and `RECORD` rows a blank payer column means nothing was posted there.
  The row's payments are `paid` if given, otherwise the sum of the payer columns that are filled.
- On `STATEMENT_TOTAL` and `BILL_SUMMARY` rows a missing payer is unknown. Total payments are
  `paid` if given, otherwise insurance + patient (+ other) only when insurance and patient are
  both stated.
- A provider with no payment figure anywhere has payments **unknown**, and the script says so
  (`PAYMENTS_UNKNOWN`).

## JSON form

A list of objects, or `{"line_items": [...]}` (also `lineItems`, `rows`, `records`). Keys
follow the same rules as CSV headers, so the AttorneyOS-style keys `dateOfService`,
`insurancePaidAmount`, `patientPaidAmount`, `paidAmount`, `balanceDue`, `cptCodes`,
`treatment` and `amount` all work. Lists become `"; "`-joined text; nested objects and
booleans are ignored.

```json
{"line_items": [
  {"provider": "Example Imaging", "record_type": "BILL", "date_of_service": "2026-05-22",
   "cpt": "72141", "description": "MRI cervical spine", "billed": 3200},
  {"provider": "Example Imaging", "record_type": "PAYMENT", "insurance_paid": 1150,
   "adjustments": 1450},
  {"provider": "Example Imaging", "record_type": "STATEMENT_TOTAL", "billed": 3200,
   "paid": 1150, "adjustments": 1450, "balance": 600}
]}
```

## Outputs

| File | Contents |
|---|---|
| `reconciliation.csv` | Every input row with `status` (`counted`, `cross-check`, `primary`, `excluded`, `repeated-extraction`, `encounter`, `record-amount`, `lien-not-added`, `ignored`), computed `paid_total` and `balance_computed`, `evidence_check`, and `flags`. |
| `provider_ledger.csv` | One row per provider plus a `TOTAL` row: billed, payer columns, paid, adjustments, write-offs, balance, balance basis (`stated`, `computed`, `unknown`, `mixed`), computed balance, flags. |
| `audit_result.json` | Everything, with money in integer cents (`null` = unknown). |
| `audit_report.md` | Totals, provider ledger, findings, gaps, liens, specials summary. |
