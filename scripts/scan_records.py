#!/usr/bin/env python3
"""List record passages worth a closer read, with file, page and line.

Scans plain-text medical records (.txt / .md; convert PDFs first with
`pdftotext -layout`) for phrases that often signal prior injuries, causation
statements, degenerative findings, denials, other providers, and missed care.
Pages are split on form feeds (pdftotext output) or on lines such as
"--- Page 3 ---".

This is a reading aid, not a finding. Every hit needs a human or Claude read of
the surrounding text before it goes in a report. Standard library only.
"""
import argparse
import csv
import io
import json
import os
import re
import sys

CATEGORIES = [
    ("prior_history", r"\b(prior|previous|history of|hx of|pre-?existing|old injury|"
                      r"before (?:the|this) (?:accident|collision|incident|crash))\b"),
    ("causation", r"\b(caused by|causally related|causation|result(?:ed)? of|secondary to|"
                  r"consistent with|related to (?:the|this) (?:accident|collision|crash|incident|"
                  r"mvc|mva)|reasonable degree of medical|aggravat\w*|exacerbat\w*)\b"),
    ("degenerative", r"\b(degenerat\w*|chronic\w*|spondylo\w*|arthrit\w*|osteophyt\w*|"
                     r"desiccat\w*|age-related)\b"),
    ("denial", r"\b(denies|denied|no prior|no previous|none reported|negative for)\b"),
    ("provider_mention", r"\b(follow(?:-| )?up with|referred (?:to|by)|referral|seen at|"
                         r"treated (?:at|by)|primary care|pcp|chiropract\w*|urgent care)\b"),
    ("missed_care", r"\b(missed|no-?show|cancell?ed|did not attend|unable to attend|"
                    r"non-?complian\w*|lapse in)\b"),
]
_COMPILED = [(name, re.compile(pattern, re.I)) for name, pattern in CATEGORIES]
_PAGE_MARK = re.compile(r"^\s*-{2,}\s*page\s+(\d+)\s*-{2,}\s*$", re.I)


def split_pages(text):
    """Yield (page, line_no, line) for each line. Line numbers count the whole file."""
    page = 1
    line_no = 0
    # Split on line breaks only: str.splitlines() would also split on form feeds.
    for raw in re.split(r"\r\n|\r|\n", text):
        line_no += 1
        parts = raw.split("\f")
        for i, part in enumerate(parts):
            if i > 0:
                page += 1
            m = _PAGE_MARK.match(part)
            if m:
                page = int(m.group(1))
                continue
            yield page, line_no, part


def scan_text(text, name):
    hits = []
    for page, line_no, line in split_pages(text):
        for category, rx in _COMPILED:
            m = rx.search(line)
            if m:
                snippet = re.sub(r"\s+", " ", line).strip()
                if len(snippet) > 200:
                    snippet = snippet[:197] + "..."
                hits.append({"category": category, "file": name, "page": page,
                             "line": line_no, "match": m.group(0), "text": snippet})
    return hits


def collect(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs.sort()
                for n in sorted(names):
                    if n.lower().endswith((".txt", ".md")):
                        full = os.path.join(root, n)
                        files.append((os.path.relpath(full, path).replace(os.sep, "/"), full))
        else:
            files.append((os.path.basename(path), path))
    return files


def scan_paths(paths):
    hits = []
    for name, full in collect(paths):
        with open(full, "r", encoding="utf-8", errors="replace") as fh:
            hits.extend(scan_text(fh.read(), name))
    order = dict((name, i) for i, (name, _) in enumerate(CATEGORIES))
    hits.sort(key=lambda h: (order[h["category"]], h["file"], h["page"], h["line"]))
    return hits


def to_markdown(hits):
    out = ["# Record scan: passages to read", "",
           "> Reading aid only. Each hit is a phrase match, not a finding. Read the surrounding "
           "text before citing it. Draft for attorney review; not legal advice.", ""]
    if not hits:
        out.append("No matches.")
        return "\n".join(out) + "\n"
    for name, _ in CATEGORIES:
        rows = [h for h in hits if h["category"] == name]
        if not rows:
            continue
        out += ["## " + name.replace("_", " "), "", "| File | Page | Line | Match | Text |",
                "|---|---:|---:|---|---|"]
        for h in rows:
            out.append("| %s | %d | %d | %s | %s |" % (
                h["file"], h["page"], h["line"], h["match"], h["text"].replace("|", "\\|")))
        out.append("")
    return "\n".join(out)


def to_csv(hits):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["category", "file", "page", "line", "match", "text"])
    for h in hits:
        w.writerow([h["category"], h["file"], h["page"], h["line"], h["match"], h["text"]])
    return buf.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find record passages worth reading (prior "
                                 "injuries, causation, degeneration, denials, other providers, "
                                 "missed care), with file, page and line.")
    ap.add_argument("paths", nargs="+", help="record folders or .txt/.md files")
    ap.add_argument("--format", choices=["md", "csv", "json"], default="md")
    args = ap.parse_args(argv)
    hits = scan_paths(args.paths)
    if args.format == "json":
        sys.stdout.write(json.dumps(hits, indent=2) + "\n")
    elif args.format == "csv":
        sys.stdout.write(to_csv(hits))
    else:
        sys.stdout.write(to_markdown(hits))
    return 0


if __name__ == "__main__":
    sys.exit(main())
