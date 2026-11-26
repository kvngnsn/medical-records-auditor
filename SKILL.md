---
name: medical-records-auditor
description: Audits a personal-injury client's medical records and medical bills. Builds a cited treatment chronology, a per-provider billing ledger (billed, paid, adjustments, write-offs, balance), severity-ranked findings (duplicate charges, math errors, charges without records, visits without bills, treatment gaps, prior injuries, causation statements, inconsistent histories, missing providers) and a specials summary for a demand letter. Use when asked to review, audit, summarize or reconcile medical records or bills, build a medical chronology, find treatment gaps, or total medical specials.
---

# Medical records auditor

Turn a folder of medical records and bills (PDF, text or images) into four deliverables:

1. a treatment chronology with file and page cites;
2. a per-provider billing ledger with CPT / ICD-10 codes where printed;
3. audit findings with severity;
4. a specials summary ready for a demand letter.

Arithmetic comes from `scripts/audit_ledger.py`, never from mental math. Judgment findings come
from reading the records, with verbatim quotes.

## Ground rules

- **Not legal advice.** Every output is a draft for attorney review. Say so at the top of the
  report. Mark anything uncertain **verify**.
- **Protected health information.** Work on the user's machine. Do not upload records, or text
  from them, to any third-party service (web OCR, translation, other AI tools) unless the user
  confirms the client authorized it. Do not paste record text into web searches.
- **Cite everything.** Each chronology row and narrative finding names a file and page. Quotes
  are word for word. If you cannot find a cite, leave the item out or mark it **verify**.
- **Unknown is not zero.** A blank payment or balance stays unknown. Never fill gaps with
  estimates.
- **Count each charge once.** Statement totals and consolidated summaries are cross-checks, not
  additions. Liens are claims, not charges.
- Do not decide legal questions (which damages are recoverable, billed vs paid, whether an
  opinion is admissible). Flag them for the attorney.

## Inputs to confirm

Ask only for what is missing:

- the records folder;
- the date of loss (enables the delay and pre-loss checks);
- the gap threshold (default 30 days; the user may ask for another);
- the client name and matter name for the report header (optional).

## Workflow

### 1. Inventory the files

List every file with page count and kind (`clinical`, `billing`, `billing_summary`,
`lien_notice`, `settlement`, `damages_summary`, `other`). Convert PDFs to text locally:

```bash
pdftotext -layout "records/Some File.pdf" "work/text/Some File.txt"
```

Scanned pages need local OCR (for example `tesseract page.png out`) or a careful visual read.
Record unreadable pages and duplicate copies; they go in the report's sources table.

### 2. Find passages worth reading

```bash
python3 scripts/scan_records.py work/text > work/record_scan.md
```

The scan lists prior-history, causation, degenerative, denial, provider-mention and missed-care
phrases with file, page and line. It is a reading aid, not a finding. Read every page anyway;
the scan helps you not miss a line.

### 3. Extract encounters and bill lines

Follow `references/extraction-guide.md`. Write two CSV files in the schema of
`references/line-items-schema.md`:

- `work/encounters.csv`: one `RECORD` row per clinical encounter (visit date, provider, ICD-10,
  short description, source file and page). One encounter per document unless the document
  lists distinct dated visits. Report dates are not visit dates.
- `work/bills.csv`: one `BILL` row per charged line; `PAYMENT` rows for posted payments and
  adjustments; one `STATEMENT_TOTAL` row per statement totals block; `BILL_SUMMARY` rows for
  consolidated ledgers, with a verbatim `summary_evidence` sentence; `LIEN` rows for
  reimbursement claims.

Use the billing entity's exact name on both files so records pair with bills. While reading,
note for step 5: history statements, mechanism, causation quotes, providers mentioned, missed
visits, work status.

### 4. Run the reconciliation

```bash
python3 scripts/audit_ledger.py work/bills.csv work/encounters.csv \
  --date-of-loss 2026-03-02 --gap-days 30 --records-dir work/text -o work/audit
```

Outputs in `work/audit/`: `reconciliation.csv`, `provider_ledger.csv`, `audit_result.json`,
`audit_report.md`. `--records-dir` lets the script check summary quotes against the source
text. Read the findings. For each input problem (`INVALID_*`, `MISSING_*`, `UNVERIFIED_SUMMARY`),
check the row against the document, fix the CSV if you entered it wrong, and re-run. Never edit
a row to make a finding go away when the document really says it.

What the script checks is in `references/reconciliation-rules.md`; codes and severities are in
`references/audit-checks.md`.

### 5. Narrative review

Using your reading notes, add the findings the script cannot make (codes and guidance in
`references/audit-checks.md`):

- `PRIOR_INJURY` and `PRE_EXISTING_CONDITION`: earlier injuries or treatment to the same body
  part, degenerative or chronic findings. Do not call a finding acute or old beyond the
  record's words.
- `CAUSATION_STATEMENT`: every causation, aggravation or "consistent with" statement, quoted.
- `INCONSISTENT_HISTORY`: histories that disagree between providers (prior injuries,
  mechanism, loss of consciousness, onset, body parts).
- `MISSING_PROVIDER`: providers named in the records with no records or bills in the file.
- `GAP_EXPLANATION`: a note that explains a gap the script found.
- `LIEN_CHECK`: a lien that does not square with the ledger.

Also check each script finding against the records. For example, open the visit note for a
`DUPLICATE_CHARGE` date and say whether it documents one service or two.

### 6. Write the report

Fill `templates/audit-report.md`:

1. sources reviewed, with coverage gaps;
2. chronology, oldest first, one row per encounter, with cites;
3. ledger copied from `provider_ledger.csv` (do not retype numbers);
4. findings: script F-numbers and narrative N-numbers together, high to info;
5. specials summary per `references/specials-summary.md`: billed (counted once), paid by payer,
   adjustments, balances, liens (not added), open items with their amounts, future medical only
   as documented, and the billed-vs-paid **verify** note;
6. follow-up requests, using `templates/request-records-letter.md` and
   `templates/request-itemized-bill-letter.md` when the user wants letters;
7. method and limits.

### 7. Check before handing over

- Every number in sections 3 and 5 matches `audit_report.md` or `provider_ledger.csv`.
- Every chronology row and N-finding has a file and page, and every quote is verbatim.
- No lien, statement total or summary was added to specials.
- Unknown figures say "unknown" or "not listed", not $0.
- The report opens with the not-legal-advice and PHI notice.

Then give the user the report path and a five-line summary: total billed, paid, balance, the
high findings, and the open requests.

## Worked example

`examples/` holds a fictional case: six text records, `bills.csv` with planted problems (a
duplicate PT charge, a balance that does not compute, a 45-day gap, a prior-injury mention, a
charge with no visit note, a visit with no bill), the extracted `encounters.csv`, and the
expected outputs, including the full audit in `examples/expected/full_audit.md`. Read it once
before a first real audit.

## Files

| Path | Use |
|---|---|
| `scripts/audit_ledger.py` | Reconciliation and deterministic checks (stdlib). |
| `scripts/scan_records.py` | Passage finder with file / page / line (stdlib). |
| `references/extraction-guide.md` | How to read records and bills into rows. |
| `references/line-items-schema.md` | CSV / JSON columns and record types. |
| `references/reconciliation-rules.md` | What the script does and why. |
| `references/audit-checks.md` | All finding codes, severities, next steps. |
| `references/injuries-and-providers.md` | Provider matching and injury consolidation. |
| `references/specials-summary.md` | Demand-ready totals and the verify points. |
| `templates/` | Report and request-letter templates. |
| `docs/` | Browser demo with the same reconciliation logic. |
