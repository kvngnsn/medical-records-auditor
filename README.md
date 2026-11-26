# medical-records-auditor

A Claude skill that audits a personal-injury client's medical records and bills, plus an offline browser demo of its bill reconciliation.

## What it does

- **Treatment chronology** with a file and page cite on every row.
- **Per-provider billing ledger:** billed, insurance / patient / other payments, adjustments, write-offs and balance, with CPT and ICD-10 codes where the bills print them.
- **Audit findings with severity.** The script finds duplicate charges, math errors (units x price, payments, balances, statement totals), charges without a matching record, visits without a bill, and treatment gaps over a threshold you set (default 30 days). Claude's record review finds prior injuries and pre-existing conditions, causation statements, inconsistent histories between providers, and providers mentioned in the records but missing from the file.
- **Specials summary for a demand:** past medical specials counted once, paid vs billed, outstanding balances, and asserted liens kept separate. Every open item that could change a number is listed.
- **Deterministic arithmetic.** `scripts/audit_ledger.py` (Python standard library only) does the math. Claude never adds up bills in its head.

## Quick start

Install as a Claude Code skill:

```sh
git clone https://github.com/kvngnsn/medical-records-auditor ~/.claude/skills/medical-records-auditor
```

Then ask Claude something like "audit the medical records and bills in `~/cases/doe/records`, date of loss 2026-03-02". The skill extracts encounters and bill lines, runs the script, reviews the records, and fills `templates/audit-report.md`.

Run the reconciliation on its own:

```sh
python3 scripts/audit_ledger.py examples/case/bills.csv examples/case/encounters.csv \
  --date-of-loss 2026-03-02 --gap-days 30 --records-dir examples/case/records -o audit-output
python3 scripts/scan_records.py examples/case/records     # passages to read, with page and line
```

Demo (no install, no upload, works offline): https://kvngnsn.github.io/medical-records-auditor/. Open `docs/index.html` locally for the same page. Load the sample case, or open your own line-item CSV.

## How it works

1. **Extract** (Claude, `references/extraction-guide.md`): one `RECORD` row per encounter and one `BILL` row per charged line, plus `PAYMENT`, `STATEMENT_TOTAL`, `BILL_SUMMARY` and `LIEN` rows ([schema](references/line-items-schema.md)). The rules are ported from the source app's extraction prompts: one encounter per document unless visits are listed separately, report dates are not visit dates, and totals and demand amounts are never charges.
2. **Reconcile** (`scripts/audit_ledger.py`, [rules](references/reconciliation-rules.md)): each figure comes from the line items first, then the statement totals, then a verified consolidated summary. The other sources are cross-checks and are never added. A blank amount is unknown, not zero. Liens are listed and never added.
3. **Review** (Claude, [checks](references/audit-checks.md)): verbatim, cited findings on prior injuries, causation, inconsistent histories, missing providers and gap explanations.
4. **Report** (`templates/audit-report.md`): chronology, ledger, findings, specials summary, follow-up requests. `examples/expected/full_audit.md` is the finished example.

The browser demo (`docs/ledger.js`) is a line-for-line port of the Python script. Both are tested against the same golden files, so the browser and the CLI give the same answers.

## Worked example

`examples/case/` is a fictional rear-end collision case (Doe v. Roe): six text records, `bills.csv` and the extracted `encounters.csv`. The bills contain planted problems:

- a duplicate PT charge (CPT 97110 twice on 2026-03-19);
- a math error (an imaging balance stated as $800.00 that computes to $600.00);
- a 45-day gap in treatment (2026-03-30 to 2026-05-14);
- a prior-injury mention (a 2023 neck episode treated by a chiropractor);
- a PT charge with no visit note, and an orthopedic visit with no bill.

`examples/expected/` holds the script outputs, the record scan, the narrative findings and the full audit.

## Limits and verify notes

- Logic and rules are as of the AttorneyOS snapshot, Nov 2026.
- The script does not judge coding validity, medical necessity or whether charges are reasonable.
- Records are paired with bills by provider name and exact date. Use the billing entity's name on every row. Facility bills dated at admission may not pair with records dated at discharge.
- Severity labels are triage aids, not legal conclusions.
- **Verify:** whether a demand presents billed or paid amounts depends on the jurisdiction's collateral-source and paid-versus-incurred rules. The source app did not encode them, and neither does this skill.
- **Verify:** the request-letter templates contain general HIPAA statements (30-day response, fee limits) carried over from the source. They are marked in the templates and were not checked for any jurisdiction.
- Text extraction from scanned PDFs depends on local OCR quality. Unreadable pages are reported as gaps, never skipped.

## Tests

```sh
python3 -m unittest discover -s tests -v   # Python: script, scanner, goldens, examples, demo sample
npm test                                   # Node 18+: browser logic against the same goldens
```

After a deliberate logic change, regenerate the goldens and the demo sample with `python3 tests/make_golden.py` and `python3 scripts/build_demo_sample.py`.

## Provenance

Extracted from AttorneyOS, a Virginia personal-injury litigation app (2025–2026).

## Disclaimer

Not legal advice. Every output is a draft for review by a licensed attorney. Verify figures, quotes and dates against the source records and official sources before relying on them. Medical records are protected health information: run this locally, and do not send records or text from them to third-party services without the client's authorization. All names and data in this repository are fictional.

## License

MIT. Copyright (c) 2026 kvngnsn. See [LICENSE](LICENSE).
