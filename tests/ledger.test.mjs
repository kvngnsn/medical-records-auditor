// Parity: docs/ledger.js must reproduce the Python goldens exactly.
// Run: npm test   (or: node --test tests/)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const L = require('../docs/ledger.js');
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(join(ROOT, rel), 'utf8');
const cases = JSON.parse(read('tests/golden/cases.json'));

function runCase(c) {
  const rows = [];
  for (const rel of c.inputs) {
    const text = read(rel);
    rows.push(...(rel.endsWith('.json') ? L.rowsFromJSONText(text) : L.rowsFromCSVText(text)));
  }
  return L.audit(rows, { gapDays: c.gap_days, dateOfLoss: c.date_of_loss });
}

for (const [name, c] of Object.entries(cases)) {
  test(`${name}: JSON result matches the Python golden`, () => {
    const expected = JSON.parse(read(`tests/golden/${name}.result.json`));
    assert.deepStrictEqual(JSON.parse(JSON.stringify(runCase(c))), expected);
  });
  test(`${name}: CSV outputs match the Python golden`, () => {
    const result = runCase(c);
    assert.equal(L.toReconciliationCSV(result), read(`tests/golden/${name}.reconciliation.csv`));
    assert.equal(L.toLedgerCSV(result), read(`tests/golden/${name}.ledger.csv`));
  });
}

test('money parsing: unknown is null, explicit zero is zero, half cents round up', () => {
  assert.deepEqual(L.parseMoney(''), [null, true]);
  assert.deepEqual(L.parseMoney('unknown'), [null, false]);
  assert.deepEqual(L.parseMoney('0.00'), [0, true]);
  assert.deepEqual(L.parseMoney('$1,234.56'), [123456, true]);
  assert.deepEqual(L.parseMoney('(60.00)'), [-6000, true]);
  assert.deepEqual(L.parseMoney('80.335'), [8034, true]);
});

test('dates: accepts US and ISO forms, rejects impossible dates', () => {
  assert.deepEqual(L.parseDate('3/2/2026'), ['2026-03-02', true]);
  assert.deepEqual(L.parseDate('2026-02-29'), [null, false]);
  assert.deepEqual(L.parseDate('2024-02-29'), ['2024-02-29', true]);
  assert.equal(L.dayNumber('2026-05-14') - L.dayNumber('2026-03-30'), 45);
});

test('provider matching keeps the source behaviour and fixes the credential-suffix bug', () => {
  assert.equal(L.providerNamesMatch('Dr. Kim', 'Dr. Lee Kim'), true);
  assert.equal(L.providerNamesMatch('Anderson, MD', 'Dr. Anderson'), true);
  assert.equal(L.normalizeProviderName('Orlando Spine'), 'orlando spine');
  assert.equal(L.providerKey('Lakeside Emergency Hospital'), 'lakesideemergencyhospital');
});

test('CSV reader handles quotes, doubled quotes and embedded newlines', () => {
  const rows = L.rowsFromCSVText('﻿Provider,Description,Charges\r\n"A, B","say ""hi""\nthere",5\r\n');
  assert.deepEqual(rows, [{ provider: 'A, B', description: 'say "hi"\nthere', billed: '5' }]);
});
