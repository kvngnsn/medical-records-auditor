#!/usr/bin/env python3
"""Regenerate tests/golden/* from scripts/audit_ledger.py.

The goldens pin the Python output; tests/ledger.test.mjs checks that
docs/ledger.js produces the same JSON and CSV. Run after any deliberate
change to the reconciliation logic:  python3 tests/make_golden.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import audit_ledger as A  # noqa: E402

MANIFEST = os.path.join(HERE, "golden", "cases.json")


def run_case(case):
    rows = []
    for rel in case["inputs"]:
        rows.extend(A.read_input(os.path.join(ROOT, rel)))
    return A.audit(rows, gap_days=case["gap_days"], date_of_loss=case["date_of_loss"])


def outputs(name, case):
    result = run_case(case)
    return {
        name + ".result.json": json.dumps(result, indent=2, sort_keys=True) + "\n",
        name + ".reconciliation.csv": A.to_reconciliation_csv(result),
        name + ".ledger.csv": A.to_ledger_csv(result),
    }


def main():
    with open(MANIFEST, encoding="utf-8") as fh:
        cases = json.load(fh)
    for name, case in cases.items():
        for fname, text in outputs(name, case).items():
            with open(os.path.join(HERE, "golden", fname), "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            print("wrote tests/golden/" + fname)


if __name__ == "__main__":
    main()
