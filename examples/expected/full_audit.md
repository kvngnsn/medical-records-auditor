# Medical Records Audit: Jordan A. Doe

**CONFIDENTIAL. ATTORNEY WORK PRODUCT. DRAFT FOR ATTORNEY REVIEW.**

> Synthetic worked example. The patient, providers, insurer and events are fictional.
>
> Not legal advice. Every entry is a draft for a licensed attorney to check against the source
> records. Figures come from `scripts/audit_ledger.py`; quotes are verbatim with file and page.
> Medical records are protected health information: prepare real audits locally.

| Field | Value |
|---|---|
| Client | Jordan A. Doe |
| Date of birth | 1988-07-19 |
| Date of loss | 2026-03-02 (rear-end motor vehicle collision) |
| Matter | Doe v. Roe (fictional) |
| Prepared | worked example for `medical-records-auditor` |
| Records reviewed through | 2026-07-06 (latest document: account statement) |
| Gap threshold | 30 days |

## 1. Sources reviewed

| # | File | Pages | Kind | Provider | Notes |
|---|---|---|---|---|---|
| 1 | records/01_bramblewood_er.txt | 1-2 | clinical | Bramblewood Emergency Hospital | ER physician record |
| 2 | records/02_quillstone_ortho.txt | 1-4 | clinical | Quillstone Orthopedics | 4 visits, one per page |
| 3 | records/03_fernhollow_pt.txt | 1-4 | clinical | Fernhollow Physical Therapy | evaluation, re-evaluation, daily notes |
| 4 | records/04_copperleaf_mri.txt | 1 | clinical | Copperleaf Imaging Center | exam 2026-05-22; report signed 2026-05-23 (report date is not a visit date) |
| 5 | records/05_account_summary.txt | 1 | billing_summary | Bramblewood Emergency Hospital | consolidated statement; restates account BEH-55012 |
| 6 | records/06_northgate_lien_notice.txt | 1 | lien_notice | Northgate Health Plan | asserted reimbursement claim |
| 7 | bills.csv | n/a | billing | 5 providers | itemized charges, payments and statement totals |

## 2. Treatment chronology

| Date | Provider | Visit | Key findings and diagnoses | Source |
|---|---|---|---|---|
| 2026-03-02 | Bramblewood Emergency Hospital | ER | Restrained driver, rear-ended at a red light. Neck pain, left shoulder pain 7/10, no LOC. CT cervical spine and left shoulder x-ray negative. Ketorolac 30 mg IM. Cervical sprain (S13.4XXA); left shoulder contusion (S40.012A). Follow up with primary care in 3-5 days. | 01_bramblewood_er.txt pp. 1-2 |
| 2026-03-09 | Quillstone Orthopedics | Initial Evaluation | Neck and left shoulder pain 6/10; paraspinal spasm, rotation 50 degrees. Denies prior neck or shoulder injury. Cervical sprain (S13.4XXA); left shoulder pain (M25.512). PT 2x/week for 6 weeks. | 02_quillstone_ortho.txt p. 1 |
| 2026-03-16 | Fernhollow Physical Therapy | PT | Initial evaluation. Reports a 2023 neck and low back episode treated by a chiropractor, resolved. NDI 42%. | 03_fernhollow_pt.txt p. 1 |
| 2026-03-19 | Fernhollow Physical Therapy | PT | Daily note; pain 6/10. | 03_fernhollow_pt.txt p. 2 |
| 2026-03-23 | Fernhollow Physical Therapy | PT | Daily note; pain 5/10. | 03_fernhollow_pt.txt p. 2 |
| 2026-03-26 | Fernhollow Physical Therapy | PT | Daily note; pain 5/10. | 03_fernhollow_pt.txt p. 2 |
| 2026-03-27 | Quillstone Orthopedics | Follow-up | Modest improvement, pain 5/10, rotation 60 degrees. Continue PT; MRI if no progress. | 02_quillstone_ortho.txt p. 2 |
| 2026-03-30 | Fernhollow Physical Therapy | PT | Daily note; pain 4/10. | 03_fernhollow_pt.txt p. 3 |
| *gap* | | | *45 days with no documented treatment (F05); explained in the next PT note (N09).* | |
| 2026-05-14 | Fernhollow Physical Therapy | PT | Re-evaluation. Missed visits 04/02-05/12 for childcare and work; home program continued. Pain 5/10, NDI 34%. | 03_fernhollow_pt.txt p. 3 |
| 2026-05-18 | Quillstone Orthopedics | Follow-up | Pain 5/10 radiating to the left trapezius. Causation opinion (N05). MRI ordered. | 02_quillstone_ortho.txt p. 3 |
| 2026-05-21 | Fernhollow Physical Therapy | PT | Daily note; pain 4/10. | 03_fernhollow_pt.txt p. 4 |
| 2026-05-22 | Copperleaf Imaging Center | Imaging | MRI cervical spine: mild degenerative disc disease C5-C6, small posterior bulge, chronicity indeterminate; no acute injury. | 04_copperleaf_mri.txt p. 1 |
| 2026-05-28 | Fernhollow Physical Therapy | PT | Daily note; pain 3/10; next visit to be scheduled. | 03_fernhollow_pt.txt p. 4 |
| 2026-06-15 | Quillstone Orthopedics | Follow-up | Discharge. Neck 2/10, shoulder resolved. Degeneration likely predates the collision; collision likely aggravated it (N04). No surgery. | 02_quillstone_ortho.txt p. 4 |

## 3. Billing ledger by provider

From `provider_ledger.csv`.

| Provider | Dates billed | Billed | Insurance paid | Patient paid | Other paid | Adjustments | Write-offs | Balance | Flags |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Bramblewood Emergency Hospital | 2026-03-02 | $4,743.00 | $2,180.00 | $150.00 | not listed | $2,213.00 | not listed | $200.00 | POSSIBLE_SAME_PROVIDER, SUMMARY_RECONCILED |
| Copperleaf Imaging Center | 2026-05-22 | $3,200.00 | $1,150.00 | $0.00 | not listed | $1,450.00 | not listed | $800.00 stated; computes to $600.00 | BALANCE_MATH |
| Fernhollow Physical Therapy | 2026-03-16 to 2026-06-08 | $2,225.00 | $960.00 | $0.00 | not listed | $705.00 | not listed | $560.00 | CHARGE_WITHOUT_RECORD, DUPLICATE_CHARGE |
| Quillstone Orthopedics | 2026-03-09 to 2026-05-18 | $945.00 | $0.00 | $0.00 | not listed | $0.00 | not listed | $945.00 | PROVIDER_GAP, RECORD_WITHOUT_BILL |
| Bramblewood Emergency Physicians | 2026-03-02 | $620.00 | $312.00 | $0.00 | not listed | $248.00 | not listed | $60.00 | |
| **Total** | | **$11,733.00** | **$4,602.00** | **$150.00** | **not listed** | **$4,616.00** | **not listed** | **$2,565.00** | |

The Bramblewood consolidated statement (05_account_summary.txt) restates account BEH-55012 and
matches the itemized bill on every amount, so it is counted once, not added. The facility bill
and the physician-group bill are separate accounts (F07).

## 4. Audit findings

| ID | Severity | Check | Provider | Date | Finding | Source |
|---|---|---|---|---|---|---|
| F01 | high | BALANCE_MATH | Copperleaf Imaging Center | | Stated balance $800.00; billed $3,200.00 - paid $1,150.00 - adjustments $1,450.00 = $600.00. Difference $200.00. | bills.csv B38-B40 |
| F02 | high | CHARGE_WITHOUT_RECORD | Fernhollow Physical Therapy | 2026-06-08 | Two PT lines ($200.00) billed for a date with no PT note. The last note (05/28) says the next visit was still to be scheduled. | bills.csv B34, B35 |
| F03 | high | DUPLICATE_CHARGE | Fernhollow Physical Therapy | 2026-03-19 | CPT 97110, 2 units, $130.00 billed twice on the same day; the PT note documents one 30-minute session. Possible overcharge $130.00. | bills.csv B19, B21; 03_fernhollow_pt.txt p. 2 |
| N01 | high | PRIOR_INJURY | Fernhollow Physical Therapy | 2026-03-16 | "Patient reports a prior episode of neck and low back pain after a lifting incident at work in 2023, treated with chiropractic care at Tidewell Chiropractic for about 6 weeks. States those symptoms fully resolved before this collision." | 03_fernhollow_pt.txt p. 1 |
| N02 | high | INCONSISTENT_HISTORY | Quillstone Orthopedics | 2026-03-09 | Orthopedics: "Patient denies any prior injury or treatment to the neck or shoulder." ER: "PAST MEDICAL HISTORY: None reported." PT, one week later, records the 2023 neck episode (N01). | 02_quillstone_ortho.txt p. 1; 01_bramblewood_er.txt p. 1; 03_fernhollow_pt.txt p. 1 |
| N03 | high | PRE_EXISTING_CONDITION | Copperleaf Imaging Center | 2026-05-22 | "Mild degenerative disc disease at C5-C6 with a small posterior disc bulge. Chronicity is indeterminate on this study." Onset is uncertain. | 04_copperleaf_mri.txt p. 1 |
| N04 | high | CAUSATION_STATEMENT | Quillstone Orthopedics | 2026-06-15 | "The degenerative changes at C5-C6 most likely predate the collision. The collision most likely aggravated them, producing the symptoms treated since 03/02/2026." Frames the neck claim as aggravation. | 02_quillstone_ortho.txt p. 4 |
| F04 | medium | RECORD_WITHOUT_BILL | Quillstone Orthopedics | 2026-06-15 | Discharge visit has no bill line; the statement predates it. Request an updated itemized bill. | encounters E14 |
| F05 | medium | TREATMENT_GAP | all providers | 2026-05-14 | 45 days with no documented treatment, 2026-03-30 to 2026-05-14. Explained in a note written at the time (N09). | encounters E08, E09 |
| N07 | medium | MISSING_PROVIDER | Tidewell Chiropractic | | Prior (2023) treating chiropractor; no records or bills in the file. | 03_fernhollow_pt.txt p. 1 |
| N08 | medium | MISSING_PROVIDER | Juniper Family Medicine | | ER discharge: "Follow up with primary care (Juniper Family Medicine) in 3-5 days." No primary-care records. | 01_bramblewood_er.txt p. 2 |
| N10 | medium | LIEN_CHECK | Northgate Health Plan | 2026-06-08 | The plan's paid-claims range for Fernhollow runs through 06/08/2026, the date with no PT note (F02). Check whether the $4,602.00 claim includes it. | 06_northgate_lien_notice.txt p. 1 |
| F06 | low | PROVIDER_GAP | Quillstone Orthopedics | 2026-05-18 | 52 days between orthopedic visits (03/27 to 05/18); the 03/27 plan said return in 4-6 weeks. | encounters E07, E10 |
| F07 | info | POSSIBLE_SAME_PROVIDER | Bramblewood Emergency Hospital | | Facility bill and physician-group bill for the same ER visit: separate accounts, both counted. | bills.csv |
| F08 | info | SUMMARY_RECONCILED | Bramblewood Emergency Hospital | | Consolidated statement matches the itemized bill on every amount; quote checked against the source text; counted once. | 05_account_summary.txt p. 1 |
| N05 | info | CAUSATION_STATEMENT | Quillstone Orthopedics | 2026-05-18 | "Within a reasonable degree of medical probability, the patient's cervical sprain and left shoulder contusion were caused by the motor vehicle collision of 03/02/2026." | 02_quillstone_ortho.txt p. 3 |
| N06 | info | CAUSATION_STATEMENT | Bramblewood Emergency Hospital | 2026-03-02 | "Mechanism and exam are consistent with acute cervical strain and left shoulder contusion from today's collision." Weaker than a causation opinion. | 01_bramblewood_er.txt p. 2 |
| N09 | info | GAP_EXPLANATION | Fernhollow Physical Therapy | 2026-05-14 | "Patient missed scheduled visits from 04/02/2026 to 05/12/2026 because of childcare and work schedule conflicts. Reports continued neck pain at home, doing the home program 3-4 times a week." | 03_fernhollow_pt.txt p. 3 |

## 5. Specials summary (draft for the demand)

- Past medical specials, billed and counted once: **$11,733.00** across 5 providers.
- Paid to date: $4,752.00 (Northgate Health Plan $4,602.00; patient $150.00; other payers not listed).
- Adjustments: $4,616.00. No separate write-offs listed.
- Outstanding provider balances: $2,565.00 as stated. Copperleaf's stated $800.00 computes to
  $600.00 (F01); if the arithmetic is right, balances total $2,365.00. **Verify** with Copperleaf.
- Asserted reimbursement claim (separate, not added): Northgate Health Plan $4,602.00. It equals
  the health-plan payments in the ledger. It is a claim, not an agreed payoff.
- Resolve before the demand goes out:
  - $130.00 possible duplicate (F03) and $200.00 billed without a record (F02). If both come
    out, billed specials fall to $11,403.00 and Fernhollow's charges to $1,895.00.
  - Quillstone 2026-06-15 visit not yet billed (F04): specials may rise.
  - Prior-injury and aggravation issues (N01-N04) bear on causation, not on the arithmetic.
- Future medical: none documented. Orthopedics discharged the patient with no surgery
  recommended (02_quillstone_ortho.txt p. 4).
- Whether the demand presents billed or paid amounts depends on the jurisdiction's
  collateral-source and paid-versus-incurred rules. **Verify**; this audit does not decide it.

## 6. Follow-up requests

| Provider | Request | Why | Finding |
|---|---|---|---|
| Fernhollow Physical Therapy | Corrected itemized bill; visit note for 2026-06-08 or a write-off | duplicate 97110; charge with no note | F02, F03 |
| Copperleaf Imaging Center | Corrected statement or payment ledger | balance does not compute | F01 |
| Quillstone Orthopedics | Updated itemized bill through 2026-06-15 | discharge visit unbilled | F04 |
| Tidewell Chiropractic | 2023 treatment records | prior neck complaint; shows resolution or not | N01, N02, N07 |
| Juniper Family Medicine | Records from 2023 to the present | ER follow-up; possible earlier complaints | N08 |
| Northgate Health Plan | Itemized paid-claims list with dates of service | confirm 06/08 is not in the claim | N10 |

## 7. Method and limits

- Line items from `bills.csv`; encounters extracted from the records into `encounters.csv`
  (see `references/extraction-guide.md`).
- Reconciled with `python3 scripts/audit_ledger.py case/bills.csv case/encounters.csv
  --date-of-loss 2026-03-02 --records-dir case/records -o expected`; passages located with
  `scripts/scan_records.py` and then read in full.
- Not checked: coding validity, reasonableness of charges, medical necessity, and records that
  were not produced. An interval in the produced records is not proof that no care occurred.
