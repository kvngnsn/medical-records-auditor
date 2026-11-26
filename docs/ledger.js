/*
 * ledger.js - browser / Node port of scripts/audit_ledger.py (v1.0.0).
 *
 * Same inputs, same checks, same JSON result (money in integer cents) and
 * the same CSV outputs. tests/ledger.test.mjs compares this file against
 * tests/golden/*.json, which the Python script produces. Change both files
 * together and regenerate the goldens with `python3 tests/make_golden.py`.
 *
 * No dependencies, no network. Draft for attorney review; not legal advice.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.MedLedger = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var VERSION = '1.0.0';

  var MONEY_FIELDS = ['unit_price', 'billed', 'insurance_paid', 'patient_paid', 'other_paid', 'paid',
    'adjustments', 'write_offs', 'balance', 'lien_asserted', 'lien_negotiated'];
  var LEDGER_FIELDS = ['billed', 'insurance_paid', 'patient_paid', 'other_paid', 'paid',
    'adjustments', 'write_offs', 'balance'];

  var HEADER_ALIASES = {
    id: 'line_id', line: 'line_id', line_no: 'line_id', row_id: 'line_id',
    type: 'record_type', recordtype: 'record_type', kind: 'record_type',
    provider_name: 'provider', facility: 'provider', payee: 'provider', lienholder: 'provider',
    account_number: 'account', account_no: 'account', acct: 'account',
    dos: 'date_of_service', date: 'date_of_service', service_date: 'date_of_service',
    visit_date: 'date_of_service',
    cpt_code: 'cpt', cpt_codes: 'cpt', hcpcs: 'cpt', code: 'cpt', procedure_code: 'cpt',
    icd: 'icd10', icd_10: 'icd10', icd10_code: 'icd10', icd10_codes: 'icd10',
    diagnosis_codes: 'icd10', dx: 'icd10',
    service: 'description', treatment: 'description', desc: 'description',
    qty: 'units', quantity: 'units',
    rate: 'unit_price', price: 'unit_price',
    amount: 'billed', charge: 'billed', charges: 'billed', billed_amount: 'billed',
    gross_charges: 'billed', bill_amount: 'billed',
    insurance_paid_amount: 'insurance_paid', insurance_payment: 'insurance_paid',
    ins_paid: 'insurance_paid',
    patient_paid_amount: 'patient_paid', patient_payment: 'patient_paid', pt_paid: 'patient_paid',
    other_paid_amount: 'other_paid', other_payment: 'other_paid',
    paid_amount: 'paid', total_paid: 'paid', payments: 'paid',
    adjustment: 'adjustments', insurance_adjustment: 'adjustments',
    contractual_adjustment: 'adjustments',
    write_off: 'write_offs', writeoff: 'write_offs', writeoffs: 'write_offs',
    balance_due: 'balance', outstanding: 'balance', outstanding_balance: 'balance',
    asserted_amount: 'lien_asserted', negotiated_amount: 'lien_negotiated',
    account_summary_evidence: 'summary_evidence', evidence: 'summary_evidence',
    file: 'source_file', source: 'source_file', page: 'source_page',
    source_line_no: 'source_line'
  };

  var TYPE_ALIASES = {
    '': 'BILL', BILL: 'BILL', BILLS: 'BILL', MEDICAL_BILL: 'BILL', CHARGE: 'BILL',
    PAYMENT: 'PAYMENT', PAYMENTS: 'PAYMENT', ADJUSTMENT: 'PAYMENT', CREDIT: 'PAYMENT',
    STATEMENT_TOTAL: 'STATEMENT_TOTAL', TOTAL: 'STATEMENT_TOTAL', STATEMENT: 'STATEMENT_TOTAL',
    BILL_SUMMARY: 'BILL_SUMMARY',
    RECORD: 'RECORD', RECORDS: 'RECORD', ENCOUNTER: 'RECORD', IMAGING: 'RECORD',
    OPERATIVE: 'RECORD', DISCHARGE: 'RECORD', AMBULANCE: 'RECORD',
    LIEN: 'LIEN'
  };

  var BILLING_TYPES = ['BILL', 'PAYMENT', 'STATEMENT_TOTAL', 'BILL_SUMMARY'];
  var SUMMARY_TYPES = ['STATEMENT_TOTAL', 'BILL_SUMMARY'];
  var SEVERITY_RANK = { high: 0, medium: 1, low: 2, info: 3 };
  var SEVERITIES = ['high', 'medium', 'low', 'info'];

  function has(arr, v) { return arr.indexOf(v) !== -1; }
  function own(obj, k) { return Object.prototype.hasOwnProperty.call(obj, k); }
  function cmp(a, b) { return a < b ? -1 : a > b ? 1 : 0; }

  // ------------------------------------------------------------ parsing

  function normalizeHeader(header) {
    var h = header == null ? '' : String(header);
    h = h.replace(/﻿/g, '').trim();
    h = h.replace(/([a-z0-9])([A-Z])/g, '$1_$2');
    h = h.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '').toLowerCase();
    return own(HEADER_ALIASES, h) ? HEADER_ALIASES[h] : h;
  }

  function cellText(value) {
    if (value === null || value === undefined || typeof value === 'boolean') return '';
    if (Array.isArray(value)) {
      return value.map(cellText).filter(function (v) { return v !== ''; }).join('; ');
    }
    if (typeof value === 'object') return '';
    return String(value);
  }

  function rowsFromRecords(records) {
    var rows = [];
    records.forEach(function (rec) {
      if (!rec || typeof rec !== 'object' || Array.isArray(rec)) return;
      var row = {};
      Object.keys(rec).forEach(function (key) {
        var k = normalizeHeader(key);
        var v = cellText(rec[key]).trim();
        if (!own(row, k) || row[k] === '') row[k] = v;
      });
      if (Object.keys(row).some(function (k) { return row[k] !== ''; })) rows.push(row);
    });
    return rows;
  }

  // RFC 4180 reader that matches Python's csv module for ordinary files.
  function parseCSV(text) {
    var rows = [], row = [], field = '', i = 0, n = text.length;
    var inQuotes = false, fieldStarted = false;
    while (i < n) {
      var c = text[i];
      if (inQuotes) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
          inQuotes = false; i++; continue;
        }
        field += c; i++; continue;
      }
      if (c === '"' && !fieldStarted) { inQuotes = true; fieldStarted = true; i++; continue; }
      if (c === ',') { row.push(field); field = ''; fieldStarted = false; i++; continue; }
      if (c === '\r' || c === '\n') {
        row.push(field); rows.push(row); row = []; field = ''; fieldStarted = false;
        if (c === '\r' && text[i + 1] === '\n') i++;
        i++; continue;
      }
      field += c; fieldStarted = true; i++;
    }
    if (fieldStarted || field !== '' || row.length) { row.push(field); rows.push(row); }
    return rows;
  }

  function rowsFromCSVText(text) {
    text = String(text).replace(/^﻿+/, '');
    var table = parseCSV(text);
    if (!table.length) return [];
    var headers = table[0].map(normalizeHeader);
    var rows = [];
    for (var r = 1; r < table.length; r++) {
      var raw = table[r], row = {};
      for (var i = 0; i < headers.length; i++) {
        var h = headers[i];
        if (!h) continue;
        var v = i < raw.length ? raw[i].trim() : '';
        if (!own(row, h) || row[h] === '') row[h] = v;
      }
      if (Object.keys(row).some(function (k) { return row[k] !== ''; })) rows.push(row);
    }
    return rows;
  }

  function rowsFromJSONText(text) {
    var data = JSON.parse(text);
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      var keys = ['line_items', 'lineItems', 'rows', 'records'];
      for (var i = 0; i < keys.length; i++) {
        if (Array.isArray(data[keys[i]])) { data = data[keys[i]]; break; }
      }
    }
    if (!Array.isArray(data)) throw new Error('JSON input must be a list of line items or {"line_items": [...]}');
    return rowsFromRecords(data);
  }

  function parseMoney(value) {
    var s = value == null ? '' : String(value).trim();
    if (s === '') return [null, true];
    var neg = false;
    if (s.charAt(0) === '(' && s.charAt(s.length - 1) === ')') { neg = true; s = s.slice(1, -1).trim(); }
    s = s.replace(/\$/g, '').replace(/,/g, '').replace(/ /g, '');
    if (s.charAt(0) === '-') { neg = !neg; s = s.slice(1); }
    else if (s.charAt(0) === '+') { s = s.slice(1); }
    var m = /^([0-9]*)(?:\.([0-9]*))?$/.exec(s);
    if (!m || (m[1] === '' && !m[2])) return [null, false];
    var whole = parseInt(m[1] || '0', 10);
    var frac = ((m[2] || '') + '000').slice(0, 3);
    var cents = whole * 100 + parseInt(frac.slice(0, 2), 10);
    if (parseInt(frac.charAt(2), 10) >= 5) cents += 1;
    return [(neg && cents) ? -cents : cents, true];
  }

  function daysInMonth(y, m) {
    if (m === 2) return (y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0)) ? 29 : 28;
    return [4, 6, 9, 11].indexOf(m) !== -1 ? 30 : 31;
  }
  function pad(n, w) { var s = String(n); while (s.length < w) s = '0' + s; return s; }

  function parseDate(value) {
    var s = value == null ? '' : String(value).trim();
    if (s === '') return [null, true];
    var y, mo, d;
    var m = /^([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})(?:[T ].*)?$/.exec(s);
    if (m) { y = +m[1]; mo = +m[2]; d = +m[3]; }
    else {
      m = /^([0-9]{1,2})[-/]([0-9]{1,2})[-/]([0-9]{4})$/.exec(s);
      if (!m) return [null, false];
      mo = +m[1]; d = +m[2]; y = +m[3];
    }
    if (y < 1 || mo < 1 || mo > 12 || d < 1 || d > daysInMonth(y, mo)) return [null, false];
    return [pad(y, 4) + '-' + pad(mo, 2) + '-' + pad(d, 2), true];
  }

  function dayNumber(iso) {
    var dt = new Date(0);
    dt.setUTCFullYear(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
    dt.setUTCHours(0, 0, 0, 0);
    return Math.round(dt.getTime() / 86400000);
  }

  function groupThousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }

  function fmtMoney(cents) {
    if (cents === null || cents === undefined) return 'unknown';
    var sign = cents < 0 ? '-' : '';
    var c = Math.abs(cents);
    return sign + '$' + groupThousands(Math.floor(c / 100)) + '.' + pad(c % 100, 2);
  }

  function plainMoney(cents) {
    if (cents === null || cents === undefined) return '';
    var sign = cents < 0 ? '-' : '';
    var c = Math.abs(cents);
    return sign + Math.floor(c / 100) + '.' + pad(c % 100, 2);
  }

  function fmtUnits(h) {
    if (h === null || h === undefined) return '';
    if (h % 100 === 0) return String(Math.trunc(h / 100));
    return plainMoney(h).replace(/0+$/, '');
  }

  function sumKnown(values) {
    if (!values.length || values.some(function (v) { return v === null; })) return null;
    return values.reduce(function (s, v) { return s + v; }, 0);
  }

  function sumPresent(values) {
    var present = values.filter(function (v) { return v !== null; });
    return present.length ? present.reduce(function (s, v) { return s + v; }, 0) : null;
  }

  // -------------------------------------------------- provider identity

  function providerKey(name) {
    // Keeps hospital / physician / facility qualifiers: separate accounts.
    return String(name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  }

  var TITLE_PREFIX = /^(dr\.?|mr\.?|ms\.?|mrs\.?|prof\.?)\s+/i;
  var CREDENTIAL_SUFFIX = /\s+(md|do|dc|np|pa-c|pa|rn|lpn|phd|dpt|dds|dmd|crna|pac|mph)\.?$/i;
  var FACILITY_SUFFIX = /\s+(ed|er|ent|emergency (department|dept|room)|dept|department|clinic|medical center|med ctr|hospital|center)$/i;

  function normalizeProviderName(raw) {
    if (!raw) return '';
    var s = String(raw).trim();
    s = s.replace(/[.,;]/g, ' ');
    s = s.replace(TITLE_PREFIX, '');
    s = s.replace(CREDENTIAL_SUFFIX, '');
    s = s.replace(FACILITY_SUFFIX, '');
    return s.toLowerCase().replace(/\s+/g, ' ').trim();
  }

  function providerNamesMatch(a, b) {
    var na = normalizeProviderName(a), nb = normalizeProviderName(b);
    if (!na || !nb) return false;
    if (na === nb) return true;
    var at = na.split(' '), bt = nb.split(' ');
    var shorter = at.length <= bt.length ? at : bt;
    var longer = at.length <= bt.length ? bt : at;
    if (shorter.every(function (t) { return has(longer, t); })) return true;
    return (at.length === 1 || bt.length === 1) && at[at.length - 1] === bt[bt.length - 1];
  }

  function normWs(s) { return String(s || '').toLowerCase().replace(/\s+/g, ' ').trim(); }

  function summaryEvidenceOk(evidence) {
    var q = normWs(evidence);
    return !!q && /\b(consolidated|reconciles?|summarizes?)\b/.test(q)
      && /\b(provider accounts?|underlying bills?|existing (?:bills?|charges)|bills)\b/.test(q);
  }

  // -------------------------------------------------------------- audit

  function Ctx(gapDays, dol, sourceTexts) {
    this.gapDays = gapDays; this.dol = dol; this.sourceTexts = sourceTexts;
    this.findings = []; this.lines = []; this.byId = {}; this.cache = {};
  }
  Ctx.prototype.add = function (severity, code, provider, pkey, date, lineIds, amount, message) {
    this.findings.push({
      id: '', severity: severity, code: code, provider: provider || '', provider_key: pkey || '',
      date: date || '', line_ids: (lineIds || []).slice(), amount: amount === undefined ? null : amount,
      message: message
    });
  };
  Ctx.prototype.match = function (a, b) {
    var k = JSON.stringify([a, b]);
    if (!own(this.cache, k)) this.cache[k] = providerNamesMatch(a, b);
    return this.cache[k];
  };

  function lineFromRow(raw, index, usedIds, cx) {
    function cell(k) { return own(raw, k) && raw[k] != null ? String(raw[k]).trim() : ''; }
    var lid = cell('line_id') || 'R' + pad(index + 1, 3);
    var base = lid, n = 1;
    while (own(usedIds, lid)) { n++; lid = base + '#' + n; }
    usedIds[lid] = true;

    var rawType = cell('record_type').toUpperCase().replace(/[\s-]+/g, '_');
    var rtype = own(TYPE_ALIASES, rawType) ? TYPE_ALIASES[rawType] : null;
    var provider = cell('provider');
    var line = {
      line_id: lid, record_type: rtype || rawType, status: '', provider: provider,
      provider_key: providerKey(provider), account: cell('account'), date_of_service: '',
      cpt: cell('cpt').toUpperCase(),
      icd10: cell('icd10').split(/[;,|\s]+/).filter(Boolean).map(function (t) { return t.toUpperCase(); }).join('; '),
      description: cell('description').replace(/\s+/g, ' '),
      units: null
    };
    MONEY_FIELDS.forEach(function (f) { line[f] = null; });
    line.paid_total = null; line.balance_computed = null;
    line.summary_evidence = cell('summary_evidence'); line.evidence_check = '';
    line.source_file = cell('source_file'); line.source_page = cell('source_page');
    line.source_line = cell('source_line'); line.flags = [];

    if (rtype === null) {
      line.status = 'ignored';
      cx.add('medium', 'INVALID_TYPE', provider, line.provider_key, '', [lid], null,
        'Line ' + lid + ' has unknown record_type "' + cell('record_type') + '"; it was ignored. ' +
        'Use BILL, PAYMENT, STATEMENT_TOTAL, BILL_SUMMARY, RECORD or LIEN.');
    }
    var u = parseMoney(cell('units'));
    if (!u[1]) {
      cx.add('medium', 'INVALID_AMOUNT', provider, line.provider_key, '', [lid], null,
        'Line ' + lid + ': units "' + cell('units') + '" is not a number; treated as unknown.');
    }
    line.units = u[0];
    MONEY_FIELDS.forEach(function (f) {
      var m = parseMoney(cell(f));
      if (!m[1]) {
        cx.add('medium', 'INVALID_AMOUNT', provider, line.provider_key, '', [lid], null,
          'Line ' + lid + ': ' + f + ' "' + cell(f) + '" is not an amount; treated as unknown, not zero.');
      }
      line[f] = m[0];
    });
    var d = parseDate(cell('date_of_service'));
    if (!d[1]) {
      cx.add('medium', 'INVALID_DATE', provider, line.provider_key, '', [lid], null,
        'Line ' + lid + ': date "' + cell('date_of_service') + '" is not a valid date (use YYYY-MM-DD).');
    }
    line.date_of_service = d[0] || '';
    if (!provider && rtype !== null) {
      cx.add('medium', 'MISSING_PROVIDER', '', '', line.date_of_service, [lid], null,
        'Line ' + lid + ' has no provider name.');
    }
    return line;
  }

  function rowPaid(line) {
    if (line.paid !== null) return line.paid;
    var ins = line.insurance_paid, pt = line.patient_paid, oth = line.other_paid;
    if (has(SUMMARY_TYPES, line.record_type)) {
      if (ins !== null && pt !== null) return ins + pt + (oth || 0);
      return null;
    }
    if (ins === null && pt === null && oth === null) return null;
    return (ins || 0) + (pt || 0) + (oth || 0);
  }

  function hasMoney(line) { return LEDGER_FIELDS.some(function (f) { return line[f] !== null; }); }

  function summaryView(rows) {
    var view = {};
    LEDGER_FIELDS.forEach(function (f) {
      var key = f === 'paid' ? 'paid_total' : f;
      view[f] = sumKnown(rows.map(function (r) { return r[key]; }));
    });
    return view;
  }

  function itemizedView(bills, posts) {
    var all = bills.concat(posts);
    var view = { billed: bills.length ? sumKnown(bills.map(function (b) { return b.billed; })) : null };
    ['insurance_paid', 'patient_paid', 'other_paid', 'adjustments', 'write_offs'].forEach(function (f) {
      view[f] = sumPresent(all.map(function (r) { return r[f]; }));
    });
    view.paid = sumPresent(all.map(function (r) { return r.paid_total; }));
    view.balance = bills.length ? sumKnown(bills.map(function (b) { return b.balance; })) : null;
    return view;
  }

  function fieldLabel(f) { return f.replace(/_/g, ' '); }
  function ids(rows) { return rows.map(function (r) { return r.line_id; }); }

  function reconcileGroup(cx, display, pk, rows) {
    var bills = rows.filter(function (r) { return r.record_type === 'BILL' || r.status === 'record-amount'; });
    var posts = rows.filter(function (r) { return r.record_type === 'PAYMENT'; });
    var stmts = rows.filter(function (r) { return r.record_type === 'STATEMENT_TOTAL'; });
    var sums = rows.filter(function (r) { return r.record_type === 'BILL_SUMMARY'; });
    var verified = sums.filter(function (s) { return s.evidence_check === 'keywords-only' || s.evidence_check === 'source-text'; });
    var unverified = sums.filter(function (s) { return verified.indexOf(s) === -1; });
    var hasOther = !!(bills.length || posts.length || stmts.length || verified.length);
    unverified.forEach(function (s) {
      if (hasOther) {
        s.status = 'excluded';
        cx.add('high', 'UNVERIFIED_SUMMARY', display, pk, s.date_of_service, [s.line_id], null,
          'Summary line ' + s.line_id + ' for ' + display + ' has no verified consolidation quote, so it was not ' +
          'reconciled and not added. Confirm whether it restates these bills (leave it ' +
          'out) or is a separate account (re-type it as STATEMENT_TOTAL or BILL).');
      } else {
        cx.add('medium', 'UNVERIFIED_SUMMARY', display, pk, s.date_of_service, [s.line_id], null,
          'Summary line ' + s.line_id + ' is the only billing evidence for ' + display + ' and has no verified ' +
          'consolidation quote. It was counted; confirm it is not a restatement of ' +
          'bills that are missing from the file.');
      }
    });
    var usedSums = verified.concat(hasOther ? [] : unverified);

    var item = (bills.length || posts.length) ? itemizedView(bills, posts) : null;
    var stmt = stmts.length ? summaryView(stmts) : null;
    var summ = usedSums.length ? summaryView(usedSums) : null;

    var merged = {}, basis = {};
    var views = [['itemized', item], ['statement', stmt], ['summary', summ]];
    LEDGER_FIELDS.forEach(function (f) {
      merged[f] = null; basis[f] = '';
      for (var i = 0; i < views.length; i++) {
        var v = views[i][1];
        if (v !== null && v[f] !== null) { merged[f] = v[f]; basis[f] = views[i][0]; break; }
      }
    });

    var diffs, parts;
    if (item !== null && stmt !== null) {
      diffs = LEDGER_FIELDS.filter(function (f) { return item[f] !== null && stmt[f] !== null && item[f] !== stmt[f]; });
      if (diffs.length) {
        parts = diffs.map(function (f) {
          return fieldLabel(f) + ' ' + fmtMoney(stmt[f]) + ' on the statement vs ' + fmtMoney(item[f]) + ' from the lines';
        });
        cx.add('high', 'TOTAL_MISMATCH', display, pk, '', ids(stmts), Math.abs(stmt[diffs[0]] - item[diffs[0]]),
          'Statement totals for ' + display + ' do not match the line items: ' + parts.join('; ') + '.');
      }
    }
    if (summ !== null && (item !== null || stmt !== null)) {
      var ref = {};
      LEDGER_FIELDS.forEach(function (f) {
        ref[f] = (item !== null && item[f] !== null) ? item[f] : (stmt !== null ? stmt[f] : null);
      });
      var compared = LEDGER_FIELDS.filter(function (f) { return summ[f] !== null && ref[f] !== null; });
      diffs = compared.filter(function (f) { return summ[f] !== ref[f]; });
      var sumIds = ids(usedSums);
      if (diffs.length) {
        parts = diffs.map(function (f) {
          return fieldLabel(f) + ' ' + fmtMoney(summ[f]) + ' in the summary vs ' + fmtMoney(ref[f]) + ' on the bills';
        });
        cx.add('high', 'SUMMARY_MISMATCH', display, pk, '', sumIds, Math.abs(summ[diffs[0]] - ref[diffs[0]]),
          'Consolidated summary for ' + display + ' does not match its bills: ' + parts.join('; ') +
          '. The bills are counted; the summary is not added.');
      } else if (compared.length) {
        var checked = usedSums.every(function (s) { return s.evidence_check === 'source-text'; });
        cx.add('info', 'SUMMARY_RECONCILED', display, pk, '', sumIds, null,
          'Consolidated summary for ' + display + ' matches its bills on ' + compared.map(fieldLabel).join(', ') +
          '; counted once, not added again (summary quote ' +
          (checked ? 'checked against the source text' : 'not checked against source text; verify') + ').');
      } else {
        cx.add('medium', 'SUMMARY_UNCHECKED', display, pk, '', sumIds, null,
          'Consolidated summary for ' + display + ' shares no amount with its bills, so it could ' +
          'not be reconciled. It was not added.');
      }
    }
    if (!bills.length) {
      if (stmt !== null) {
        cx.add('low', 'NO_ITEMIZATION', display, pk, '', ids(stmts), null,
          'No itemized charges for ' + display + '; totals come from the statement. Request an ' +
          'itemized bill (dates, CPT codes) to check duplicates and records.');
      } else if (summ !== null && item === null) {
        cx.add('medium', 'SUMMARY_ONLY', display, pk, '', ids(usedSums), null,
          'The only billing evidence for ' + display + ' is a consolidated summary; it is counted ' +
          'once. Request the underlying itemized bill.');
      }
    }
    stmts.forEach(function (s) { s.status = basis.billed === 'statement' ? 'primary' : 'cross-check'; });
    usedSums.forEach(function (s) { s.status = basis.billed === 'summary' ? 'primary' : 'cross-check'; });

    var b = merged.billed, pd = merged.paid, adj = merged.adjustments, wo = merged.write_offs;
    var computed = (b !== null && pd !== null && adj !== null) ? b - pd - adj - (wo || 0) : null;
    var stated = merged.balance;
    var balance = stated !== null ? stated : computed;
    var balanceBasis = stated !== null ? 'stated' : (computed !== null ? 'computed' : 'unknown');
    if (stated !== null && computed !== null && stated !== computed) {
      var lineFlagged = bills.some(function (r) {
        return cx.findings.some(function (f) { return f.code === 'BALANCE_MATH' && f.line_ids.indexOf(r.line_id) !== -1; });
      });
      if (basis.balance !== 'itemized' || !lineFlagged) {
        var diff = Math.abs(stated - computed);
        var sourceRows = basis.balance === 'statement' ? stmts : (basis.balance === 'summary' ? usedSums : bills);
        cx.add('high', 'BALANCE_MATH', display, pk, '', ids(sourceRows), diff,
          display + ': stated balance ' + fmtMoney(stated) + ' does not equal billed ' + fmtMoney(b) +
          ' - paid ' + fmtMoney(pd) + ' - adjustments ' + fmtMoney(adj) +
          (wo ? ' - write-offs ' + fmtMoney(wo) : '') + ' = ' + fmtMoney(computed) +
          ' (difference ' + fmtMoney(diff) + ').');
      }
    }
    if (b !== null && pd === null) {
      cx.add(balance !== null ? 'low' : 'medium', 'PAYMENTS_UNKNOWN', display, pk, '', [], null,
        'No payment information for ' + display + '. Payments are unknown, not zero; request the ' +
        'payment ledger or EOBs.');
    }
    if (balance !== null && balance < 0) {
      cx.add('info', 'CREDIT_BALANCE', display, pk, '', [], null,
        display + ' shows a credit balance of ' + fmtMoney(-balance) + '; kept as stated, not clamped to zero.');
    }
    return { fields: merged, basis: basis, balance: balance, balance_basis: balanceBasis, balance_computed: computed };
  }

  function groupBy(items, keyFn) {
    var order = [], map = {};
    items.forEach(function (it) {
      var k = keyFn(it);
      if (!own(map, k)) { order.push(k); map[k] = []; }
      map[k].push(it);
    });
    return { order: order, map: map };
  }

  function audit(rawRows, options) {
    options = options || {};
    var gapDays = options.gapDays === undefined || options.gapDays === null ? 30 : parseInt(options.gapDays, 10);
    var dp = parseDate(options.dateOfLoss);
    if (!dp[1]) throw new Error('date_of_loss must be YYYY-MM-DD');
    var dol = dp[0];
    var sourceTexts = options.sourceTexts || null;
    var cx = new Ctx(gapDays, dol, sourceTexts);

    var usedIds = {};
    rawRows.forEach(function (raw, i) {
      var line = lineFromRow(raw, i, usedIds, cx);
      cx.lines.push(line);
      cx.byId[line.line_id] = line;
    });
    var lines = cx.lines;
    lines.forEach(function (l) { l.paid_total = rowPaid(l); });

    lines.forEach(function (line) {
      if (line.record_type !== 'BILL_SUMMARY' || line.status) return;
      var ev = line.summary_evidence;
      if (!summaryEvidenceOk(ev)) { line.evidence_check = 'failed'; return; }
      var text = null;
      if (sourceTexts && line.source_file) {
        if (own(sourceTexts, line.source_file)) text = sourceTexts[line.source_file];
        else {
          var baseName = line.source_file.replace(/\\/g, '/').split('/').pop();
          if (own(sourceTexts, baseName)) text = sourceTexts[baseName];
        }
      }
      if (text === null) line.evidence_check = 'keywords-only';
      else if (normWs(text).indexOf(normWs(ev)) !== -1) line.evidence_check = 'source-text';
      else line.evidence_check = 'failed';
    });

    var seen = {};
    lines.forEach(function (line) {
      var t = line.record_type;
      if (line.status || t === 'LIEN') return;
      var required;
      if (t === 'BILL' || t === 'PAYMENT') required = [line.source_file, line.source_page, line.source_line];
      else if (has(SUMMARY_TYPES, t)) required = [line.source_file, line.source_page];
      else required = [line.source_file, line.source_page, line.date_of_service];
      if (!required.every(Boolean)) return;
      var key = JSON.stringify([t, line.provider_key, line.account.toLowerCase(), line.date_of_service,
        line.cpt, line.description.toLowerCase(), line.units]
        .concat(MONEY_FIELDS.map(function (f) { return line[f]; }))
        .concat([line.source_file, line.source_page, line.source_line]));
      if (own(seen, key)) {
        var first = seen[key];
        line.status = 'repeated-extraction';
        cx.add('info', 'REPEATED_EXTRACTION', line.provider, line.provider_key, line.date_of_service,
          [line.line_id, first], null,
          'Line ' + line.line_id + ' repeats line ' + first + ' (same source file, page and line); counted once.');
      } else {
        seen[key] = line.line_id;
      }
    });

    lines.forEach(function (line) {
      if (line.status) return;
      var t = line.record_type, lid = line.line_id, p = line.provider, pk = line.provider_key;
      if (t === 'BILL') {
        if (line.billed === null) {
          cx.add('medium', 'MISSING_AMOUNT', p, pk, line.date_of_service, [lid], null,
            'Line ' + lid + ' has no billed amount. Unknown is not zero: totals for this ' +
            'provider stay unknown unless a statement total supplies them.');
        }
        if (!line.date_of_service) {
          cx.add('low', 'MISSING_DOS', p, pk, '', [lid], null,
            'Line ' + lid + ' has no date of service. Use the service date only, never ' +
            'the accident, statement or report date.');
        }
        if (line.unit_price !== null && line.billed !== null) {
          var units = line.units === null ? 100 : line.units;
          var prod = units * line.unit_price;
          var expected = Math.floor((Math.abs(prod) + 50) / 100) * (prod >= 0 ? 1 : -1);
          if (expected !== line.billed) {
            cx.add('high', 'LINE_MATH', p, pk, line.date_of_service, [lid], Math.abs(expected - line.billed),
              'Line ' + lid + ': ' + fmtUnits(units) + ' units x ' + fmtMoney(line.unit_price) + ' = ' +
              fmtMoney(expected) + ', but the line bills ' + fmtMoney(line.billed) + ' (difference ' +
              fmtMoney(Math.abs(expected - line.billed)) + ').');
          }
        }
      }
      if (t === 'PAYMENT' && line.billed !== null) {
        cx.add('medium', 'PAYMENT_WITH_CHARGE', p, pk, line.date_of_service, [lid], null,
          'Payment line ' + lid + ' also carries a billed amount; the charge was ignored. ' +
          'Put charges on BILL lines.');
        line.billed = null;
      }
      if (t === 'RECORD' && !line.date_of_service) {
        cx.add('low', 'UNDATED_ENCOUNTER', p, pk, '', [lid], null,
          'Encounter ' + lid + ' has no visit date, so it cannot be placed in the chronology. ' +
          'A report or signature date is not a visit date.');
      }
      if (t === 'LIEN' && line.lien_asserted === null) {
        cx.add('low', 'LIEN_AMOUNT_MISSING', p, pk, '', [lid], null, 'Lien line ' + lid + ' has no asserted amount.');
      }
      if (has(BILLING_TYPES, t) || t === 'RECORD') {
        var paid = line.paid, ins = line.insurance_paid, pt = line.patient_paid, oth = line.other_paid;
        if (paid !== null) {
          var comparable = has(SUMMARY_TYPES, t) ? (ins !== null && pt !== null) : (ins !== null || pt !== null || oth !== null);
          if (comparable) {
            var partsSum = (ins || 0) + (pt || 0) + (oth || 0);
            if (partsSum !== paid) {
              cx.add('high', 'PAYMENT_MATH', p, pk, line.date_of_service, [lid], Math.abs(partsSum - paid),
                'Line ' + lid + ': total paid ' + fmtMoney(paid) + ' does not equal insurance ' + fmtMoney(ins || 0) +
                ' + patient ' + fmtMoney(pt || 0) + ' + other ' + fmtMoney(oth || 0) + ' = ' + fmtMoney(partsSum) +
                '. Check for another payer.');
            }
          }
        }
      }
      if (t === 'BILL' || t === 'RECORD') {
        var b = line.billed, pd = line.paid_total, adj = line.adjustments;
        if (b !== null && pd !== null && adj !== null) {
          line.balance_computed = b - pd - adj - (line.write_offs || 0);
          if (line.balance !== null && line.balance !== line.balance_computed) {
            var diff = Math.abs(line.balance - line.balance_computed);
            cx.add('high', 'BALANCE_MATH', p, pk, line.date_of_service, [lid], diff,
              'Line ' + lid + ': stated balance ' + fmtMoney(line.balance) + ' does not equal billed - paid - adjustments' +
              ' - write-offs = ' + fmtMoney(line.balance_computed) + ' (difference ' + fmtMoney(diff) + ').');
          }
        }
      }
    });

    var active = lines.filter(function (l) { return !l.status; });
    var billingKeys = {};
    active.forEach(function (l) { if (has(BILLING_TYPES, l.record_type)) billingKeys[l.provider_key] = true; });
    var only = groupBy([], String), ignored = groupBy([], String);
    var onlyRows = [], ignoredRows = [];
    active.forEach(function (line) {
      if (line.record_type !== 'RECORD') return;
      if (hasMoney(line) && !own(billingKeys, line.provider_key)) {
        line.status = 'record-amount'; onlyRows.push(line);
      } else {
        line.status = 'encounter';
        if (hasMoney(line)) ignoredRows.push(line);
      }
    });
    only = groupBy(onlyRows, function (l) { return l.provider_key; });
    ignored = groupBy(ignoredRows, function (l) { return l.provider_key; });
    only.order.forEach(function (pk) {
      var rows = only.map[pk];
      cx.add('medium', 'RECORD_AMOUNT_ONLY', rows[0].provider, pk, '', ids(rows), null,
        'The only billing evidence for ' + rows[0].provider + ' is an amount in a clinical record; it was ' +
        'counted. Request the itemized bill.');
    });
    ignored.order.forEach(function (pk) {
      var rows = ignored.map[pk];
      cx.add('info', 'RECORD_AMOUNT_IGNORED', rows[0].provider, pk, '', ids(rows), null,
        'Amounts in clinical records for ' + rows[0].provider + ' were not added; that provider\'s bills are ' +
        'counted instead (a visit and its bill are not two charges).');
    });

    var moneyRows = active.filter(function (l) { return has(BILLING_TYPES, l.record_type) || l.status === 'record-amount'; });
    lines.forEach(function (line) {
      if (!line.status && (line.record_type === 'BILL' || line.record_type === 'PAYMENT')) line.status = 'counted';
      else if (!line.status && line.record_type === 'LIEN') line.status = 'lien-not-added';
    });

    var byProvider = groupBy(moneyRows, function (l) { return l.provider_key; });
    var providers = [];
    byProvider.order.forEach(function (pk) {
      var rows = byProvider.map[pk];
      var display = rows[0].provider || '(unknown provider)';
      var accounts = rows.map(function (r) { return r.account.toLowerCase(); });
      var groups;
      if (accounts.every(Boolean)) {
        groups = groupBy(rows, function (r) { return r.account.toLowerCase(); });
      } else {
        groups = { order: [''], map: { '': rows } };
        if (accounts.some(Boolean)) {
          cx.add('info', 'MIXED_ACCOUNTS', display, pk, '', [], null,
            'Some rows for ' + display + ' have no account number, so all of this provider\'s ' +
            'rows were reconciled as one account.');
        }
      }
      var results = groups.order.map(function (a) { return reconcileGroup(cx, display, pk, groups.map[a]); });
      var billLines = rows.filter(function (r) { return r.record_type === 'BILL' || r.status === 'record-amount'; });
      var dates = billLines.map(function (r) { return r.date_of_service; }).filter(Boolean).sort();
      var acctSet = [];
      rows.forEach(function (r) { if (r.account && acctSet.indexOf(r.account) === -1) acctSet.push(r.account); });
      var prov = {
        provider: display, provider_key: pk, accounts: acctSet.sort(),
        first_date: dates.length ? dates[0] : '', last_date: dates.length ? dates[dates.length - 1] : '',
        line_count: billLines.length
      };
      LEDGER_FIELDS.forEach(function (f) {
        prov[f] = sumKnown(results.map(function (g) { return f === 'balance' ? g.balance : g.fields[f]; }));
      });
      prov.balance_stated = sumKnown(results.map(function (g) { return g.fields.balance; }));
      prov.balance_computed = sumKnown(results.map(function (g) { return g.balance_computed; }));
      var bases = [];
      results.forEach(function (g) { if (bases.indexOf(g.balance_basis) === -1) bases.push(g.balance_basis); });
      prov.balance_basis = bases.length === 1 ? bases[0] : (bases.indexOf('unknown') !== -1 ? 'unknown' : 'mixed');
      var billedBases = [];
      results.forEach(function (g) {
        if (g.basis.billed && billedBases.indexOf(g.basis.billed) === -1) billedBases.push(g.basis.billed);
      });
      prov.billed_basis = billedBases.join('+');
      prov.flags = [];
      providers.push(prov);
    });
    providers.sort(function (a, b) {
      var an = a.billed === null, bn = b.billed === null;
      if (an !== bn) return an ? 1 : -1;
      var d = (b.billed || 0) - (a.billed || 0);
      if (d !== 0) return d;
      return cmp(a.provider_key, b.provider_key);
    });

    // Duplicate charges.
    var dupCandidates = lines.filter(function (l) {
      return l.status === 'counted' && l.record_type === 'BILL' && l.date_of_service && l.billed !== null &&
        (l.cpt || l.description);
    });
    var dups = groupBy(dupCandidates, function (l) {
      var code = l.cpt ? l.cpt : 'desc:' + l.description.toLowerCase();
      return JSON.stringify([l.provider_key, l.date_of_service, code, l.billed, l.units === null ? 100 : l.units]);
    });
    dups.order.forEach(function (k) {
      var group = dups.map[k];
      if (group.length < 2) return;
      var first = group[0], n = group.length, amount = first.billed * (n - 1);
      var label = first.cpt ? 'CPT ' + first.cpt : '"' + first.description + '"';
      var files = [];
      group.forEach(function (g) { if (files.indexOf(g.source_file) === -1) files.push(g.source_file); });
      var where;
      if (files.length === 1 && files[0] === '') where = 'Source files not recorded: confirm against the statements.';
      else if (files.length === 1) where = 'Same source file: confirm on the statement whether the provider billed it twice or the line was entered twice.';
      else where = 'Different source files: a later statement may restate earlier charges; count once if so.';
      cx.add('high', 'DUPLICATE_CHARGE', first.provider, first.provider_key, first.date_of_service, ids(group), amount,
        n + ' identical charges for ' + first.provider + ' on ' + first.date_of_service + ': ' + label + ' at ' +
        fmtMoney(first.billed) + ' each (lines ' + ids(group).join(', ') + '). ' + where +
        ' Some codes are legitimately billed more than once a day; check units and modifiers. ' +
        'Possible overcharge ' + fmtMoney(amount) + '.');
    });

    // Encounters and gaps.
    var records = lines.filter(function (l) {
      return l.record_type === 'RECORD' && (l.status === 'encounter' || l.status === 'record-amount');
    });
    var countedBills = lines.filter(function (l) { return l.status === 'counted' && l.record_type === 'BILL'; });
    var encounters = [], basisName;
    if (records.length) {
      basisName = 'records';
      records.forEach(function (r) {
        if (!r.date_of_service) return;
        encounters.push({
          date: r.date_of_service, provider: r.provider, provider_key: r.provider_key,
          description: r.description, line_ids: [r.line_id], source_file: r.source_file,
          source_page: r.source_page
        });
      });
    } else {
      basisName = countedBills.some(function (b) { return b.date_of_service; }) ? 'bill dates' : 'none';
      var idx = {}, codesBy = {};
      countedBills.forEach(function (b) {
        if (!b.date_of_service) return;
        var k = JSON.stringify([b.provider_key, b.date_of_service]);
        if (!own(idx, k)) {
          idx[k] = {
            date: b.date_of_service, provider: b.provider, provider_key: b.provider_key, description: '',
            line_ids: [], source_file: b.source_file, source_page: b.source_page
          };
          codesBy[k] = [];
          encounters.push(idx[k]);
        }
        idx[k].line_ids.push(b.line_id);
        var code = b.cpt || b.description;
        if (code && codesBy[k].indexOf(code) === -1) codesBy[k].push(code);
      });
      Object.keys(idx).forEach(function (k) {
        idx[k].description = codesBy[k].length ? 'Billed service: ' + codesBy[k].join(', ') : 'Billed service';
      });
    }
    encounters.sort(function (a, b) { return cmp(a.date, b.date); });

    function lineIdsOf(list) {
      var out = [];
      list.forEach(function (e) { e.line_ids.forEach(function (i) { out.push(i); }); });
      return out;
    }
    if (dol) {
      var before = encounters.filter(function (e) { return e.date < dol; });
      if (before.length) {
        cx.add('medium', 'ENCOUNTER_BEFORE_LOSS', before[0].provider, before[0].provider_key, before[0].date,
          lineIdsOf(before), null,
          before.length + ' encounter(s) dated before the date of loss ' + dol + ' (first: ' + before[0].date +
          ' at ' + before[0].provider + '). Possible prior treatment of the same body parts, or a date error. Review.');
      }
    }
    var gapPoints = encounters.filter(function (e) { return !dol || e.date >= dol; });
    var gaps = [];
    var uniqDates = [];
    gapPoints.forEach(function (e) { if (uniqDates.indexOf(e.date) === -1) uniqDates.push(e.date); });
    uniqDates.sort();
    if (dol && uniqDates.length) {
      var delay = dayNumber(uniqDates[0]) - dayNumber(dol);
      if (delay > gapDays) {
        var firstPts = gapPoints.filter(function (e) { return e.date === uniqDates[0]; });
        cx.add('high', 'INITIAL_TREATMENT_DELAY', firstPts[0].provider, firstPts[0].provider_key, uniqDates[0],
          lineIdsOf(firstPts), null,
          'First documented treatment on ' + uniqDates[0] + ' was ' + delay + ' days after the date of loss ' + dol +
          '. Check for earlier care that is missing from the file.');
      }
    }
    var overall = {};
    for (var gi = 0; gi + 1 < uniqDates.length; gi++) {
      var a = uniqDates[gi], bdate = uniqDates[gi + 1];
      var days = dayNumber(bdate) - dayNumber(a);
      if (days > gapDays) {
        overall[a + '|' + bdate] = true;
        gaps.push({ scope: 'all', provider: '', provider_key: '', from: a, to: bdate, days: days });
        var gapIds = lineIdsOf(gapPoints.filter(function (e) { return e.date === a || e.date === bdate; }));
        cx.add(days > 2 * gapDays ? 'high' : 'medium', 'TREATMENT_GAP', '', '', bdate, gapIds, null,
          days + '-day interval with no documented treatment from ' + a + ' to ' + bdate + ' (threshold ' + gapDays +
          ' days). A gap in the produced records is not proof that no care occurred: ' +
          'check for missing records and for an explanation in the next note.');
      }
    }
    var byProvDates = groupBy(gapPoints, function (e) { return e.provider_key; });
    byProvDates.order.forEach(function (pk) {
      if (!pk) return;
      var pts = byProvDates.map[pk];
      var pdates = [];
      pts.forEach(function (e) { if (pdates.indexOf(e.date) === -1) pdates.push(e.date); });
      pdates.sort();
      for (var i = 0; i + 1 < pdates.length; i++) {
        var from = pdates[i], to = pdates[i + 1];
        var dd = dayNumber(to) - dayNumber(from);
        if (dd > gapDays && !own(overall, from + '|' + to)) {
          gaps.push({ scope: 'provider', provider: pts[0].provider, provider_key: pk, from: from, to: to, days: dd });
          var pids = lineIdsOf(pts.filter(function (e) { return e.date === from || e.date === to; }));
          cx.add('low', 'PROVIDER_GAP', pts[0].provider, pk, to, pids, null,
            dd + ' days between visits to ' + pts[0].provider + ' (' + from + ' to ' + to + '); other providers saw the ' +
            'patient in between. Check whether visits are missing.');
        }
      }
    });
    gaps.sort(function (x, y) {
      var sx = x.scope !== 'all' ? 1 : 0, sy = y.scope !== 'all' ? 1 : 0;
      return (sx - sy) || cmp(x.from, y.from) || cmp(x.provider_key, y.provider_key);
    });

    // Records against bills.
    if (records.length) {
      var datedRecords = records.filter(function (r) { return r.date_of_service; });
      var datedBills = countedBills.filter(function (b) { return b.date_of_service; });
      var billedKeys = {};
      datedBills.forEach(function (b) { billedKeys[b.provider_key] = true; });
      var undatedBilling = providers.filter(function (p) { return !own(billedKeys, p.provider_key); })
        .map(function (p) { return p.provider; });
      var bg = groupBy(datedBills, function (b) { return JSON.stringify([b.provider_key, b.date_of_service]); });
      bg.order.forEach(function (k) {
        var group = bg.map[k], name = group[0].provider, date = group[0].date_of_service;
        if (datedRecords.some(function (r) { return r.date_of_service === date && cx.match(name, r.provider); })) return;
        var anyRecord = datedRecords.some(function (r) { return cx.match(name, r.provider); });
        var total = sumPresent(group.map(function (g) { return g.billed; }));
        cx.add('high', 'CHARGE_WITHOUT_RECORD', name, group[0].provider_key, date, ids(group), total,
          'No clinical record supplied for ' + name + ' on ' + date + ' to support ' + group.length +
          ' billed line(s) totaling ' + fmtMoney(total) + '.' +
          (anyRecord ? '' : ' No dated records from this provider were supplied.') +
          ' Request the visit note, or dispute the charge.');
      });
      var rg = groupBy(datedRecords, function (r) { return JSON.stringify([r.provider_key, r.date_of_service]); });
      rg.order.forEach(function (k) {
        var group = rg.map[k], name = group[0].provider, date = group[0].date_of_service;
        if (datedBills.some(function (b) { return b.date_of_service === date && cx.match(name, b.provider); })) return;
        if (undatedBilling.some(function (o) { return cx.match(name, o); })) return;
        cx.add('medium', 'RECORD_WITHOUT_BILL', name, group[0].provider_key, date, ids(group), null,
          name + ' encounter on ' + date + ' has no matching bill line. Request an itemized bill (or ' +
          'confirm there was no charge) so the specials are complete.');
      });
    }

    var keyed = providers.slice().sort(function (x, y) { return cmp(x.provider_key, y.provider_key); });
    for (var i = 0; i < keyed.length; i++) {
      for (var j = i + 1; j < keyed.length; j++) {
        var pa = keyed[i], pb = keyed[j];
        if (pa.provider_key && pb.provider_key && cx.match(pa.provider, pb.provider)) {
          var risky = pa.billed_basis.indexOf('summary') !== -1 || pb.billed_basis.indexOf('summary') !== -1;
          cx.add(risky ? 'medium' : 'info', 'POSSIBLE_SAME_PROVIDER', pa.provider, pa.provider_key, '', [], null,
            '"' + pa.provider + '" and "' + pb.provider + '" may be one provider spelled two ways, or a facility ' +
            'and its physician group (separate bills are normal). Check before ' +
            'merging; never merge on amount alone.' +
            (risky ? ' One of them is billed only through a consolidated summary, which ' +
              'may restate the other\'s bills.' : ''));
        }
      }
    }

    var liens = lines.filter(function (l) { return l.record_type === 'LIEN' && l.status === 'lien-not-added'; })
      .map(function (l) {
        return {
          line_id: l.line_id, lienholder: l.provider, asserted: l.lien_asserted, negotiated: l.lien_negotiated,
          description: l.description, source_file: l.source_file, source_page: l.source_page
        };
      });

    var totals = {};
    LEDGER_FIELDS.concat(['balance_computed']).forEach(function (f) {
      var vals = providers.map(function (p) { return p[f]; });
      totals[f] = {
        amount: sumKnown(vals),
        known_sum: vals.reduce(function (s, v) { return s + (v === null ? 0 : v); }, 0),
        missing: providers.filter(function (p) { return p[f] === null; }).map(function (p) { return p.provider; })
      };
    });

    cx.findings.sort(function (x, y) {
      return (SEVERITY_RANK[x.severity] - SEVERITY_RANK[y.severity]) || cmp(x.code, y.code) ||
        cmp(x.provider, y.provider) || cmp(x.date, y.date) ||
        cmp(x.line_ids.length ? x.line_ids[0] : '', y.line_ids.length ? y.line_ids[0] : '') ||
        cmp(x.message, y.message);
    });
    var width = Math.max(2, String(cx.findings.length).length);
    cx.findings.forEach(function (f, n) {
      f.id = 'F' + pad(n + 1, width);
      f.line_ids.forEach(function (lid) {
        var line = cx.byId[lid];
        if (line && line.flags.indexOf(f.code) === -1) line.flags.push(f.code);
      });
      providers.forEach(function (p) {
        if (f.provider_key && p.provider_key === f.provider_key && p.flags.indexOf(f.code) === -1) p.flags.push(f.code);
      });
    });
    lines.forEach(function (l) { l.flags.sort(); });
    providers.forEach(function (p) { p.flags.sort(); });

    function amountSum(code) {
      return cx.findings.filter(function (f) { return f.code === code; })
        .reduce(function (s, f) { return s + (f.amount || 0); }, 0);
    }
    var bySev = {};
    SEVERITIES.forEach(function (s) { bySev[s] = cx.findings.filter(function (f) { return f.severity === s; }).length; });
    var specials = {
      billed: totals.billed.amount, insurance_paid: totals.insurance_paid.amount,
      patient_paid: totals.patient_paid.amount, other_paid: totals.other_paid.amount,
      paid: totals.paid.amount, adjustments: totals.adjustments.amount, write_offs: totals.write_offs.amount,
      balance: totals.balance.amount, balance_computed: totals.balance_computed.amount,
      liens_asserted: sumPresent(liens.map(function (l) { return l.asserted; })),
      liens_negotiated: sumPresent(liens.map(function (l) { return l.negotiated; })),
      possible_duplicates: amountSum('DUPLICATE_CHARGE'),
      charges_without_records: amountSum('CHARGE_WITHOUT_RECORD'),
      balance_differences: amountSum('BALANCE_MATH'),
      unbilled_encounters: cx.findings.filter(function (f) { return f.code === 'RECORD_WITHOUT_BILL'; }).length,
      providers_without_payments: providers.filter(function (p) { return p.paid === null; }).map(function (p) { return p.provider; })
    };

    var outLines = lines.map(function (line) {
      var out = {};
      ['line_id', 'record_type', 'status', 'provider', 'provider_key', 'account', 'date_of_service', 'cpt',
        'icd10', 'description', 'units'].concat(MONEY_FIELDS)
        .concat(['paid_total', 'balance_computed', 'summary_evidence', 'evidence_check', 'source_file',
          'source_page', 'source_line', 'flags'])
        .forEach(function (k) { out[k] = line[k]; });
      return out;
    });

    return {
      tool: 'medical-records-auditor/audit_ledger', version: VERSION,
      settings: { gap_days: gapDays, date_of_loss: dol },
      encounter_basis: basisName,
      counts: { lines: lines.length, findings: cx.findings.length, by_severity: bySev },
      totals: totals, specials: specials, providers: providers, findings: cx.findings,
      gaps: gaps, encounters: encounters, liens: liens, lines: outLines
    };
  }

  // ------------------------------------------------------------ outputs

  var RECON_COLUMNS = ['line_id', 'record_type', 'status', 'provider', 'account', 'date_of_service', 'cpt',
    'icd10', 'description', 'units', 'unit_price', 'billed', 'insurance_paid', 'patient_paid',
    'other_paid', 'paid', 'paid_total', 'adjustments', 'write_offs', 'balance',
    'balance_computed', 'lien_asserted', 'lien_negotiated', 'evidence_check', 'flags',
    'source_file', 'source_page', 'source_line'];
  var LEDGER_COLUMNS = ['provider', 'accounts', 'first_date', 'last_date', 'line_count', 'billed',
    'insurance_paid', 'patient_paid', 'other_paid', 'paid', 'adjustments', 'write_offs',
    'balance', 'balance_basis', 'balance_computed', 'flags'];

  function csvField(v) {
    var s = String(v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function csvText(header, rows) {
    return [header].concat(rows).map(function (r) { return r.map(csvField).join(','); }).join('\n') + '\n';
  }

  function toReconciliationCSV(result) {
    var rows = result.lines.map(function (line) {
      return RECON_COLUMNS.map(function (c) {
        var v = line[c];
        if (c === 'units') return fmtUnits(v);
        if (has(MONEY_FIELDS, c) || c === 'paid_total' || c === 'balance_computed') return plainMoney(v);
        if (c === 'flags') return v.join(';');
        return v;
      });
    });
    return csvText(RECON_COLUMNS, rows);
  }

  function toLedgerCSV(result) {
    var rows = result.providers.map(function (p) {
      return LEDGER_COLUMNS.map(function (c) {
        var v = p[c];
        if (has(LEDGER_FIELDS, c) || c === 'balance_computed') return plainMoney(v);
        if (c === 'accounts' || c === 'flags') return v.join(';');
        return String(v);
      });
    });
    var t = result.totals;
    rows.push(LEDGER_COLUMNS.map(function (c) {
      if (c === 'provider') return 'TOTAL';
      if (has(LEDGER_FIELDS, c) || c === 'balance_computed') return plainMoney(t[c].amount);
      if (c === 'line_count') return String(result.providers.reduce(function (s, p) { return s + p.line_count; }, 0));
      return '';
    }));
    return csvText(LEDGER_COLUMNS, rows);
  }

  return {
    VERSION: VERSION,
    normalizeHeader: normalizeHeader,
    parseCSV: parseCSV,
    rowsFromCSVText: rowsFromCSVText,
    rowsFromJSONText: rowsFromJSONText,
    rowsFromRecords: rowsFromRecords,
    parseMoney: parseMoney,
    parseDate: parseDate,
    dayNumber: dayNumber,
    fmtMoney: fmtMoney,
    plainMoney: plainMoney,
    fmtUnits: fmtUnits,
    providerKey: providerKey,
    normalizeProviderName: normalizeProviderName,
    providerNamesMatch: providerNamesMatch,
    summaryEvidenceOk: summaryEvidenceOk,
    audit: audit,
    toReconciliationCSV: toReconciliationCSV,
    toLedgerCSV: toLedgerCSV
  };
});
