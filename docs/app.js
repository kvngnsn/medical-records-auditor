/* Medical Records Auditor demo UI. Uses ledger.js (window.MedLedger) and
   sample.js (window.MRA_SAMPLE). No network calls; files are read locally. */
(function () {
  'use strict';
  var L = window.MedLedger;
  var S = window.MRA_SAMPLE;
  var $ = function (id) { return document.getElementById(id); };
  var state = { files: [], narrative: [], name: '', result: null, sev: 'all' };
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'text') el.textContent = v;
        else if (k === 'class') el.className = v;
        else if (k === 'style') el.setAttribute('style', v);
        else el.setAttribute(k, v === true ? '' : v);
      });
    }
    (kids || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return el;
  }

  function status(msg, isError) {
    var el = $('status');
    el.textContent = msg;
    el.className = 'status' + (isError ? ' error' : '');
  }

  function money(c) { return L.fmtMoney(c); }
  function listed(c) { return c === null ? 'not listed' : money(c); }
  function totalText(entry, providerCount) {
    if (entry.amount !== null) return money(entry.amount);
    if (entry.missing.length === providerCount) return 'not listed';
    return 'unknown';
  }

  // ----------------------------------------------------------- loading

  function parseFiles(files) {
    var rows = [];
    files.forEach(function (f) {
      var t = String(f.text).replace(/^﻿/, '');
      var isJson = /\.json$/i.test(f.name) || /^\s*[\[{]/.test(t);
      try {
        rows = rows.concat(isJson ? L.rowsFromJSONText(t) : L.rowsFromCSVText(t));
      } catch (e) {
        throw new Error(f.name + ': ' + e.message);
      }
    });
    return rows;
  }

  function run() {
    if (!state.files.length) { status('Load the sample case or open a CSV or JSON file first.'); return; }
    var gap = parseInt($('gap-days').value, 10);
    if (!(gap >= 1)) { gap = 30; $('gap-days').value = '30'; }
    var dol = $('dol').value || null;
    try {
      var rows = parseFiles(state.files);
      if (!rows.length) throw new Error('No rows found. The first line must hold column names.');
      state.result = L.audit(rows, { gapDays: gap, dateOfLoss: dol });
    } catch (e) {
      status(e.message, true);
      return;
    }
    render(state.result);
    var r = state.result, s = r.counts.by_severity;
    status('Audited ' + r.counts.lines + ' rows from ' + state.files.map(function (f) { return f.name; }).join(', ') +
      ': ' + r.counts.findings + ' findings (' + s.high + ' high, ' + s.medium + ' medium).');
  }

  function loadSample() {
    state.files = S.files.slice();
    state.narrative = S.narrative.slice();
    state.name = S.name;
    $('gap-days').value = String(S.gap_days);
    $('dol').value = S.date_of_loss;
    run();
  }

  function loadUploads(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return;
    Promise.all(files.map(function (f) {
      return new Promise(function (resolve, reject) {
        var fr = new FileReader();
        fr.onload = function () { resolve({ name: f.name, text: fr.result }); };
        fr.onerror = function () { reject(new Error('Could not read ' + f.name)); };
        fr.readAsText(f);
      });
    })).then(function (loaded) {
      state.files = loaded;
      state.narrative = [];
      state.name = loaded.map(function (f) { return f.name; }).join(' + ');
      run();
    }, function (e) { status(e.message, true); });
  }

  // ---------------------------------------------------------- rendering

  function render(r) {
    $('results').hidden = false;
    $('case-name').textContent = state.name;
    renderTiles(r);
    renderResolve(r);
    renderTimeline(r);
    renderFindings(r);
    renderNarrative();
    renderLedger(r);
    renderChronology(r);
    renderLiens(r);
  }

  function tile(label, value, note, cls) {
    return h('div', { class: 'tile' + (cls ? ' ' + cls : '') }, [
      h('div', { class: 'label', text: label }),
      h('div', { class: 'value', text: value }),
      note ? h('div', { class: 'note', text: note }) : null
    ]);
  }

  function renderTiles(r) {
    var t = r.totals, sp = r.specials, n = r.providers.length;
    var el = $('tiles');
    el.textContent = '';
    var billedNote = 'counted once, ' + n + ' provider' + (n === 1 ? '' : 's');
    if (t.billed.amount === null && t.billed.missing.length < n) {
      billedNote = money(t.billed.known_sum) + ' known; missing for ' + t.billed.missing.join(', ');
    }
    el.appendChild(tile('Past medical billed', totalText(t.billed, n), billedNote, 'lead'));
    el.appendChild(tile('Paid to date', totalText(t.paid, n),
      'insurance ' + totalText(t.insurance_paid, n) + ', patient ' + totalText(t.patient_paid, n) +
      ', other ' + totalText(t.other_paid, n)));
    el.appendChild(tile('Adjustments', totalText(t.adjustments, n),
      'write-offs listed separately: ' + totalText(t.write_offs, n)));
    var balNote = 'as stated on the bills';
    var balCls = '';
    if (sp.balance_differences) {
      balNote = 'arithmetic gives ' + totalText(t.balance_computed, n) + '; see BALANCE_MATH';
      balCls = 'warn';
    }
    el.appendChild(tile('Outstanding balances', totalText(t.balance, n), balNote, balCls));
    el.appendChild(tile('Liens asserted', sp.liens_asserted === null ? 'none listed' : money(sp.liens_asserted),
      'claims, not charges; not added', 'muted'));
  }

  function renderResolve(r) {
    var sp = r.specials, el = $('resolve');
    el.textContent = '';
    function item(text, amount) {
      el.appendChild(h('li', null, [text, amount !== undefined ? h('span', { class: 'amt', text: ' ' + amount }) : null]));
    }
    if (sp.possible_duplicates) item('Possible duplicate charges:', money(sp.possible_duplicates));
    if (sp.charges_without_records) item('Charges with no matching visit note:', money(sp.charges_without_records));
    if (sp.balance_differences) item('Stated balances that do not compute, difference:', money(sp.balance_differences));
    if (sp.unbilled_encounters) item('Visits with no bill line: ' + sp.unbilled_encounters + ' (specials may rise)');
    if (sp.providers_without_payments.length) item('No payment data: ' + sp.providers_without_payments.join(', '));
    var other = r.findings.filter(function (f) {
      return f.severity === 'high' && ['DUPLICATE_CHARGE', 'CHARGE_WITHOUT_RECORD', 'BALANCE_MATH'].indexOf(f.code) === -1;
    }).length;
    if (other) item('Other high-severity findings: ' + other + ' (see Findings)');
    if (!el.children.length) item('Nothing flagged by the deterministic checks. The narrative record review still applies.');
  }

  function renderTimeline(r) {
    var el = $('timeline');
    el.textContent = '';
    var flagged = {};
    r.lines.forEach(function (l) { flagged[l.line_id] = l.flags; });
    var lanes = [], byKey = {};
    function laneFor(key, name) {
      if (!byKey[key]) { byKey[key] = { key: key, name: name || '(unknown provider)', marks: [], bands: [] }; lanes.push(byKey[key]); }
      return byKey[key];
    }
    r.encounters.forEach(function (e) {
      var unbilled = e.line_ids.some(function (id) { return (flagged[id] || []).indexOf('RECORD_WITHOUT_BILL') !== -1; });
      laneFor(e.provider_key, e.provider).marks.push({
        date: e.date, kind: unbilled ? 'ring' : 'dot',
        title: e.date + ' ' + e.provider + ': ' + (e.description || 'visit') +
          (e.source_file ? ' [' + e.source_file + (e.source_page ? ' p. ' + e.source_page : '') + ']' : '') +
          (unbilled ? ' (no bill line)' : '')
      });
    });
    r.findings.forEach(function (f) {
      if (f.code !== 'CHARGE_WITHOUT_RECORD') return;
      var lane = byKey[f.provider_key];
      if (!lane) lane = lanes.filter(function (l) { return L.providerNamesMatch(l.name, f.provider); })[0];
      if (!lane) lane = laneFor(f.provider_key, f.provider);
      lane.marks.push({ date: f.date, kind: 'sq', title: f.date + ' ' + f.provider + ': billed ' + money(f.amount) + ' with no visit note' });
    });
    r.gaps.forEach(function (g) {
      if (g.scope === 'provider' && byKey[g.provider_key]) byKey[g.provider_key].bands.push(g);
    });

    var dates = [];
    lanes.forEach(function (l) { l.marks.forEach(function (m) { dates.push(m.date); }); });
    r.gaps.forEach(function (g) { dates.push(g.from, g.to); });
    var dol = r.settings.date_of_loss;
    if (dol) dates.push(dol);
    if (!dates.length) { el.appendChild(h('p', { class: 'empty', text: 'No dated encounters or bill lines to plot.' })); return; }
    dates.sort();
    var min = L.dayNumber(dates[0]) - 4, max = L.dayNumber(dates[dates.length - 1]) + 4, span = max - min;
    function pct(d) { return ((L.dayNumber(d) - min) / span * 100).toFixed(3) + '%'; }

    $('timeline-sub').textContent = r.encounter_basis === 'records'
      ? 'From clinical records. Hover a mark for the source.'
      : r.encounter_basis === 'bill dates' ? 'No encounter rows supplied, so billed service dates stand in for visits.' : '';

    var axis = h('div', { class: 'tl-axis', 'aria-hidden': 'true' });
    var start = dates[0], end = dates[dates.length - 1];
    var y = +start.slice(0, 4), m = +start.slice(5, 7), months = [];
    while (true) {
      var iso = y + '-' + (m < 10 ? '0' : '') + m + '-01';
      if (iso > end) break;
      if (L.dayNumber(iso) >= min) months.push(iso);
      m++; if (m > 12) { m = 1; y++; }
    }
    var maxTicks = el.clientWidth && el.clientWidth < 520 ? 4 : 9;
    var step = Math.max(1, Math.ceil(months.length / maxTicks));
    months.forEach(function (iso, i) {
      if (i % step) return;
      var label = MONTHS[+iso.slice(5, 7) - 1] + (i === 0 || iso.slice(5, 7) === '01' ? ' ' + iso.slice(0, 4) : '');
      var at = (L.dayNumber(iso) - min) / span * 100;
      axis.appendChild(h('span', { class: 'tl-tick' + (at < 8 ? ' first' : at > 92 ? ' last' : ''), style: 'left:' + pct(iso), text: label }));
    });
    el.appendChild(axis);

    var body = h('div', { class: 'tl-body', role: 'img', 'aria-label': 'Treatment timeline: ' + r.encounters.length +
      ' dated visits across ' + lanes.length + ' providers, ' + r.gaps.length + ' gaps over ' + r.settings.gap_days + ' days.' });
    r.gaps.forEach(function (g) {
      if (g.scope !== 'all') return;
      body.appendChild(h('div', { class: 'tl-band', style: 'left:' + pct(g.from) + ';width:calc(' + pct(g.to) + ' - ' + pct(g.from) + ')',
        title: g.days + ' days with no documented treatment (' + g.from + ' to ' + g.to + ')' }, [h('span', { text: g.days + ' days' })]));
    });
    if (dol) body.appendChild(h('div', { class: 'tl-dol', style: 'left:' + pct(dol), title: 'Date of loss ' + dol }));
    lanes.forEach(function (lane) {
      var track = h('div', { class: 'tl-track' });
      lane.marks.sort(function (a, b) { return a.kind === 'sq' ? 1 : b.kind === 'sq' ? -1 : 0; });
      lane.marks.forEach(function (mk) {
        track.appendChild(h('span', { class: 'tl-mark' + (mk.kind === 'dot' ? '' : ' ' + mk.kind), style: 'left:' + pct(mk.date), title: mk.title }));
      });
      var laneEl = h('div', { class: 'tl-lane' }, [h('div', { class: 'tl-name', text: lane.name }), track]);
      lane.bands.forEach(function (g) {
        laneEl.appendChild(h('div', { class: 'tl-band', style: 'left:' + pct(g.from) + ';width:calc(' + pct(g.to) + ' - ' + pct(g.from) + ')',
          title: g.days + ' days between visits to ' + lane.name }, [h('span', { text: g.days + 'd' })]));
      });
      body.appendChild(laneEl);
    });
    el.appendChild(body);
  }

  function td(label, content, cls) {
    var cell = h('td', { 'data-label': label, class: cls || null });
    if (content instanceof Node) cell.appendChild(content);
    else cell.textContent = content === null || content === undefined ? '' : String(content);
    return cell;
  }
  function table(headers, rows, foot) {
    var thead = h('thead', null, [h('tr', null, headers.map(function (x) {
      return h('th', { class: x.num ? 'num' : null, scope: 'col', text: x.label });
    }))]);
    var tbody = h('tbody', null, rows);
    return h('div', { class: 'table-wrap' }, [h('table', { class: 'data' }, [thead, tbody, foot || null])]);
  }
  function sevChip(sev) { return h('span', { class: 'sev ' + sev, text: sev }); }

  function renderFindings(r) {
    var chips = $('sev-filter');
    chips.textContent = '';
    var counts = r.counts.by_severity;
    [['all', 'All ' + r.counts.findings]].concat(['high', 'medium', 'low', 'info'].map(function (s) {
      return [s, s.charAt(0).toUpperCase() + s.slice(1) + ' ' + counts[s]];
    })).forEach(function (pair) {
      var b = h('button', { class: 'chip', type: 'button', 'aria-pressed': String(state.sev === pair[0]), text: pair[1] });
      b.addEventListener('click', function () { state.sev = pair[0]; renderFindings(r); });
      chips.appendChild(b);
    });
    var list = r.findings.filter(function (f) { return state.sev === 'all' || f.severity === state.sev; });
    var el = $('findings');
    el.textContent = '';
    if (!list.length) { el.appendChild(h('p', { class: 'empty', text: 'No findings at this level.' })); return; }
    el.appendChild(table(
      [{ label: 'ID' }, { label: 'Severity' }, { label: 'Check' }, { label: 'Provider' }, { label: 'Date' }, { label: 'Lines' }, { label: 'Detail' }],
      list.map(function (f) {
        return h('tr', null, [
          td('ID', f.id, 'id'), td('Severity', sevChip(f.severity)), td('Check', h('span', { class: 'code', text: f.code })),
          td('Provider', f.provider || 'all providers'), td('Date', f.date, 'nw'), td('Lines', f.line_ids.join(', '), 'cite'),
          td('Detail', f.message)
        ]);
      })));
  }

  function renderNarrative() {
    var sec = $('narrative-section'), el = $('narrative');
    el.textContent = '';
    sec.hidden = !state.narrative.length;
    if (!state.narrative.length) return;
    el.appendChild(table(
      [{ label: 'ID' }, { label: 'Severity' }, { label: 'Check' }, { label: 'Provider' }, { label: 'Date' }, { label: 'Finding' }, { label: 'Source' }],
      state.narrative.map(function (n) {
        var body = h('div', null, [
          h('div', { text: n.finding }),
          n.quote ? h('div', { class: 'muted', style: 'margin-top:4px;font-style:italic', text: '"' + n.quote + '"' }) : null
        ]);
        return h('tr', null, [
          td('ID', n.id, 'id'), td('Severity', sevChip(n.severity)), td('Check', h('span', { class: 'code', text: n.code })),
          td('Provider', n.provider), td('Date', n.date, 'nw'), td('Finding', body), td('Source', n.cite, 'cite')
        ]);
      })));
  }

  function renderLedger(r) {
    var el = $('ledger');
    el.textContent = '';
    if (!r.providers.length) { el.appendChild(h('p', { class: 'empty', text: 'No billing lines supplied.' })); return; }
    var heads = [{ label: 'Provider' }, { label: 'Dates billed' }, { label: 'Lines', num: true }, { label: 'Billed', num: true },
      { label: 'Insurance', num: true }, { label: 'Patient', num: true }, { label: 'Other', num: true },
      { label: 'Adjustments', num: true }, { label: 'Write-offs', num: true }, { label: 'Balance', num: true }];
    var rows = r.providers.map(function (p) {
      var dates = p.first_date === p.last_date ? p.first_date : p.first_date + ' to ' + p.last_date;
      var bal = h('span', null, [money(p.balance)]);
      if (p.balance_basis === 'computed') bal.appendChild(document.createTextNode(' (computed)'));
      if (p.balance_computed !== null && p.balance_stated !== null && p.balance_computed !== p.balance_stated) {
        bal.appendChild(h('span', { class: 'bad', text: ' computes to ' + money(p.balance_computed) }));
      }
      var who = h('div', null, [p.provider, p.flags.length ? h('span', { class: 'pflags', text: p.flags.join(', ') }) : null]);
      return h('tr', null, [
        td('Provider', who), td('Dates', dates || 'n/a'), td('Lines', p.line_count, 'num'),
        td('Billed', money(p.billed), 'num'), td('Insurance', money(p.insurance_paid), 'num'),
        td('Patient', money(p.patient_paid), 'num'), td('Other', listed(p.other_paid), 'num'),
        td('Adjustments', money(p.adjustments), 'num'), td('Write-offs', listed(p.write_offs), 'num'),
        td('Balance', bal, 'num')
      ]);
    });
    var t = r.totals, n = r.providers.length;
    var foot = h('tfoot', null, [h('tr', null, [
      td('', 'Total'), td('', ''), td('Lines', r.providers.reduce(function (s, p) { return s + p.line_count; }, 0), 'num'),
      td('Billed', totalText(t.billed, n), 'num'), td('Insurance', totalText(t.insurance_paid, n), 'num'),
      td('Patient', totalText(t.patient_paid, n), 'num'), td('Other', totalText(t.other_paid, n), 'num'),
      td('Adjustments', totalText(t.adjustments, n), 'num'), td('Write-offs', totalText(t.write_offs, n), 'num'),
      td('Balance', totalText(t.balance, n), 'num')
    ])]);
    el.appendChild(table(heads, rows, foot));
  }

  function renderChronology(r) {
    var el = $('chronology');
    el.textContent = '';
    var flags = {};
    r.lines.forEach(function (l) { flags[l.line_id] = l.flags; });
    $('chron-sub').textContent = r.encounter_basis === 'records'
      ? r.encounters.length + ' dated visits from clinical records, oldest first.'
      : r.encounter_basis === 'bill dates' ? 'Built from billed service dates because no encounter rows were supplied.' : '';
    if (!r.encounters.length) { el.appendChild(h('p', { class: 'empty', text: 'No dated encounters.' })); return; }
    el.appendChild(table([{ label: 'Date' }, { label: 'Provider' }, { label: 'Visit' }, { label: 'Source' }, { label: 'Flags' }],
      r.encounters.map(function (e) {
        var f = [];
        e.line_ids.forEach(function (id) { (flags[id] || []).forEach(function (c) { if (f.indexOf(c) === -1) f.push(c); }); });
        return h('tr', null, [
          td('Date', e.date, 'nw'), td('Provider', e.provider), td('Visit', e.description),
          td('Source', e.source_file ? e.source_file + (e.source_page ? ' p. ' + e.source_page : '') : e.line_ids.join(', '), 'cite'),
          td('Flags', f.join(', ') || '', 'cite')
        ]);
      })));
  }

  function renderLiens(r) {
    var el = $('liens');
    el.textContent = '';
    if (!r.liens.length) { el.appendChild(h('p', { class: 'empty', text: 'None listed.' })); return; }
    el.appendChild(table([{ label: 'Lienholder' }, { label: 'Asserted', num: true }, { label: 'Negotiated', num: true }, { label: 'Source' }],
      r.liens.map(function (l) {
        return h('tr', null, [
          td('Lienholder', l.lienholder), td('Asserted', money(l.asserted), 'num'),
          td('Negotiated', l.negotiated === null ? 'not agreed' : money(l.negotiated), 'num'),
          td('Source', l.source_file + (l.source_page ? ' p. ' + l.source_page : ''), 'cite')
        ]);
      })));
  }

  function download(name) {
    var r = state.result;
    if (!r) return;
    var text, type;
    if (name === 'reconciliation.csv') { text = L.toReconciliationCSV(r); type = 'text/csv'; }
    else if (name === 'provider_ledger.csv') { text = L.toLedgerCSV(r); type = 'text/csv'; }
    else { text = JSON.stringify(r, null, 2) + '\n'; type = 'application/json'; }
    var url = URL.createObjectURL(new Blob([text], { type: type + ';charset=utf-8' }));
    var a = h('a', { href: url, download: name });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  // ------------------------------------------------------------- wiring

  $('load-sample').addEventListener('click', loadSample);
  $('file-input').addEventListener('change', function (e) { loadUploads(e.target.files); e.target.value = ''; });
  $('rerun').addEventListener('click', run);
  $('gap-days').addEventListener('change', run);
  $('dol').addEventListener('change', run);
  Array.prototype.forEach.call(document.querySelectorAll('[data-download]'), function (b) {
    b.addEventListener('click', function () { download(b.getAttribute('data-download')); });
  });
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (state.result) renderTimeline(state.result); }, 150);
  });
  if (!L || !S) { status('Demo files are missing (ledger.js or sample.js).', true); return; }
  loadSample();
})();
