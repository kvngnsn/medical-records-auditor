"""Tests for scripts/audit_ledger.py, scripts/scan_records.py and the demo sample.

Run from the repo root:  python3 -m unittest discover -s tests -v
Several cases port the AttorneyOS medical-billing tests to this line-item model.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)

import audit_ledger as A  # noqa: E402
import build_demo_sample  # noqa: E402
import make_golden  # noqa: E402
import scan_records  # noqa: E402


def load_cases():
    with open(os.path.join(HERE, "golden", "cases.json"), encoding="utf-8") as fh:
        return json.load(fh)


def rows(*dicts):
    return A.rows_from_records(list(dicts))


def codes(result, code=None):
    found = [f["code"] for f in result["findings"]]
    return found if code is None else [f for f in result["findings"] if f["code"] == code]


def provider(result, name):
    return [p for p in result["providers"] if p["provider"] == name][0]


SURGERY = dict(record_type="STATEMENT_TOTAL", provider="Lakeside Surgery Center",
               account="LS-1", billed="12450.00", insurance_paid="7800.00",
               patient_paid="650.00", adjustments="3200.00", balance="800.00")


class Parsing(unittest.TestCase):
    def test_missing_money_is_unknown_not_zero(self):
        self.assertEqual(A.parse_money(""), (None, True))
        self.assertEqual(A.parse_money("unknown"), (None, False))
        self.assertEqual(A.parse_money("0.00"), (0, True))
        self.assertEqual(A.parse_money("$1,234.56"), (123456, True))
        self.assertEqual(A.parse_money("(60.00)"), (-6000, True))
        self.assertEqual(A.parse_money("80.335"), (8034, True))

    def test_dates(self):
        self.assertEqual(A.parse_date("3/2/2026"), ("2026-03-02", True))
        self.assertEqual(A.parse_date("2026-02-29"), (None, False))
        self.assertEqual(A.parse_date(""), (None, True))
        self.assertEqual(A.day_number("2026-05-14") - A.day_number("2026-03-30"), 45)

    def test_header_aliases_and_camel_case(self):
        r = A.rows_from_csv_text("﻿DOS,Provider Name,Charges,ICD-10,balanceDue\n"
                                 "3/2/2026,Clinic,10,s13.4xxa,5\n")
        self.assertEqual(r, [{"date_of_service": "3/2/2026", "provider": "Clinic",
                              "billed": "10", "icd10": "s13.4xxa", "balance": "5"}])

    def test_provider_matching_ported_with_suffix_fix(self):
        self.assertTrue(A.provider_names_match("Dr. Kim", "Dr. Lee Kim"))
        self.assertTrue(A.provider_names_match("Anderson, MD", "Dr. Anderson"))
        self.assertTrue(A.provider_names_match("Lakeside Hospital ED", "Lakeside Hospital"))
        self.assertEqual(A.normalize_provider_name("Orlando Spine"), "orlando spine")
        self.assertNotEqual(A.provider_key("Lakeside Emergency Hospital"),
                            A.provider_key("Lakeside Emergency Physicians"))

    def test_summary_evidence_needs_a_consolidation_quote(self):
        q = "This consolidated statement reconciles the provider accounts listed below."
        self.assertTrue(A.summary_evidence_ok(q))
        self.assertFalse(A.summary_evidence_ok("Invoice total"))
        self.assertFalse(A.summary_evidence_ok(""))


class Accounting(unittest.TestCase):
    def test_statement_reconciles_without_counting_adjustments_as_payments(self):
        r = A.audit(rows(SURGERY))
        p = provider(r, "Lakeside Surgery Center")
        self.assertEqual((p["billed"], p["paid"], p["adjustments"], p["balance"]),
                         (1245000, 845000, 320000, 80000))
        self.assertNotIn("BALANCE_MATH", codes(r))

    def test_missing_payments_stay_unknown(self):
        r = A.audit(rows(dict(provider="Clinic", billed="12450", date_of_service="2026-01-05")))
        p = provider(r, "Clinic")
        self.assertIsNone(p["paid"])
        self.assertIsNone(p["balance"])
        self.assertEqual(codes(r, "PAYMENTS_UNKNOWN")[0]["severity"], "medium")

    def test_stated_zero_balance_kept_without_payment_breakdown(self):
        r = A.audit(rows(dict(record_type="STATEMENT_TOTAL", provider="Clinic", billed="895",
                              balance="0")))
        p = provider(r, "Clinic")
        self.assertEqual(p["balance"], 0)
        self.assertIsNone(p["paid"])

    def test_missing_payer_not_assumed_zero_on_a_statement(self):
        r = A.audit(rows(dict(record_type="STATEMENT_TOTAL", provider="Clinic", billed="900",
                              patient_paid="650")))
        self.assertIsNone(provider(r, "Clinic")["paid"])

    def test_conflicting_amounts_are_flagged_not_replaced(self):
        r = A.audit(rows(dict(SURGERY, balance="12450")))
        self.assertEqual(len(codes(r, "BALANCE_MATH")), 1)
        self.assertEqual(provider(r, "Lakeside Surgery Center")["balance"], 1245000)
        r = A.audit(rows(dict(SURGERY, paid="7800")))
        self.assertEqual(len(codes(r, "PAYMENT_MATH")), 1)

    def test_partial_sum_is_not_presented_as_complete(self):
        r = A.audit(rows(SURGERY, dict(provider="Other Clinic", billed="500",
                                       date_of_service="2026-02-01")))
        self.assertEqual(r["totals"]["billed"]["amount"], 1295000)
        self.assertIsNone(r["totals"]["paid"]["amount"])
        self.assertEqual(r["totals"]["paid"]["known_sum"], 845000)
        self.assertEqual(r["totals"]["paid"]["missing"], ["Other Clinic"])

    def test_credit_balance_kept(self):
        r = A.audit(rows(dict(record_type="STATEMENT_TOTAL", provider="Lab", billed="100",
                              paid="120", insurance_paid="120", patient_paid="0",
                              adjustments="0")))
        self.assertEqual(provider(r, "Lab")["balance"], -2000)
        self.assertIn("CREDIT_BALANCE", codes(r))

    def test_line_math(self):
        r = A.audit(rows(dict(provider="PT", cpt="97110", units="3", unit_price="65",
                              billed="215", date_of_service="2026-01-05")))
        self.assertEqual(codes(r, "LINE_MATH")[0]["amount"], 2000)


class Summaries(unittest.TestCase):
    QUOTE = "This consolidated statement reconciles the provider accounts listed below."

    def summary(self, **kw):
        base = dict(record_type="BILL_SUMMARY", provider="Lakeside Surgery Center",
                    account="LS-1", billed="12450.00", insurance_paid="7800.00",
                    patient_paid="650.00", adjustments="3200.00", balance="800.00",
                    summary_evidence=self.QUOTE, source_file="ledger.txt", source_page="1")
        base.update(kw)
        return base

    def test_verified_summary_matching_the_bill_is_counted_once(self):
        r = A.audit(rows(SURGERY, self.summary()))
        self.assertEqual(provider(r, "Lakeside Surgery Center")["billed"], 1245000)
        self.assertIn("SUMMARY_RECONCILED", codes(r))
        self.assertEqual(r["totals"]["billed"]["amount"], 1245000)

    def test_summary_mismatch_flagged_and_not_added(self):
        r = A.audit(rows(SURGERY, self.summary(insurance_paid="7000.00")))
        self.assertIn("SUMMARY_MISMATCH", codes(r))
        self.assertEqual(r["totals"]["billed"]["amount"], 1245000)

    def test_unverified_summary_is_excluded_when_bills_exist(self):
        r = A.audit(rows(SURGERY, self.summary(summary_evidence="Invoice total")))
        f = codes(r, "UNVERIFIED_SUMMARY")[0]
        self.assertEqual(f["severity"], "high")
        self.assertEqual(r["totals"]["billed"]["amount"], 1245000)

    def test_quote_must_appear_in_the_source_text_when_available(self):
        texts = {"ledger.txt": "An ordinary bill."}
        r = A.audit(rows(SURGERY, self.summary()), source_texts=texts)
        self.assertEqual([l["evidence_check"] for l in r["lines"]][1], "failed")
        texts = {"ledger.txt": "Header\n" + self.QUOTE}
        r = A.audit(rows(SURGERY, self.summary()), source_texts=texts)
        self.assertEqual([l["evidence_check"] for l in r["lines"]][1], "source-text")

    def test_different_provider_identity_is_not_reconciled(self):
        r = A.audit(rows(SURGERY, self.summary(provider="Lakeside Surgery Physicians")))
        self.assertNotIn("SUMMARY_RECONCILED", codes(r))
        same = codes(r, "POSSIBLE_SAME_PROVIDER")
        self.assertEqual(same[0]["severity"], "medium")

    def test_statement_total_checked_against_lines(self):
        r = A.audit(rows(
            dict(provider="PT", account="A", billed="100", date_of_service="2026-01-05", cpt="97110"),
            dict(provider="PT", account="A", billed="50", date_of_service="2026-01-06", cpt="97110"),
            dict(record_type="STATEMENT_TOTAL", provider="PT", account="A", billed="175")))
        self.assertEqual(codes(r, "TOTAL_MISMATCH")[0]["amount"], 2500)
        self.assertEqual(provider(r, "PT")["billed"], 15000)


class DuplicatesAndRecords(unittest.TestCase):
    def test_visit_amounts_do_not_add_to_the_bill(self):
        r = A.audit(rows(
            dict(record_type="RECORD", provider="Larkspur Hand PT", date_of_service="2025-04-10",
                 description="Therapy", billed="185", source_file="clinical", source_page="1"),
            dict(record_type="RECORD", provider="Larkspur Hand PT", date_of_service="2025-06-03",
                 description="Therapy", billed="185", source_file="clinical", source_page="2"),
            dict(record_type="STATEMENT_TOTAL", provider="Larkspur Hand PT", billed="2220")))
        self.assertEqual(r["totals"]["billed"]["amount"], 222000)
        self.assertEqual(len(r["encounters"]), 2)
        self.assertIn("RECORD_AMOUNT_IGNORED", codes(r))

    def test_repeated_extraction_collapsed_but_equal_price_services_kept(self):
        line = dict(provider="Hospital", date_of_service="2026-02-20", description="Room",
                    billed="1000", source_file="s.pdf", source_page="1", source_line="3")
        r = A.audit(rows(line, dict(line), dict(line, description="Pharmacy", source_line="4")))
        self.assertEqual(r["totals"]["billed"]["amount"], 200000)
        self.assertIn("REPEATED_EXTRACTION", codes(r))
        self.assertNotIn("DUPLICATE_CHARGE", codes(r))

    def test_duplicate_charge_flagged_and_still_counted(self):
        line = dict(provider="PT", date_of_service="2026-03-19", cpt="97110", units="2",
                    billed="130", source_file="bill.pdf", source_page="1")
        r = A.audit(rows(dict(line, source_line="5"), dict(line, source_line="7")))
        dup = codes(r, "DUPLICATE_CHARGE")[0]
        self.assertEqual(dup["amount"], 13000)
        self.assertEqual(r["totals"]["billed"]["amount"], 26000)

    def test_facility_and_physician_bills_stay_separate(self):
        r = A.audit(rows(
            dict(provider="Lakeside Emergency Hospital", billed="1850", date_of_service="2026-03-02"),
            dict(provider="Lakeside Emergency Physicians", billed="620", date_of_service="2026-03-02")))
        self.assertEqual(len(r["providers"]), 2)
        self.assertEqual(codes(r, "POSSIBLE_SAME_PROVIDER")[0]["severity"], "info")

    def test_gaps_per_provider_despite_visits_elsewhere(self):
        def rec(p, d):
            return dict(record_type="RECORD", provider=p, date_of_service=d)
        r = A.audit(rows(rec("Hand PT", "2025-06-03"), rec("Neck PT", "2025-06-09"),
                         rec("Hand PT", "2025-04-10"), rec("Neck PT", "2025-04-07"),
                         dict(provider="Hand PT", date_of_service="2025-05-01", billed="10")))
        gaps = [(g["scope"], g["provider"], g["days"]) for g in r["gaps"]]
        # The 54-day Hand PT interval is also the overall gap, so it is reported once.
        self.assertEqual(gaps, [("all", "", 54), ("provider", "Neck PT", 63)])

    def test_gap_threshold_configurable(self):
        def rec(d):
            return dict(record_type="RECORD", provider="PT", date_of_service=d)
        r = A.audit(rows(rec("2026-01-01"), rec("2026-01-21")), gap_days=14)
        self.assertEqual(r["gaps"][0]["days"], 20)
        r = A.audit(rows(rec("2026-01-01"), rec("2026-01-21")))
        self.assertEqual(r["gaps"], [])

    def test_pre_loss_and_delay_checks(self):
        def rec(d):
            return dict(record_type="RECORD", provider="Chiro", date_of_service=d)
        r = A.audit(rows(rec("2025-11-03"), rec("2026-03-01")), date_of_loss="2026-01-10")
        self.assertIn("ENCOUNTER_BEFORE_LOSS", codes(r))
        self.assertIn("INITIAL_TREATMENT_DELAY", codes(r))
        self.assertEqual(r["gaps"], [])

    def test_liens_never_added(self):
        r = A.audit(rows(dict(provider="Clinic", billed="100", date_of_service="2026-01-05"),
                         dict(record_type="LIEN", provider="Health Plan", lien_asserted="80")))
        self.assertEqual(r["totals"]["billed"]["amount"], 10000)
        self.assertEqual(r["specials"]["liens_asserted"], 8000)


class WorkedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cases = load_cases()
        cls.result = make_golden.run_case(cases["example"])

    def test_planted_problems_are_found(self):
        r = self.result
        dup = codes(r, "DUPLICATE_CHARGE")[0]
        self.assertEqual((dup["line_ids"], dup["amount"]), (["B19", "B21"], 13000))
        bal = codes(r, "BALANCE_MATH")[0]
        self.assertEqual((bal["provider"], bal["amount"]), ("Copperleaf Imaging Center", 20000))
        gap = codes(r, "TREATMENT_GAP")[0]
        self.assertIn("45-day interval", gap["message"])
        self.assertEqual(codes(r, "CHARGE_WITHOUT_RECORD")[0]["date"], "2026-06-08")
        self.assertEqual(codes(r, "RECORD_WITHOUT_BILL")[0]["date"], "2026-06-15")
        self.assertIn("SUMMARY_RECONCILED", codes(r))

    def test_totals(self):
        sp = self.result["specials"]
        self.assertEqual(sp["billed"], 1173300)
        self.assertEqual(sp["paid"], 475200)
        self.assertEqual(sp["balance"], 256500)
        self.assertEqual(sp["balance_computed"], 236500)
        self.assertEqual(sp["liens_asserted"], 460200)


class Goldens(unittest.TestCase):
    def test_python_output_matches_goldens(self):
        cases = load_cases()
        for name, case in cases.items():
            for fname, text in make_golden.outputs(name, case).items():
                with open(os.path.join(HERE, "golden", fname), encoding="utf-8") as fh:
                    self.assertEqual(text, fh.read(), fname + " is stale; run tests/make_golden.py")

    def test_cli_reproduces_committed_example_outputs(self):
        ex = os.path.join(ROOT, "examples")
        with tempfile.TemporaryDirectory() as out:
            with contextlib.redirect_stdout(io.StringIO()):
                A.main([os.path.join(ex, "case", "bills.csv"),
                        os.path.join(ex, "case", "encounters.csv"), "--date-of-loss", "2026-03-02",
                        "--records-dir", os.path.join(ex, "case", "records"), "-o", out])
            for name in ("reconciliation.csv", "provider_ledger.csv", "audit_result.json",
                         "audit_report.md"):
                with open(os.path.join(out, name), encoding="utf-8") as a, \
                        open(os.path.join(ex, "expected", name), encoding="utf-8") as b:
                    self.assertEqual(a.read(), b.read(), name)

    def test_demo_sample_is_current(self):
        with open(os.path.join(ROOT, "docs", "sample.js"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), build_demo_sample.build(),
                             "docs/sample.js is stale; run scripts/build_demo_sample.py")


class ScanRecords(unittest.TestCase):
    def test_pages_from_markers_and_form_feeds(self):
        text = "--- Page 1 ---\nNo prior injuries.\n--- Page 2 ---\nSeen at Example Clinic.\f" \
               "Patient denies pain."
        hits = scan_records.scan_text(text, "r.txt")
        pages = sorted(set((h["category"], h["page"]) for h in hits))
        self.assertIn(("prior_history", 1), pages)
        self.assertIn(("provider_mention", 2), pages)
        self.assertIn(("denial", 3), pages)

    def test_example_records(self):
        hits = scan_records.scan_paths([os.path.join(ROOT, "examples", "case", "records")])
        found = set((h["category"], h["file"], h["page"]) for h in hits)
        self.assertIn(("prior_history", "03_fernhollow_pt.txt", 1), found)
        self.assertIn(("causation", "02_quillstone_ortho.txt", 3), found)
        self.assertIn(("degenerative", "04_copperleaf_mri.txt", 1), found)
        self.assertIn(("provider_mention", "01_bramblewood_er.txt", 2), found)
        self.assertIn(("missed_care", "03_fernhollow_pt.txt", 3), found)
        with open(os.path.join(ROOT, "examples", "expected", "record_scan.md"),
                  encoding="utf-8") as fh:
            self.assertEqual(scan_records.to_markdown(hits), fh.read())


if __name__ == "__main__":
    unittest.main()
