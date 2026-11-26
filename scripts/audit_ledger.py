#!/usr/bin/env python3
"""Deterministic medical-bill reconciliation for personal-injury cases.

Reads line items (CSV or JSON; schema in references/line-items-schema.md) and
writes four files:

  reconciliation.csv   one row per input line, with status and flags
  provider_ledger.csv  one row per provider: billed / paid / adjustments /
                       write-offs / balance
  audit_result.json    everything above plus findings, gaps, encounters,
                       liens and the specials summary
  audit_report.md      the same, as a markdown report for attorney review

Checks: duplicate charges, line / payment / balance math, statement and
summary totals against line items, treatment gaps (overall and per
provider), charges without a matching clinical record, encounters without a
matching bill, providers with no payment data, and asserted liens kept out of
the totals.

Standard library only. docs/ledger.js implements the same logic for the
browser demo; tests/golden/*.json keeps the two in step.

Draft for attorney review. Not legal advice. Run locally: medical records and
bills are protected health information.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
from datetime import date

VERSION = "1.0.0"

FIELDS = [
    "line_id", "record_type", "provider", "account", "date_of_service", "cpt",
    "icd10", "description", "units", "unit_price", "billed", "insurance_paid",
    "patient_paid", "other_paid", "paid", "adjustments", "write_offs", "balance",
    "lien_asserted", "lien_negotiated", "summary_evidence", "source_file",
    "source_page", "source_line",
]

MONEY_FIELDS = [
    "unit_price", "billed", "insurance_paid", "patient_paid", "other_paid", "paid",
    "adjustments", "write_offs", "balance", "lien_asserted", "lien_negotiated",
]

# Fields reconciled per provider account, in report order.
LEDGER_FIELDS = [
    "billed", "insurance_paid", "patient_paid", "other_paid", "paid",
    "adjustments", "write_offs", "balance",
]

HEADER_ALIASES = {
    "id": "line_id", "line": "line_id", "line_no": "line_id", "row_id": "line_id",
    "type": "record_type", "recordtype": "record_type", "kind": "record_type",
    "provider_name": "provider", "facility": "provider", "payee": "provider",
    "lienholder": "provider",
    "account_number": "account", "account_no": "account", "acct": "account",
    "dos": "date_of_service", "date": "date_of_service", "service_date": "date_of_service",
    "visit_date": "date_of_service",
    "cpt_code": "cpt", "cpt_codes": "cpt", "hcpcs": "cpt", "code": "cpt",
    "procedure_code": "cpt",
    "icd": "icd10", "icd_10": "icd10", "icd10_code": "icd10", "icd10_codes": "icd10",
    "diagnosis_codes": "icd10", "dx": "icd10",
    "service": "description", "treatment": "description", "desc": "description",
    "qty": "units", "quantity": "units",
    "rate": "unit_price", "price": "unit_price",
    "amount": "billed", "charge": "billed", "charges": "billed",
    "billed_amount": "billed", "gross_charges": "billed", "bill_amount": "billed",
    "insurance_paid_amount": "insurance_paid", "insurance_payment": "insurance_paid",
    "ins_paid": "insurance_paid",
    "patient_paid_amount": "patient_paid", "patient_payment": "patient_paid",
    "pt_paid": "patient_paid",
    "other_paid_amount": "other_paid", "other_payment": "other_paid",
    "paid_amount": "paid", "total_paid": "paid", "payments": "paid",
    "adjustment": "adjustments", "insurance_adjustment": "adjustments",
    "contractual_adjustment": "adjustments",
    "write_off": "write_offs", "writeoff": "write_offs", "writeoffs": "write_offs",
    "balance_due": "balance", "outstanding": "balance", "outstanding_balance": "balance",
    "asserted_amount": "lien_asserted", "negotiated_amount": "lien_negotiated",
    "account_summary_evidence": "summary_evidence", "evidence": "summary_evidence",
    "file": "source_file", "source": "source_file", "page": "source_page",
    "source_line_no": "source_line",
}

TYPE_ALIASES = {
    "": "BILL", "BILL": "BILL", "BILLS": "BILL", "MEDICAL_BILL": "BILL", "CHARGE": "BILL",
    "PAYMENT": "PAYMENT", "PAYMENTS": "PAYMENT", "ADJUSTMENT": "PAYMENT", "CREDIT": "PAYMENT",
    "STATEMENT_TOTAL": "STATEMENT_TOTAL", "TOTAL": "STATEMENT_TOTAL",
    "STATEMENT": "STATEMENT_TOTAL",
    "BILL_SUMMARY": "BILL_SUMMARY",
    "RECORD": "RECORD", "RECORDS": "RECORD", "ENCOUNTER": "RECORD", "IMAGING": "RECORD",
    "OPERATIVE": "RECORD", "DISCHARGE": "RECORD", "AMBULANCE": "RECORD",
    "LIEN": "LIEN",
}

BILLING_TYPES = ("BILL", "PAYMENT", "STATEMENT_TOTAL", "BILL_SUMMARY")
SUMMARY_TYPES = ("STATEMENT_TOTAL", "BILL_SUMMARY")
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}
SEVERITIES = ["high", "medium", "low", "info"]


# ---------------------------------------------------------------- parsing

def normalize_header(header):
    h = "" if header is None else str(header)
    h = h.replace("\ufeff", "").strip()
    h = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", h)
    h = re.sub(r"[^A-Za-z0-9]+", "_", h).strip("_").lower()
    return HEADER_ALIASES.get(h, h)


def _cell(value):
    if value is None or isinstance(value, bool) or isinstance(value, dict):
        return ""
    if isinstance(value, list):
        return "; ".join(_cell(v) for v in value if _cell(v) != "")
    return str(value)


def rows_from_records(records):
    """Normalize a list of {header: value} mappings into string-valued rows."""
    rows = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        row = {}
        for key, value in rec.items():
            k = normalize_header(key)
            v = _cell(value).strip()
            if k not in row or row[k] == "":
                row[k] = v
        if any(v != "" for v in row.values()):
            rows.append(row)
    return rows


def rows_from_csv_text(text):
    text = text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(text, newline=""))
    table = [r for r in reader]
    if not table:
        return []
    headers = [normalize_header(h) for h in table[0]]
    rows = []
    for raw in table[1:]:
        row = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            v = raw[i].strip() if i < len(raw) else ""
            if h not in row or row[h] == "":
                row[h] = v
        if any(v != "" for v in row.values()):
            rows.append(row)
    return rows


def rows_from_json_text(text):
    data = json.loads(text)
    if isinstance(data, dict):
        for key in ("line_items", "lineItems", "rows", "records"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError("JSON input must be a list of line items or {\"line_items\": [...]}")
    return rows_from_records(data)


def read_input(path, fmt=None):
    with open(path, "r", encoding="utf-8-sig") as fh:
        text = fh.read()
    kind = fmt or ("json" if path.lower().endswith(".json") else "csv")
    return rows_from_json_text(text) if kind == "json" else rows_from_csv_text(text)


def parse_money(value):
    """Return (cents or None, ok). Blank is unknown (None, True); junk is (None, False)."""
    s = "" if value is None else str(value).strip()
    if s == "":
        return None, True
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = s.replace("$", "").replace(",", "").replace(" ", "")
    if s.startswith("-"):
        neg = not neg
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    m = re.match(r"^([0-9]*)(?:\.([0-9]*))?$", s)
    if not m or (m.group(1) == "" and not m.group(2)):
        return None, False
    whole = int(m.group(1) or "0")
    frac = ((m.group(2) or "") + "000")[:3]
    cents = whole * 100 + int(frac[:2])
    if int(frac[2]) >= 5:
        cents += 1
    return (-cents if neg and cents else cents), True


def parse_date(value):
    """Return (ISO date or None, ok). Accepts YYYY-MM-DD, YYYY/MM/DD, M/D/YYYY, M-D-YYYY."""
    s = "" if value is None else str(value).strip()
    if s == "":
        return None, True
    m = re.match(r"^([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})(?:[T ].*)?$", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^([0-9]{1,2})[-/]([0-9]{1,2})[-/]([0-9]{4})$", s)
        if not m:
            return None, False
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(y, mo, d).isoformat(), True
    except ValueError:
        return None, False


def day_number(iso):
    return date(int(iso[0:4]), int(iso[5:7]), int(iso[8:10])).toordinal()


def fmt_money(cents):
    if cents is None:
        return "unknown"
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return "%s$%s.%02d" % (sign, "{:,}".format(c // 100), c % 100)


def plain_money(cents):
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return "%s%d.%02d" % (sign, c // 100, c % 100)


def fmt_units(hundredths):
    if hundredths is None:
        return ""
    if hundredths % 100 == 0:
        return str(hundredths // 100)
    return plain_money(hundredths).rstrip("0")


def sum_known(values):
    """Sum only when every value is known; an empty list is unknown."""
    if not values or any(v is None for v in values):
        return None
    return sum(values)


def sum_present(values):
    present = [v for v in values if v is not None]
    return sum(present) if present else None


# ------------------------------------------------------- provider identity

def provider_key(name):
    # Deliberately keeps hospital / physician / facility qualifiers: a
    # facility bill and its physician-group bill are separate accounts.
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


_TITLE_PREFIX = re.compile(r"^(dr\.?|mr\.?|ms\.?|mrs\.?|prof\.?)\s+", re.I)
_CREDENTIAL_SUFFIX = re.compile(
    r"\s+(md|do|dc|np|pa-c|pa|rn|lpn|phd|dpt|dds|dmd|crna|pac|mph)\.?$", re.I)
_FACILITY_SUFFIX = re.compile(
    r"\s+(ed|er|ent|emergency (department|dept|room)|dept|department|clinic|"
    r"medical center|med ctr|hospital|center)$", re.I)


def normalize_provider_name(raw):
    if not raw:
        return ""
    s = str(raw).strip()
    s = re.sub(r"[.,;]", " ", s)
    s = _TITLE_PREFIX.sub("", s)
    s = _CREDENTIAL_SUFFIX.sub("", s)
    s = _FACILITY_SUFFIX.sub("", s)
    return re.sub(r"\s+", " ", s.lower()).strip()


def provider_names_match(a, b):
    """Loose match used to pair bills with records and to spot spelling variants."""
    na, nb = normalize_provider_name(a), normalize_provider_name(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    at, bt = na.split(), nb.split()
    shorter, longer = (at, bt) if len(at) <= len(bt) else (bt, at)
    if all(t in set(longer) for t in shorter):
        return True
    return (len(at) == 1 or len(bt) == 1) and at[-1] == bt[-1]


def _norm_ws(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def summary_evidence_ok(evidence):
    """A model label alone cannot establish that charges restate existing bills."""
    q = _norm_ws(evidence)
    return bool(q) \
        and re.search(r"\b(consolidated|reconciles?|summarizes?)\b", q) is not None \
        and re.search(r"\b(provider accounts?|underlying bills?|existing (?:bills?|charges)|bills)\b",
                      q) is not None


# ------------------------------------------------------------------ audit

class _Audit:
    def __init__(self, gap_days, date_of_loss, source_texts):
        self.gap_days = gap_days
        self.dol = date_of_loss
        self.source_texts = source_texts
        self.findings = []
        self.lines = []
        self.by_id = {}
        self._match_cache = {}

    def add(self, severity, code, provider="", provider_key_="", date_="", line_ids=None,
            amount=None, message=""):
        self.findings.append({
            "id": "", "severity": severity, "code": code, "provider": provider,
            "provider_key": provider_key_, "date": date_ or "",
            "line_ids": list(line_ids or []), "amount": amount, "message": message,
        })

    def match(self, a, b):
        key = (a, b)
        if key not in self._match_cache:
            self._match_cache[key] = provider_names_match(a, b)
        return self._match_cache[key]


def _line_from_row(raw, index, used_ids, au):
    def cell(k):
        return (raw.get(k) or "").strip()

    lid = cell("line_id") or "R%03d" % (index + 1)
    base, n = lid, 1
    while lid in used_ids:
        n += 1
        lid = "%s#%d" % (base, n)
    used_ids.add(lid)

    raw_type = re.sub(r"[\s\-]+", "_", cell("record_type").upper())
    rtype = TYPE_ALIASES.get(raw_type)
    provider = cell("provider")
    line = {
        "line_id": lid,
        "record_type": rtype or raw_type,
        "status": "",
        "provider": provider,
        "provider_key": provider_key(provider),
        "account": cell("account"),
        "date_of_service": "",
        "cpt": cell("cpt").upper(),
        "icd10": "; ".join(t.upper() for t in re.split(r"[;,|\s]+", cell("icd10")) if t),
        "description": re.sub(r"\s+", " ", cell("description")),
        "units": None,
    }
    for f in MONEY_FIELDS:
        line[f] = None
    line.update({
        "paid_total": None, "balance_computed": None,
        "summary_evidence": cell("summary_evidence"), "evidence_check": "",
        "source_file": cell("source_file"), "source_page": cell("source_page"),
        "source_line": cell("source_line"), "flags": [],
    })

    if rtype is None:
        line["status"] = "ignored"
        au.add("medium", "INVALID_TYPE", provider, line["provider_key"], "", [lid], None,
               "Line %s has unknown record_type \"%s\"; it was ignored. Use BILL, PAYMENT, "
               "STATEMENT_TOTAL, BILL_SUMMARY, RECORD or LIEN." % (lid, cell("record_type")))

    units, ok = parse_money(cell("units"))
    if not ok:
        au.add("medium", "INVALID_AMOUNT", provider, line["provider_key"], "", [lid], None,
               "Line %s: units \"%s\" is not a number; treated as unknown." % (lid, cell("units")))
    line["units"] = units
    for f in MONEY_FIELDS:
        cents, ok = parse_money(cell(f))
        if not ok:
            au.add("medium", "INVALID_AMOUNT", provider, line["provider_key"], "", [lid], None,
                   "Line %s: %s \"%s\" is not an amount; treated as unknown, not zero."
                   % (lid, f, cell(f)))
        line[f] = cents
    iso, ok = parse_date(cell("date_of_service"))
    if not ok:
        au.add("medium", "INVALID_DATE", provider, line["provider_key"], "", [lid], None,
               "Line %s: date \"%s\" is not a valid date (use YYYY-MM-DD)."
               % (lid, cell("date_of_service")))
    line["date_of_service"] = iso or ""
    if not provider and rtype is not None:
        au.add("medium", "MISSING_PROVIDER", "", "", line["date_of_service"], [lid], None,
               "Line %s has no provider name." % lid)
    return line


def _row_paid(line):
    """Total payments on one row.

    Charge, payment and record rows: a blank payer column means nothing was
    posted there. Statement totals and summaries: a missing payer is unknown,
    so the total is derived only when insurance and patient are both stated.
    """
    if line["paid"] is not None:
        return line["paid"]
    ins, pt, oth = line["insurance_paid"], line["patient_paid"], line["other_paid"]
    if line["record_type"] in SUMMARY_TYPES:
        if ins is not None and pt is not None:
            return ins + pt + (oth or 0)
        return None
    if ins is None and pt is None and oth is None:
        return None
    return (ins or 0) + (pt or 0) + (oth or 0)


def _has_money(line):
    return any(line[f] is not None for f in LEDGER_FIELDS)


def _summary_view(rows):
    view = {}
    for f in LEDGER_FIELDS:
        key = "paid_total" if f == "paid" else f
        view[f] = sum_known([r[key] for r in rows])
    return view


def _itemized_view(bills, posts):
    view = {"billed": sum_known([b["billed"] for b in bills]) if bills else None}
    for f in ("insurance_paid", "patient_paid", "other_paid", "adjustments", "write_offs"):
        view[f] = sum_present([r[f] for r in bills + posts])
    view["paid"] = sum_present([r["paid_total"] for r in bills + posts])
    view["balance"] = sum_known([b["balance"] for b in bills]) if bills else None
    return view


def _field_label(f):
    return f.replace("_", " ")


def audit(raw_rows, gap_days=30, date_of_loss=None, source_texts=None):
    """Reconcile normalized rows. Returns a JSON-serializable dict (money in cents)."""
    gap_days = int(gap_days)
    dol, ok = parse_date(date_of_loss)
    if not ok:
        raise ValueError("date_of_loss must be YYYY-MM-DD")
    au = _Audit(gap_days, dol, source_texts)

    used_ids = set()
    for i, raw in enumerate(raw_rows):
        line = _line_from_row(raw, i, used_ids, au)
        au.lines.append(line)
        au.by_id[line["line_id"]] = line
    lines = au.lines

    for line in lines:
        line["paid_total"] = _row_paid(line)

    # Summary evidence (consolidated ledgers only).
    for line in lines:
        if line["record_type"] != "BILL_SUMMARY" or line["status"]:
            continue
        ev = line["summary_evidence"]
        if not summary_evidence_ok(ev):
            line["evidence_check"] = "failed"
            continue
        text = None
        if source_texts and line["source_file"]:
            text = source_texts.get(line["source_file"])
            if text is None:
                text = source_texts.get(os.path.basename(line["source_file"].replace("\\", "/")))
        if text is None:
            line["evidence_check"] = "keywords-only"
        elif _norm_ws(ev) in _norm_ws(text):
            line["evidence_check"] = "source-text"
        else:
            line["evidence_check"] = "failed"

    # Repeated extraction of the same printed row: count once.
    seen = {}
    for line in lines:
        t = line["record_type"]
        if line["status"] or t == "LIEN":
            continue
        if t in ("BILL", "PAYMENT"):
            required = (line["source_file"], line["source_page"], line["source_line"])
        elif t in SUMMARY_TYPES:
            required = (line["source_file"], line["source_page"])
        else:
            required = (line["source_file"], line["source_page"], line["date_of_service"])
        if not all(required):
            continue
        key = json.dumps([t, line["provider_key"], line["account"].lower(), line["date_of_service"],
                          line["cpt"], line["description"].lower(), line["units"]]
                         + [line[f] for f in MONEY_FIELDS]
                         + [line["source_file"], line["source_page"], line["source_line"]])
        if key in seen:
            first = seen[key]
            line["status"] = "repeated-extraction"
            au.add("info", "REPEATED_EXTRACTION", line["provider"], line["provider_key"],
                   line["date_of_service"], [line["line_id"], first], None,
                   "Line %s repeats line %s (same source file, page and line); counted once."
                   % (line["line_id"], first))
        else:
            seen[key] = line["line_id"]

    # Per-line checks.
    for line in lines:
        if line["status"]:
            continue
        t, lid, p, pk = line["record_type"], line["line_id"], line["provider"], line["provider_key"]
        if t == "BILL":
            if line["billed"] is None:
                au.add("medium", "MISSING_AMOUNT", p, pk, line["date_of_service"], [lid], None,
                       "Line %s has no billed amount. Unknown is not zero: totals for this "
                       "provider stay unknown unless a statement total supplies them." % lid)
            if not line["date_of_service"]:
                au.add("low", "MISSING_DOS", p, pk, "", [lid], None,
                       "Line %s has no date of service. Use the service date only, never "
                       "the accident, statement or report date." % lid)
            if line["unit_price"] is not None and line["billed"] is not None:
                units = 100 if line["units"] is None else line["units"]
                prod = units * line["unit_price"]
                expected = (abs(prod) + 50) // 100 * (1 if prod >= 0 else -1)
                if expected != line["billed"]:
                    au.add("high", "LINE_MATH", p, pk, line["date_of_service"], [lid],
                           abs(expected - line["billed"]),
                           "Line %s: %s units x %s = %s, but the line bills %s (difference %s)."
                           % (lid, fmt_units(units), fmt_money(line["unit_price"]),
                              fmt_money(expected), fmt_money(line["billed"]),
                              fmt_money(abs(expected - line["billed"]))))
        if t == "PAYMENT" and line["billed"] is not None:
            au.add("medium", "PAYMENT_WITH_CHARGE", p, pk, line["date_of_service"], [lid], None,
                   "Payment line %s also carries a billed amount; the charge was ignored. "
                   "Put charges on BILL lines." % lid)
            line["billed"] = None
        if t == "RECORD" and not line["date_of_service"]:
            au.add("low", "UNDATED_ENCOUNTER", p, pk, "", [lid], None,
                   "Encounter %s has no visit date, so it cannot be placed in the chronology. "
                   "A report or signature date is not a visit date." % lid)
        if t == "LIEN" and line["lien_asserted"] is None:
            au.add("low", "LIEN_AMOUNT_MISSING", p, pk, "", [lid], None,
                   "Lien line %s has no asserted amount." % lid)
        if t in BILLING_TYPES or t == "RECORD":
            paid, ins, pt, oth = line["paid"], line["insurance_paid"], line["patient_paid"], line["other_paid"]
            if paid is not None:
                if t in SUMMARY_TYPES:
                    comparable = ins is not None and pt is not None
                else:
                    comparable = ins is not None or pt is not None or oth is not None
                if comparable:
                    parts = (ins or 0) + (pt or 0) + (oth or 0)
                    if parts != paid:
                        au.add("high", "PAYMENT_MATH", p, pk, line["date_of_service"], [lid],
                               abs(parts - paid),
                               "Line %s: total paid %s does not equal insurance %s + patient %s "
                               "+ other %s = %s. Check for another payer."
                               % (lid, fmt_money(paid), fmt_money(ins or 0), fmt_money(pt or 0),
                                  fmt_money(oth or 0), fmt_money(parts)))
        if t in ("BILL", "RECORD"):
            b, pd, adj = line["billed"], line["paid_total"], line["adjustments"]
            if b is not None and pd is not None and adj is not None:
                line["balance_computed"] = b - pd - adj - (line["write_offs"] or 0)
                if line["balance"] is not None and line["balance"] != line["balance_computed"]:
                    diff = abs(line["balance"] - line["balance_computed"])
                    au.add("high", "BALANCE_MATH", p, pk, line["date_of_service"], [lid], diff,
                           "Line %s: stated balance %s does not equal billed - paid - adjustments"
                           " - write-offs = %s (difference %s)."
                           % (lid, fmt_money(line["balance"]),
                              fmt_money(line["balance_computed"]), fmt_money(diff)))

    active = [l for l in lines if not l["status"]]

    # Clinical-record amounts count only when the provider has no bills.
    billing_keys = set(l["provider_key"] for l in active if l["record_type"] in BILLING_TYPES)
    only, ignored = {}, {}
    for line in active:
        if line["record_type"] != "RECORD":
            continue
        if _has_money(line) and line["provider_key"] not in billing_keys:
            line["status"] = "record-amount"
            only.setdefault(line["provider_key"], []).append(line)
        else:
            line["status"] = "encounter"
            if _has_money(line):
                ignored.setdefault(line["provider_key"], []).append(line)
    for pk, rows in only.items():
        au.add("medium", "RECORD_AMOUNT_ONLY", rows[0]["provider"], pk, "",
               [r["line_id"] for r in rows], None,
               "The only billing evidence for %s is an amount in a clinical record; it was "
               "counted. Request the itemized bill." % rows[0]["provider"])
    for pk, rows in ignored.items():
        au.add("info", "RECORD_AMOUNT_IGNORED", rows[0]["provider"], pk, "",
               [r["line_id"] for r in rows], None,
               "Amounts in clinical records for %s were not added; that provider's bills are "
               "counted instead (a visit and its bill are not two charges)." % rows[0]["provider"])

    money_rows = [l for l in active if l["record_type"] in BILLING_TYPES
                  or l["status"] == "record-amount"]
    for line in lines:
        if not line["status"] and line["record_type"] in ("BILL", "PAYMENT"):
            line["status"] = "counted"
        elif not line["status"] and line["record_type"] == "LIEN":
            line["status"] = "lien-not-added"

    # Group by provider, then by account when every row has one.
    provider_order, provider_rows = [], {}
    for line in money_rows:
        pk = line["provider_key"]
        if pk not in provider_rows:
            provider_order.append(pk)
            provider_rows[pk] = []
        provider_rows[pk].append(line)

    providers = []
    for pk in provider_order:
        rows = provider_rows[pk]
        display = rows[0]["provider"] or "(unknown provider)"
        accounts = [r["account"].lower() for r in rows]
        if all(accounts):
            group_order, groups = [], {}
            for r in rows:
                a = r["account"].lower()
                if a not in groups:
                    group_order.append(a)
                    groups[a] = []
                groups[a].append(r)
        else:
            group_order, groups = [""], {"": rows}
            if any(accounts):
                au.add("info", "MIXED_ACCOUNTS", display, pk, "", [], None,
                       "Some rows for %s have no account number, so all of this provider's "
                       "rows were reconciled as one account." % display)
        group_results = [_reconcile_group(au, display, pk, groups[a]) for a in group_order]

        bill_lines = [r for r in rows if r["record_type"] == "BILL" or r["status"] == "record-amount"]
        dates = sorted(r["date_of_service"] for r in bill_lines if r["date_of_service"])
        prov = {
            "provider": display, "provider_key": pk,
            "accounts": sorted(set(r["account"] for r in rows if r["account"])),
            "first_date": dates[0] if dates else "", "last_date": dates[-1] if dates else "",
            "line_count": len(bill_lines),
        }
        for f in LEDGER_FIELDS:
            prov[f] = sum_known([g["fields"][f] if f != "balance" else g["balance"]
                                 for g in group_results])
        prov["balance_stated"] = sum_known([g["fields"]["balance"] for g in group_results])
        prov["balance_computed"] = sum_known([g["balance_computed"] for g in group_results])
        bases = set(g["balance_basis"] for g in group_results)
        prov["balance_basis"] = bases.pop() if len(bases) == 1 else (
            "unknown" if "unknown" in bases else "mixed")
        billed_bases = []
        for g in group_results:
            if g["basis"]["billed"] and g["basis"]["billed"] not in billed_bases:
                billed_bases.append(g["basis"]["billed"])
        prov["billed_basis"] = "+".join(billed_bases)
        prov["flags"] = []
        providers.append(prov)

    providers.sort(key=lambda p: (p["billed"] is None, -(p["billed"] or 0), p["provider_key"]))

    # Duplicate charges among counted bill lines.
    dup_order, dups = [], {}
    for line in lines:
        if line["status"] != "counted" or line["record_type"] != "BILL":
            continue
        if not line["date_of_service"] or line["billed"] is None:
            continue
        if line["cpt"]:
            code = line["cpt"]
        elif line["description"]:
            code = "desc:" + line["description"].lower()
        else:
            continue
        key = json.dumps([line["provider_key"], line["date_of_service"], code, line["billed"],
                          100 if line["units"] is None else line["units"]])
        if key not in dups:
            dup_order.append(key)
            dups[key] = []
        dups[key].append(line)
    for key in dup_order:
        group = dups[key]
        if len(group) < 2:
            continue
        first = group[0]
        n = len(group)
        amount = first["billed"] * (n - 1)
        label = ("CPT " + first["cpt"]) if first["cpt"] else ('"%s"' % first["description"])
        files = set(g["source_file"] for g in group)
        if files == {""}:
            where = "Source files not recorded: confirm against the statements."
        elif len(files) == 1:
            where = ("Same source file: confirm on the statement whether the provider billed "
                     "it twice or the line was entered twice.")
        else:
            where = ("Different source files: a later statement may restate earlier charges; "
                     "count once if so.")
        au.add("high", "DUPLICATE_CHARGE", first["provider"], first["provider_key"],
               first["date_of_service"], [g["line_id"] for g in group], amount,
               "%d identical charges for %s on %s: %s at %s each (lines %s). %s Some codes are "
               "legitimately billed more than once a day; check units and modifiers. "
               "Possible overcharge %s."
               % (n, first["provider"], first["date_of_service"], label,
                  fmt_money(first["billed"]), ", ".join(g["line_id"] for g in group), where,
                  fmt_money(amount)))

    # Encounters and gaps.
    records = [l for l in lines if l["record_type"] == "RECORD"
               and l["status"] in ("encounter", "record-amount")]
    counted_bills = [l for l in lines if l["status"] == "counted" and l["record_type"] == "BILL"]
    encounters = []
    if records:
        basis = "records"
        for r in records:
            if r["date_of_service"]:
                encounters.append({
                    "date": r["date_of_service"], "provider": r["provider"],
                    "provider_key": r["provider_key"], "description": r["description"],
                    "line_ids": [r["line_id"]], "source_file": r["source_file"],
                    "source_page": r["source_page"],
                })
    else:
        basis = "bill dates" if any(b["date_of_service"] for b in counted_bills) else "none"
        index = {}
        for b in counted_bills:
            if not b["date_of_service"]:
                continue
            k = (b["provider_key"], b["date_of_service"])
            if k not in index:
                index[k] = {
                    "date": b["date_of_service"], "provider": b["provider"],
                    "provider_key": b["provider_key"], "description": "",
                    "line_ids": [], "source_file": b["source_file"],
                    "source_page": b["source_page"], "_codes": [],
                }
                encounters.append(index[k])
            e = index[k]
            e["line_ids"].append(b["line_id"])
            code = b["cpt"] or b["description"]
            if code and code not in e["_codes"]:
                e["_codes"].append(code)
        for e in encounters:
            codes = e.pop("_codes")
            e["description"] = ("Billed service: " + ", ".join(codes)) if codes else "Billed service"
    encounters.sort(key=lambda e: e["date"])

    if dol:
        before = [e for e in encounters if e["date"] < dol]
        if before:
            au.add("medium", "ENCOUNTER_BEFORE_LOSS", before[0]["provider"],
                   before[0]["provider_key"], before[0]["date"],
                   [i for e in before for i in e["line_ids"]], None,
                   "%d encounter(s) dated before the date of loss %s (first: %s at %s). Possible "
                   "prior treatment of the same body parts, or a date error. Review."
                   % (len(before), dol, before[0]["date"], before[0]["provider"]))
    gap_points = [e for e in encounters if not dol or e["date"] >= dol]
    gaps = []
    dates = sorted(set(e["date"] for e in gap_points))
    if dol and dates:
        delay = day_number(dates[0]) - day_number(dol)
        if delay > gap_days:
            first = [e for e in gap_points if e["date"] == dates[0]]
            au.add("high", "INITIAL_TREATMENT_DELAY", first[0]["provider"],
                   first[0]["provider_key"], dates[0], [i for e in first for i in e["line_ids"]],
                   None,
                   "First documented treatment on %s was %d days after the date of loss %s. "
                   "Check for earlier care that is missing from the file."
                   % (dates[0], delay, dol))
    overall = set()
    for a, b in zip(dates, dates[1:]):
        days = day_number(b) - day_number(a)
        if days > gap_days:
            overall.add((a, b))
            gaps.append({"scope": "all", "provider": "", "provider_key": "", "from": a, "to": b,
                         "days": days})
            ids = [i for e in gap_points if e["date"] in (a, b) for i in e["line_ids"]]
            au.add("high" if days > 2 * gap_days else "medium", "TREATMENT_GAP", "", "", b, ids,
                   None,
                   "%d-day interval with no documented treatment from %s to %s (threshold %d "
                   "days). A gap in the produced records is not proof that no care occurred: "
                   "check for missing records and for an explanation in the next note."
                   % (days, a, b, gap_days))
    prov_order, prov_dates = [], {}
    for e in gap_points:
        if e["provider_key"] not in prov_dates:
            prov_order.append(e["provider_key"])
            prov_dates[e["provider_key"]] = []
        prov_dates[e["provider_key"]].append(e)
    for pk in prov_order:
        if not pk:
            continue
        pts = prov_dates[pk]
        pdates = sorted(set(e["date"] for e in pts))
        for a, b in zip(pdates, pdates[1:]):
            days = day_number(b) - day_number(a)
            if days > gap_days and (a, b) not in overall:
                gaps.append({"scope": "provider", "provider": pts[0]["provider"],
                             "provider_key": pk, "from": a, "to": b, "days": days})
                ids = [i for e in pts if e["date"] in (a, b) for i in e["line_ids"]]
                au.add("low", "PROVIDER_GAP", pts[0]["provider"], pk, b, ids, None,
                       "%d days between visits to %s (%s to %s); other providers saw the "
                       "patient in between. Check whether visits are missing."
                       % (days, pts[0]["provider"], a, b))
    gaps.sort(key=lambda g: (g["scope"] != "all", g["from"], g["provider_key"]))

    # Records against bills.
    if records:
        dated_records = [r for r in records if r["date_of_service"]]
        dated_bills = [b for b in counted_bills if b["date_of_service"]]
        billed_keys = set(b["provider_key"] for b in dated_bills)
        undated_billing = []
        for prov in providers:
            if prov["provider_key"] not in billed_keys:
                undated_billing.append(prov["provider"])
        order, grouped = [], {}
        for b in dated_bills:
            k = (b["provider_key"], b["date_of_service"])
            if k not in grouped:
                order.append(k)
                grouped[k] = []
            grouped[k].append(b)
        for k in order:
            group = grouped[k]
            name = group[0]["provider"]
            if any(r["date_of_service"] == k[1] and au.match(name, r["provider"])
                   for r in dated_records):
                continue
            any_record = any(au.match(name, r["provider"]) for r in dated_records)
            total = sum_present([g["billed"] for g in group])
            au.add("high", "CHARGE_WITHOUT_RECORD", name, k[0], k[1],
                   [g["line_id"] for g in group], total,
                   "No clinical record supplied for %s on %s to support %d billed line(s) "
                   "totaling %s.%s Request the visit note, or dispute the charge."
                   % (name, k[1], len(group), fmt_money(total),
                      "" if any_record else " No dated records from this provider were supplied."))
        order, grouped = [], {}
        for r in dated_records:
            k = (r["provider_key"], r["date_of_service"])
            if k not in grouped:
                order.append(k)
                grouped[k] = []
            grouped[k].append(r)
        for k in order:
            group = grouped[k]
            name = group[0]["provider"]
            if any(b["date_of_service"] == k[1] and au.match(name, b["provider"])
                   for b in dated_bills):
                continue
            if any(au.match(name, other) for other in undated_billing):
                continue
            au.add("medium", "RECORD_WITHOUT_BILL", name, k[0], k[1],
                   [g["line_id"] for g in group], None,
                   "%s encounter on %s has no matching bill line. Request an itemized bill (or "
                   "confirm there was no charge) so the specials are complete." % (name, k[1]))

    # Spelling variants or facility / physician pairs.
    keyed = sorted(providers, key=lambda p: p["provider_key"])
    for i, a in enumerate(keyed):
        for b in keyed[i + 1:]:
            if a["provider_key"] and b["provider_key"] and au.match(a["provider"], b["provider"]):
                risky = "summary" in a["billed_basis"] or "summary" in b["billed_basis"]
                au.add("medium" if risky else "info", "POSSIBLE_SAME_PROVIDER", a["provider"],
                       a["provider_key"], "", [], None,
                       "\"%s\" and \"%s\" may be one provider spelled two ways, or a facility "
                       "and its physician group (separate bills are normal). Check before "
                       "merging; never merge on amount alone.%s"
                       % (a["provider"], b["provider"],
                          " One of them is billed only through a consolidated summary, which "
                          "may restate the other's bills." if risky else ""))

    # Liens are reimbursement claims, not charges.
    liens = []
    for line in lines:
        if line["record_type"] == "LIEN" and line["status"] == "lien-not-added":
            liens.append({
                "line_id": line["line_id"], "lienholder": line["provider"],
                "asserted": line["lien_asserted"], "negotiated": line["lien_negotiated"],
                "description": line["description"], "source_file": line["source_file"],
                "source_page": line["source_page"],
            })

    totals = {}
    for f in LEDGER_FIELDS + ["balance_computed"]:
        vals = [p[f] for p in providers]
        totals[f] = {
            "amount": sum_known(vals),
            "known_sum": sum(v for v in vals if v is not None),
            "missing": [p["provider"] for p in providers if p[f] is None],
        }

    # Finalize findings.
    au.findings.sort(key=lambda f: (SEVERITY_RANK[f["severity"]], f["code"], f["provider"],
                                    f["date"], f["line_ids"][0] if f["line_ids"] else "",
                                    f["message"]))
    width = max(2, len(str(len(au.findings))))
    for i, f in enumerate(au.findings):
        f["id"] = "F%0*d" % (width, i + 1)
        for lid in f["line_ids"]:
            line = au.by_id.get(lid)
            if line is not None and f["code"] not in line["flags"]:
                line["flags"].append(f["code"])
        for prov in providers:
            if f["provider_key"] and prov["provider_key"] == f["provider_key"] \
                    and f["code"] not in prov["flags"]:
                prov["flags"].append(f["code"])
    for line in lines:
        line["flags"].sort()
    for prov in providers:
        prov["flags"].sort()

    def amount_sum(code):
        return sum(f["amount"] or 0 for f in au.findings if f["code"] == code)

    by_sev = dict((s, sum(1 for f in au.findings if f["severity"] == s)) for s in SEVERITIES)
    specials = {
        "billed": totals["billed"]["amount"],
        "insurance_paid": totals["insurance_paid"]["amount"],
        "patient_paid": totals["patient_paid"]["amount"],
        "other_paid": totals["other_paid"]["amount"],
        "paid": totals["paid"]["amount"],
        "adjustments": totals["adjustments"]["amount"],
        "write_offs": totals["write_offs"]["amount"],
        "balance": totals["balance"]["amount"],
        "balance_computed": totals["balance_computed"]["amount"],
        "liens_asserted": sum_present([l["asserted"] for l in liens]),
        "liens_negotiated": sum_present([l["negotiated"] for l in liens]),
        "possible_duplicates": amount_sum("DUPLICATE_CHARGE"),
        "charges_without_records": amount_sum("CHARGE_WITHOUT_RECORD"),
        "balance_differences": amount_sum("BALANCE_MATH"),
        "unbilled_encounters": sum(1 for f in au.findings if f["code"] == "RECORD_WITHOUT_BILL"),
        "providers_without_payments": [p["provider"] for p in providers if p["paid"] is None],
    }

    out_lines = []
    for line in lines:
        out = {}
        for k in ("line_id", "record_type", "status", "provider", "provider_key", "account",
                  "date_of_service", "cpt", "icd10", "description", "units"):
            out[k] = line[k]
        for f in MONEY_FIELDS:
            out[f] = line[f]
        for k in ("paid_total", "balance_computed", "summary_evidence", "evidence_check",
                  "source_file", "source_page", "source_line", "flags"):
            out[k] = line[k]
        out_lines.append(out)

    return {
        "tool": "medical-records-auditor/audit_ledger",
        "version": VERSION,
        "settings": {"gap_days": gap_days, "date_of_loss": dol},
        "encounter_basis": basis,
        "counts": {"lines": len(lines), "findings": len(au.findings), "by_severity": by_sev},
        "totals": totals,
        "specials": specials,
        "providers": providers,
        "findings": au.findings,
        "gaps": gaps,
        "encounters": encounters,
        "liens": liens,
        "lines": out_lines,
    }


def _reconcile_group(au, display, pk, rows):
    bills = [r for r in rows if r["record_type"] == "BILL" or r["status"] == "record-amount"]
    posts = [r for r in rows if r["record_type"] == "PAYMENT"]
    stmts = [r for r in rows if r["record_type"] == "STATEMENT_TOTAL"]
    sums = [r for r in rows if r["record_type"] == "BILL_SUMMARY"]
    verified = [s for s in sums if s["evidence_check"] in ("keywords-only", "source-text")]
    unverified = [s for s in sums if s not in verified]
    has_other = bool(bills or posts or stmts or verified)
    for s in unverified:
        if has_other:
            s["status"] = "excluded"
            au.add("high", "UNVERIFIED_SUMMARY", display, pk, s["date_of_service"], [s["line_id"]],
                   None,
                   "Summary line %s for %s has no verified consolidation quote, so it was not "
                   "reconciled and not added. Confirm whether it restates these bills (leave it "
                   "out) or is a separate account (re-type it as STATEMENT_TOTAL or BILL)."
                   % (s["line_id"], display))
        else:
            au.add("medium", "UNVERIFIED_SUMMARY", display, pk, s["date_of_service"],
                   [s["line_id"]], None,
                   "Summary line %s is the only billing evidence for %s and has no verified "
                   "consolidation quote. It was counted; confirm it is not a restatement of "
                   "bills that are missing from the file." % (s["line_id"], display))
    used_sums = verified + (unverified if not has_other else [])

    item = _itemized_view(bills, posts) if (bills or posts) else None
    stmt = _summary_view(stmts) if stmts else None
    summ = _summary_view(used_sums) if used_sums else None

    merged, basis = {}, {}
    for f in LEDGER_FIELDS:
        merged[f], basis[f] = None, ""
        for name, view in (("itemized", item), ("statement", stmt), ("summary", summ)):
            if view is not None and view[f] is not None:
                merged[f], basis[f] = view[f], name
                break

    if item is not None and stmt is not None:
        diffs = [f for f in LEDGER_FIELDS
                 if item[f] is not None and stmt[f] is not None and item[f] != stmt[f]]
        if diffs:
            parts = ["%s %s on the statement vs %s from the lines" % (
                _field_label(f), fmt_money(stmt[f]), fmt_money(item[f])) for f in diffs]
            au.add("high", "TOTAL_MISMATCH", display, pk, "", [s["line_id"] for s in stmts],
                   abs(stmt[diffs[0]] - item[diffs[0]]),
                   "Statement totals for %s do not match the line items: %s."
                   % (display, "; ".join(parts)))
    if summ is not None and (item is not None or stmt is not None):
        ref = {}
        for f in LEDGER_FIELDS:
            ref[f] = item[f] if item is not None and item[f] is not None else (
                stmt[f] if stmt is not None else None)
        compared = [f for f in LEDGER_FIELDS if summ[f] is not None and ref[f] is not None]
        diffs = [f for f in compared if summ[f] != ref[f]]
        ids = [s["line_id"] for s in used_sums]
        if diffs:
            parts = ["%s %s in the summary vs %s on the bills" % (
                _field_label(f), fmt_money(summ[f]), fmt_money(ref[f])) for f in diffs]
            au.add("high", "SUMMARY_MISMATCH", display, pk, "", ids,
                   abs(summ[diffs[0]] - ref[diffs[0]]),
                   "Consolidated summary for %s does not match its bills: %s. The bills are "
                   "counted; the summary is not added." % (display, "; ".join(parts)))
        elif compared:
            checked = all(s["evidence_check"] == "source-text" for s in used_sums)
            au.add("info", "SUMMARY_RECONCILED", display, pk, "", ids, None,
                   "Consolidated summary for %s matches its bills on %s; counted once, not "
                   "added again (summary quote %s)."
                   % (display, ", ".join(_field_label(f) for f in compared),
                      "checked against the source text" if checked
                      else "not checked against source text; verify"))
        else:
            au.add("medium", "SUMMARY_UNCHECKED", display, pk, "", ids, None,
                   "Consolidated summary for %s shares no amount with its bills, so it could "
                   "not be reconciled. It was not added." % display)
    if not bills:
        if stmt is not None:
            au.add("low", "NO_ITEMIZATION", display, pk, "", [s["line_id"] for s in stmts], None,
                   "No itemized charges for %s; totals come from the statement. Request an "
                   "itemized bill (dates, CPT codes) to check duplicates and records." % display)
        elif summ is not None and item is None:
            au.add("medium", "SUMMARY_ONLY", display, pk, "", [s["line_id"] for s in used_sums],
                   None,
                   "The only billing evidence for %s is a consolidated summary; it is counted "
                   "once. Request the underlying itemized bill." % display)

    for s in stmts:
        s["status"] = "primary" if basis["billed"] == "statement" else "cross-check"
    for s in used_sums:
        s["status"] = "primary" if basis["billed"] == "summary" else "cross-check"

    b, pd, adj, wo = merged["billed"], merged["paid"], merged["adjustments"], merged["write_offs"]
    computed = b - pd - adj - (wo or 0) if None not in (b, pd, adj) else None
    stated = merged["balance"]
    balance = stated if stated is not None else computed
    balance_basis = "stated" if stated is not None else ("computed" if computed is not None
                                                         else "unknown")
    if stated is not None and computed is not None and stated != computed:
        line_flagged = any(any(f["code"] == "BALANCE_MATH" and r["line_id"] in f["line_ids"]
                               for f in au.findings) for r in bills)
        if basis["balance"] != "itemized" or not line_flagged:
            diff = abs(stated - computed)
            source_rows = stmts if basis["balance"] == "statement" else (
                used_sums if basis["balance"] == "summary" else bills)
            au.add("high", "BALANCE_MATH", display, pk, "", [r["line_id"] for r in source_rows],
                   diff,
                   "%s: stated balance %s does not equal billed %s - paid %s - adjustments %s%s "
                   "= %s (difference %s)."
                   % (display, fmt_money(stated), fmt_money(b), fmt_money(pd), fmt_money(adj),
                      (" - write-offs %s" % fmt_money(wo)) if wo else "", fmt_money(computed),
                      fmt_money(diff)))
    if b is not None and pd is None:
        au.add("low" if balance is not None else "medium", "PAYMENTS_UNKNOWN", display, pk, "",
               [], None,
               "No payment information for %s. Payments are unknown, not zero; request the "
               "payment ledger or EOBs." % display)
    if balance is not None and balance < 0:
        au.add("info", "CREDIT_BALANCE", display, pk, "", [], None,
               "%s shows a credit balance of %s; kept as stated, not clamped to zero."
               % (display, fmt_money(-balance)))
    return {"fields": merged, "basis": basis, "balance": balance,
            "balance_basis": balance_basis, "balance_computed": computed}


# ---------------------------------------------------------------- outputs

RECON_COLUMNS = [
    "line_id", "record_type", "status", "provider", "account", "date_of_service", "cpt",
    "icd10", "description", "units", "unit_price", "billed", "insurance_paid", "patient_paid",
    "other_paid", "paid", "paid_total", "adjustments", "write_offs", "balance",
    "balance_computed", "lien_asserted", "lien_negotiated", "evidence_check", "flags",
    "source_file", "source_page", "source_line",
]
LEDGER_COLUMNS = [
    "provider", "accounts", "first_date", "last_date", "line_count", "billed",
    "insurance_paid", "patient_paid", "other_paid", "paid", "adjustments", "write_offs",
    "balance", "balance_basis", "balance_computed", "flags",
]


def _csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def to_reconciliation_csv(result):
    rows = []
    for line in result["lines"]:
        row = []
        for c in RECON_COLUMNS:
            v = line[c]
            if c == "units":
                v = fmt_units(v)
            elif c in MONEY_FIELDS or c in ("paid_total", "balance_computed"):
                v = plain_money(v)
            elif c == "flags":
                v = ";".join(v)
            row.append(v)
        rows.append(row)
    return _csv_text(RECON_COLUMNS, rows)


def to_ledger_csv(result):
    rows = []
    for p in result["providers"]:
        row = []
        for c in LEDGER_COLUMNS:
            v = p[c]
            if c in LEDGER_FIELDS or c == "balance_computed":
                v = plain_money(v)
            elif c in ("accounts", "flags"):
                v = ";".join(v)
            row.append(str(v))
        rows.append(row)
    t = result["totals"]
    total_row = []
    for c in LEDGER_COLUMNS:
        if c == "provider":
            total_row.append("TOTAL")
        elif c in LEDGER_FIELDS or c == "balance_computed":
            total_row.append(plain_money(t[c]["amount"]))
        elif c == "line_count":
            total_row.append(str(sum(p["line_count"] for p in result["providers"])))
        else:
            total_row.append("")
    rows.append(total_row)
    return _csv_text(LEDGER_COLUMNS, rows)


def _md(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def _listed(cents):
    return "not listed" if cents is None else fmt_money(cents)


def _total_cell(entry, providers_count):
    if entry["amount"] is not None:
        return fmt_money(entry["amount"]), ""
    if len(entry["missing"]) == providers_count:
        return "not listed", "no provider lists this"
    return ("unknown (%s known)" % fmt_money(entry["known_sum"]),
            "missing for: " + ", ".join(entry["missing"]))


def to_markdown(result, inputs=None):
    r = result
    s = r["settings"]
    out = []
    w = out.append
    w("# Medical bill audit: reconciliation report")
    w("")
    w("> **Draft for attorney review. Not legal advice.** Generated by "
      "`scripts/audit_ledger.py` %s from the line items listed below. Verify every figure "
      "against the source statements before use. Run locally: medical records and bills are "
      "protected health information." % r["version"])
    w("")
    w("- Inputs: %s" % (", ".join("`%s`" % i for i in inputs) if inputs else "(not recorded)"))
    w("- Gap threshold: %d days" % s["gap_days"])
    w("- Date of loss: %s" % (s["date_of_loss"] or "not given"))
    basis_text = {"records": "clinical records", "bill dates": "billed service dates (no clinical "
                  "encounters supplied)", "none": "none available"}[r["encounter_basis"]]
    w("- Encounter dates from: %s (%d dated)" % (basis_text, len(r["encounters"])))
    sev = r["counts"]["by_severity"]
    w("- Findings: %d (high %d, medium %d, low %d, info %d)"
      % (r["counts"]["findings"], sev["high"], sev["medium"], sev["low"], sev["info"]))
    w("")

    n = len(r["providers"])
    w("## Totals (each charge counted once)")
    w("")
    w("| Measure | Amount | Note |")
    w("|---|---:|---|")
    labels = [("billed", "Billed charges"), ("insurance_paid", "Paid by insurance"),
              ("patient_paid", "Paid by patient"), ("other_paid", "Paid by other payers"),
              ("paid", "Total paid"), ("adjustments", "Adjustments"),
              ("write_offs", "Write-offs (listed separately)"),
              ("balance", "Outstanding balance (stated where given)"),
              ("balance_computed", "Balance computed from the figures")]
    for key, label in labels:
        cell, note = _total_cell(r["totals"][key], n)
        w("| %s | %s | %s |" % (label, cell, _md(note)))
    sp = r["specials"]
    w("| Liens asserted (separate, not added) | %s | %s |" % (
        fmt_money(sp["liens_asserted"]) if sp["liens_asserted"] is not None else "none listed",
        "reimbursement claims, not charges"))
    w("")

    w("## Provider ledger")
    w("")
    if not r["providers"]:
        w("No billing lines were supplied.")
    else:
        w("| Provider | Dates billed | Lines | Billed | Insurance | Patient | Other | Adjustments "
          "| Write-offs | Balance | Flags |")
        w("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for p in r["providers"]:
            dates = p["first_date"] if p["first_date"] == p["last_date"] else \
                "%s to %s" % (p["first_date"], p["last_date"])
            bal = fmt_money(p["balance"])
            if p["balance_basis"] == "computed":
                bal += " (computed)"
            if p["balance_computed"] is not None and p["balance_stated"] is not None \
                    and p["balance_computed"] != p["balance_stated"]:
                bal += " (computes to %s)" % fmt_money(p["balance_computed"])
            w("| %s | %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                _md(p["provider"]), dates or "n/a", p["line_count"], fmt_money(p["billed"]),
                fmt_money(p["insurance_paid"]), fmt_money(p["patient_paid"]),
                _listed(p["other_paid"]), fmt_money(p["adjustments"]),
                _listed(p["write_offs"]), bal, ", ".join(p["flags"]) or "none"))
    w("")
    w("`unknown` and `not listed` mean the bills do not state it. Neither is treated as zero.")
    w("")

    w("## Findings")
    w("")
    if not r["findings"]:
        w("No deterministic findings.")
    else:
        w("| ID | Severity | Check | Provider | Date | Lines | Detail |")
        w("|---|---|---|---|---|---|---|")
        for f in r["findings"]:
            w("| %s | %s | %s | %s | %s | %s | %s |" % (
                f["id"], f["severity"], f["code"], _md(f["provider"]) or "all",
                f["date"] or "", ", ".join(f["line_ids"]), _md(f["message"])))
    w("")

    w("## Treatment gaps over %d days" % s["gap_days"])
    w("")
    if not r["gaps"]:
        w("None found in the %s." % basis_text)
    else:
        w("| Scope | Provider | From | To | Days |")
        w("|---|---|---|---|---:|")
        for g in r["gaps"]:
            w("| %s | %s | %s | %s | %d |" % ("all providers" if g["scope"] == "all"
                                               else "one provider",
                                               _md(g["provider"]) or "all", g["from"], g["to"],
                                               g["days"]))
        w("")
        w("An interval in the produced records is not proof that no care occurred.")
    w("")

    w("## Liens and reimbursement claims (not added)")
    w("")
    if not r["liens"]:
        w("None listed.")
    else:
        w("| Lienholder | Asserted | Negotiated | Source |")
        w("|---|---:|---:|---|")
        for l in r["liens"]:
            src = l["source_file"] + (" p. " + l["source_page"] if l["source_page"] else "")
            w("| %s | %s | %s | %s |" % (
                _md(l["lienholder"]), fmt_money(l["asserted"]),
                fmt_money(l["negotiated"]) if l["negotiated"] is not None else "not agreed",
                _md(src)))
        w("")
        w("An asserted amount is a claim, not an agreed payoff, a new charge, or an addition "
          "to provider balances.")
    w("")

    w("## Specials summary (draft for the demand)")
    w("")
    t = r["totals"]
    w("- Past medical specials, billed and counted once: %s" % _total_cell(t["billed"], n)[0])
    w("- Paid to date: %s (insurance %s, patient %s, other %s)" % (
        _total_cell(t["paid"], n)[0], _total_cell(t["insurance_paid"], n)[0],
        _total_cell(t["patient_paid"], n)[0], _total_cell(t["other_paid"], n)[0]))
    w("- Adjustments: %s; write-offs listed separately: %s" % (
        _total_cell(t["adjustments"], n)[0], _total_cell(t["write_offs"], n)[0]))
    w("- Outstanding provider balances: %s" % _total_cell(t["balance"], n)[0])
    if sp["balance_differences"]:
        w("  - Stated balances differ from the arithmetic by %s in total; see BALANCE_MATH."
          % fmt_money(sp["balance_differences"]))
    w("- Asserted liens and reimbursement claims (separate, not added): %s" % (
        fmt_money(sp["liens_asserted"]) if sp["liens_asserted"] is not None else "none listed"))
    w("- Resolve before sending:")
    w("  - Possible duplicate charges: %s" % fmt_money(sp["possible_duplicates"]))
    w("  - Charges without a matching record: %s" % fmt_money(sp["charges_without_records"]))
    w("  - Encounters without a matching bill: %d" % sp["unbilled_encounters"])
    w("  - Providers without payment data: %s" % (
        ", ".join(sp["providers_without_payments"]) or "none"))
    w("- Whether a demand presents billed or paid amounts depends on the jurisdiction's "
      "collateral-source and paid-versus-incurred rules. Verify; this script does not decide it.")
    w("")

    w("## Not checked by this script")
    w("")
    w("Pre-existing conditions and prior injuries, causation statements, inconsistent histories "
      "between providers, providers mentioned in records but missing from the file, coding "
      "validity, and whether charges are reasonable. Those need the narrative review described "
      "in SKILL.md.")
    w("")
    return "\n".join(out)


def load_source_texts(records_dir):
    texts = {}
    for root, dirs, files in os.walk(records_dir):
        dirs.sort()
        for name in sorted(files):
            if not name.lower().endswith((".txt", ".md")):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, records_dir).replace(os.sep, "/")
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            texts.setdefault(rel, text)
            texts.setdefault(name, text)
    return texts


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Reconcile medical bill line items and flag duplicates, math errors, gaps "
                    "and unsupported charges. Draft for attorney review; not legal advice.")
    ap.add_argument("inputs", nargs="+", help="CSV or JSON line-item files (combined)")
    ap.add_argument("-o", "--out-dir", default="audit-output", help="output folder "
                    "(default: ./audit-output)")
    ap.add_argument("--gap-days", type=int, default=30,
                    help="flag treatment gaps longer than this many days (default 30)")
    ap.add_argument("--date-of-loss", help="YYYY-MM-DD; enables delay and pre-loss checks")
    ap.add_argument("--records-dir", help="folder of .txt/.md record text used to verify "
                    "summary quotes")
    ap.add_argument("--format", choices=["csv", "json"], help="force input format")
    args = ap.parse_args(argv)

    rows = []
    for path in args.inputs:
        rows.extend(read_input(path, args.format))
    texts = load_source_texts(args.records_dir) if args.records_dir else None
    result = audit(rows, gap_days=args.gap_days, date_of_loss=args.date_of_loss,
                   source_texts=texts)
    os.makedirs(args.out_dir, exist_ok=True)
    names = [os.path.basename(p) for p in args.inputs]
    outputs = {
        "reconciliation.csv": to_reconciliation_csv(result),
        "provider_ledger.csv": to_ledger_csv(result),
        "audit_result.json": json.dumps(result, indent=2) + "\n",
        "audit_report.md": to_markdown(result, names),
    }
    for name, text in outputs.items():
        with open(os.path.join(args.out_dir, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    sev = result["counts"]["by_severity"]
    print("Wrote %d files to %s: %d lines, %d findings (%d high, %d medium)."
          % (len(outputs), args.out_dir, result["counts"]["lines"], result["counts"]["findings"],
             sev["high"], sev["medium"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
