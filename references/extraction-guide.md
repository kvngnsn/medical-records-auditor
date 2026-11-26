# Extraction guide: records and bills into rows

How to read a client's medical records and bills into (1) chronology entries and `RECORD`
rows, and (2) bill rows for `scripts/audit_ledger.py`. The rules are ported from the AttorneyOS
medical extractor, its structured-extraction prompt and its cost extractor (snapshot Nov 2026).
Lines marked *(added)* are new for this skill.

## Before reading

- Work locally. Records are protected health information. Do not send them to any third-party
  service (OCR, translation, another model) without the client's authorization.
- PDFs: `pdftotext -layout file.pdf file.txt` keeps pages apart with form feeds, which
  `scripts/scan_records.py` understands. Scanned PDFs need local OCR (for example `tesseract`)
  or a page-by-page visual read. Images: read them visually, one page at a time.
- Keep a coverage record per file: pages read, pages unreadable, duplicate copies. An unreadable
  page is a visible gap in the audit, never silently skipped. *(added, from the AttorneyOS
  pipeline review)*
- If a file cannot be read at all, list it as "needs manual review" in the sources table. Do not
  drop it. (The source extractor fell back to one "needs review" record instead of failing.)

## Step 1: classify each document

Pick one kind per document (ported classification):

| Kind | What it is | What it produces here |
|---|---|---|
| `billing` | Invoice, bill, receipt or statement listing a provider's charges | `BILL`, `PAYMENT`, `STATEMENT_TOTAL` rows |
| `billing_summary` | Consolidated ledger reconciling existing provider accounts. It restates bills; it adds no charges. | `BILL_SUMMARY` rows with `summary_evidence` |
| `clinical` | Visit note, ER chart, discharge summary, imaging report, EMS run sheet, PT note, operative report | chronology entries and `RECORD` rows |
| `lien_notice` | Subrogation letter, health-plan reimbursement claim, hospital lien, Medicare or Medicaid notice | `LIEN` rows (asserted amount) |
| `settlement` | Demand letter, offer, release, counter-offer | nothing in the ledger; amounts are negotiation positions |
| `damages_summary` | Damages roll-up inside a demand, complaint or mediation brief | nothing in the ledger; reference only |
| `court_order`, `correspondence`, `other` | Orders, letters, police reports, photos | nothing in the ledger, unless they mention providers (Step 4) |

## Step 2: clinical encounters

Ported rules:

- A single medical document usually records **one** encounter. Emit more only when the document
  lists distinct visits on distinct dates (a PT summary with six dated sessions is six
  encounters). When in doubt, emit fewer: an attorney can split one entry; nobody can
  un-invent a visit that never happened.
- These are still one encounter, not several:
  - an ER discharge summary that mentions EMS transport (transport is part of the receiving
    facility's record);
  - a note that mentions an earlier visit elsewhere ("seen last week at another clinic");
  - a note that mentions future referrals or scheduled follow-ups;
  - an operative report that includes the pre-op history and physical.
- Referenced past treatment and future recommendations are not encounters. Intake summaries,
  deposition notices and future appointments are not encounters.
- A report date is not a visit date. Use the examination or service date. A report written
  later about an earlier exam records only that exam. (In the example, the MRI was performed
  2026-05-22 and signed 2026-05-23; the encounter date is 2026-05-22.)
- Legitimate repeated visits (a course of therapy) are separate encounters. Keep them all.

Per encounter, capture (ported schema; fields marked *(added)* serve the audit):

```json
{
  "providerName": "facility or practice as it bills",
  "providerSpecialty": "string or null",
  "visitDate": "YYYY-MM-DD or null",
  "visitType": "ER | Follow-up | PT | Imaging | Specialist | Initial Evaluation | Surgery | Other | null",
  "chiefComplaint": "string or null",
  "clinicalFindings": "objective findings, string or null",
  "diagnoses": [{"code": "ICD-10 or null", "description": "plain-English diagnosis"}],
  "procedures": [{"code": "CPT or null", "description": "string"}],
  "medications": [{"name": "string", "dose": "string or null", "frequency": "string or null"}],
  "recommendations": "string or null",
  "referrals": "string or null",
  "historyStatements": ["verbatim prior-injury, prior-treatment or denial statements"],
  "mechanism": "verbatim account of how the injury happened, or null",
  "causationStatements": ["verbatim causation or aggravation opinions"],
  "providersMentioned": ["other providers named: referrals, prior care, follow-up"],
  "workStatus": "restrictions, time off, MMI, impairment rating, or null",
  "source": {"file": "path", "page": "n or n-m"}
}
```

`historyStatements` through `workStatus` are *(added)*. Quote them word for word; they become
narrative findings.

Write one `RECORD` row per encounter: `record_type=RECORD`, `provider`, `date_of_service`,
`icd10`, a short `description`, `source_file`, `source_page`. Use the **same provider name** the
bills use, so the script can pair records with bills.

## Step 3: bills

Ported rules, adapted to one row per printed line:

- One `BILL` row per charged line: date of service, CPT/HCPCS, description, units, unit price
  and charge as printed. *(The source stored one row per account with lines inside it; this
  skill audits line by line.)*
- Statement-level payments, adjustments and write-offs go in `PAYMENT` rows, **once**. Never
  repeat a statement-level payment across line items.
- The statement's own totals block (total charges, total payments, balance due) is one
  `STATEMENT_TOTAL` row. TOTAL, SUBTOTAL, GRAND TOTAL, BALANCE DUE and AMOUNT DUE are never
  `BILL` lines.
- A consolidated ledger that reconciles existing provider accounts gets one `BILL_SUMMARY` row
  per account, with `summary_evidence`: a sentence copied word for word that says the document
  consolidates, reconciles or summarizes provider accounts or underlying bills. A model's label
  alone cannot establish that charges restate other bills; without that quote the row is not
  reconciled.
- `paid` is all payments actually received (patient plus insurance plus other payers), not
  adjustments. Record `patient_paid` and `insurance_paid` separately. Explicit zero is `0`;
  missing is blank. Do not infer "unpaid" from missing payment data.
- `balance` is the stated remaining balance, not the original patient responsibility before
  payments. Keep conflicting figures as printed; the script flags them.
- Amounts are plain numbers: `1250.75`, not `$1,250.75` (the script tolerates both).
- ICD-10 codes look like `S13.4XXA` or `M54.5`. CPT codes are five digits; HCPCS codes are a
  letter and four digits. Leave a code blank when the document does not print one. Do not
  guess.
- Split comma-separated diagnoses into separate codes or entries.
- If a field is not in the document, leave it blank. Never invent a value.

### Service dates on bills

Ported from the source's date check: a bill date counts as a date of service only when the bill
says so. Use it when the text near it says service, DOS, visit, consultation, follow-up,
operative, performed, treated, admitted, discharged, therapy or MRI. Do not use a date labeled
accident, injury date, date of injury, collision date, DOB, birth, statement date, report date
or "balances verified". If no service date is printed for a line, leave it blank; the script
reports `MISSING_DOS`.

### What is not a medical charge

Ported from the cost extractor's reject list. Do not enter these as `BILL` rows:

- settlement offers, demands, counter-demands, release amounts;
- subrogation or health-plan lien notices (enter them as `LIEN` rows);
- damages summaries, running totals, "documented past medical expenses" in a demand;
- references to costs documented elsewhere ("see attached bills");
- invoice roll-ups (TOTAL, SUBTOTAL, BALANCE DUE); use `STATEMENT_TOTAL`;
- tax lines, unless the tax is itself the charged item;
- court awards, judgments, verdicts, policy limits, bank, retainer or trust balances.

Payee test (ported): a healthcare payee (hospital, clinic, physician, lab, imaging, pharmacy,
ambulance, PT, chiropractor, DME supplier, surgical center) is a medical bill. Legal services
(court reporter, expert, mediator, filing fees, investigator) are case costs and stay out of
this audit. **A records-request fee billed to the law office is a case cost, not a medical
bill**, even when a hospital records department sends it. When the payee type is unclear,
treat it as medical and say so in the findings.

Amounts quoted in demand letters or other summaries are reference only. They are excluded from
bill totals and never treated as a second copy of the same loss.

## Step 4: names and providers

- Use one spelling per billing entity everywhere. A hospital facility bill and its physician
  group bill are separate accounts with separate names; keep both. See
  `references/injuries-and-providers.md`.
- List every provider the records mention (referrals, primary-care follow-up, prior
  chiropractor, ambulance) in the chronology notes. Providers with no records or bills become
  `MISSING_PROVIDER` findings.

## Step 5: check the rows before running the script

- Every `BILL` row has a provider, a charge and, when printed, a service date and code.
- Every `RECORD` row has a visit date and a source page.
- No statement total, summary or demand amount was entered as a `BILL` line.
- The same printed statement was not entered twice. If the file contains two copies of one
  statement, enter it once and note the copy in the sources table.
