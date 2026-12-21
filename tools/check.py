#!/usr/bin/env python3
"""CI check, no secrets: schema of the data tree and the personal-data pattern check.

Usage: python3 tools/check.py [root]

Prints only error codes and file paths, never the content it checked. Exit 1 on any error.
"""
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schema as S  # noqa: E402

PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
# The one image allowed: numbers.svg at the root of the data tree, as export.py writes it.
NUMBERS_SVG = "numbers.svg"
SVG_FORBIDDEN = ("<script", "<image", "<foreignobject", "href", "xlink", "url(", "@import")


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        for f in sorted(files):
            p = os.path.join(d, f)
            yield os.path.relpath(p, root).replace(os.sep, "/")


def holder_emails(root):
    p = os.path.join(root, "holders.csv")
    if not os.path.exists(p):
        return set()
    with open(p, encoding="utf-8", newline="") as f:
        return {r["public_contact"].lower() for r in csv.DictReader(f) if "@" in r.get("public_contact", "")}


def scan_file(rel, text, allowed):
    """Pattern codes for one file's path and text."""
    codes = set(S.pattern_hits(rel, allowed_emails=allowed))
    codes.update(S.pattern_hits(text, allowed_emails=allowed, street_exempt=(rel == "holders.csv")))
    return sorted(codes)


def check_texts(root, errors):
    tdir = os.path.join(root, "texts")
    if not os.path.isdir(tdir):
        return
    for f in sorted(os.listdir(tdir)):
        rel = "texts/" + f
        if not f.endswith(".md"):
            errors.append(("S-TEXT-EXT", rel))
            continue
        t = open(os.path.join(tdir, f), encoding="utf-8").read()
        m = re.match(r"^---\nid: ([a-z0-9-]+)\nlanguage: ([a-z]+)\nsummary: \"([^\"\n]+)\"\n---\n", t)
        if not m or m.group(1) != f[:-3] or m.group(2) not in S.LANGUAGES:
            errors.append(("S-TEXT-FRONT-MATTER", rel))


def check_data(root, errors):
    def err(code, rel):
        errors.append((code, rel))

    try:
        with open(os.path.join(root, "holders.csv"), encoding="utf-8", newline="") as f:
            hrows = list(csv.DictReader(f))
        holder_ids = set()
        for r in hrows:
            S.validate_holder_row(r)
            for code in S.text_flags(r["name"]):
                err(code, "holders.csv")
            if r["holder_id"] in holder_ids:
                raise S.SchemaError("duplicate holder")
            holder_ids.add(r["holder_id"])
    except (S.SchemaError, KeyError, OSError):
        err("S-HOLDERS", "holders.csv")
        holder_ids = None
    try:
        with open(os.path.join(root, "volunteer-queue.csv"), encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                S.validate_queue_row(r, holder_ids)
    except (S.SchemaError, KeyError, OSError):
        err("S-QUEUE", "volunteer-queue.csv")
    try:
        with open(os.path.join(root, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
        S.validate_index(idx)
        index_paths = {r["path"]: r for r in idx["requests"]}
    except (S.SchemaError, KeyError, ValueError, OSError, TypeError):
        err("S-INDEX", "index.json")
        index_paths = {}
    if not os.path.exists(os.path.join(root, "STATUS.md")):
        err("S-STATUS-MISSING", "STATUS.md")

    seen = set()
    letters = set()
    for rel in walk(root):
        if not rel.startswith("requests/"):
            continue
        m = re.match(r"^requests/([a-z]{2,3})/([a-z0-9-]+)\.(yaml|letter\.md)$", rel)
        if not m:
            err("S-REQUEST-PATH", rel)
            continue
        cc, rid, kind = m.groups()
        if kind == "letter.md":
            letters.add(rel)
            continue
        seen.add(rel)
        try:
            req = S.load_request(open(os.path.join(root, rel), encoding="utf-8").read())
            S.validate_request(req, holder_ids)
            for code in S.text_flags(req["summary"]):
                err(code, rel)
            if req["id"] != rid or req["jurisdiction"].split("-")[0] != cc:
                raise S.SchemaError("path")
            row = index_paths.get(rel)
            if row is None or any(row[k] != req[k] for k in ("jurisdiction", "holder_id", "state", "evidence", "last_changed")):
                raise S.SchemaError("index mismatch")
            if req["letter"]:
                lp = f"requests/{cc}/{req['letter']}"
                if not os.path.exists(os.path.join(root, lp)):
                    raise S.SchemaError("letter missing")
                letters.discard(lp)
                seen.add(lp)
            if req["text_ref"] and os.path.isdir(os.path.join(root, "texts")):
                if not os.path.exists(os.path.join(root, req["text_ref"])):
                    raise S.SchemaError("text_ref")
        except (S.SchemaError, KeyError, OSError, UnicodeDecodeError):
            err("S-REQUEST", rel)
    for lp in sorted(letters - seen):
        err("S-LETTER-ORPHAN", lp)
    for p in sorted(set(index_paths) - seen):
        err("S-INDEX-PATH", p)


def run(root):
    errors = []
    allowed = holder_emails(root)
    is_data = os.path.exists(os.path.join(root, "index.json"))
    for rel in walk(root):
        is_svg = is_data and rel == NUMBERS_SVG
        if not rel.endswith(S.ALLOWED_EXTENSIONS) and not is_svg:
            errors.append(("F-EXTENSION", rel))
            continue
        if not PATH_RE.match(rel):
            errors.append(("F-PATH-CHARS", rel))
        try:
            text = open(os.path.join(root, rel), encoding="utf-8").read()
        except UnicodeDecodeError:
            errors.append(("F-NOT-UTF8", rel))
            continue
        if is_svg and (not text.startswith("<svg ") or any(x in text.lower() for x in SVG_FORBIDDEN)):
            errors.append(("S-SVG", rel))
        for code in scan_file(rel, text, allowed):
            errors.append((code, rel))
        if rel.endswith(".letter.md") or (rel.startswith("texts/") and rel.endswith(".md")):
            for code in S.text_flags(text):
                errors.append((code, rel))
    check_texts(root, errors)
    if is_data:
        check_data(root, errors)
    return errors


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    errors = run(root)
    for code, rel in errors:
        print(f"{code} {rel}")
    print(f"check: {len(errors)} error(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
