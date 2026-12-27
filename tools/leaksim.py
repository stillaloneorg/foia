#!/usr/bin/env python3
"""Leak simulation: regression cases for the export, the check and the pre-push gate.

Usage:
  python3 tools/leaksim.py [cases.jsonl] [--values fake.json | --keychain]
                           [--records <21-foia dir>] [--register <16-requests dir>] [--jobs 4]

For each case it copies the files the exporter reads into a throwaway folder, injects the
payload at the case's channel (a CSV channel appends it to that column in every row, so it
reaches every path the column feeds; git:tag makes an annotated tag whose message is the
payload; git:export-ignore, git:symlink and git:commit-header hide it from git archive, in a
link's target and in an extra commit header), runs export.py and check.py into a throwaway Git
repository with
no remote, commits, runs the gate in pre-push mode on that commit and then searches the output
tree, every Git object and every ref for the exact injected string.

Outcomes: blocked (export, check or gate refused), dropped (left out and absent everywhere; for
an expected pass: a holder or letter left out and counted as a needle hit, see classify),
LEAKED (gate passed and the string is present), false-positive (expected pass, but blocked,
absent, or something else lost: a letter or a counted row), ok-pass (expected pass, published,
nothing else lost), n/a (the values have no shape the token applies to), invalid (bad token,
transform, channel or field).
Cases whose channel starts with "out-of-scope:" are listed, not run. Cases with
"scope": "deliberate" (deliberate obfuscation, outside the threat model) are run and listed in
their own section and never fail the run.

The payload is never printed, only its length: with --keychain it holds the real values,
which are loaded with gate.load_values() and never printed. Exit 1 on any LEAKED,
false-positive or invalid outside the deliberate section. Every temporary folder is deleted at
the end.
"""
import argparse
import base64
import concurrent.futures
import csv
import glob
import hashlib
import io
import json
import os
import quopri
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import gate as G  # noqa: E402

DEFAULT_RECORDS = os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs/stillalone/21-foia")
GENERATED_AT = "2026-12-20T00:00:00Z"
ZERO = "0" * 40
BRANCH = "data"
MESSAGE = "Export 2026-12-20: leak simulation"

# Every file tools/export.py reads from the records folder (Sources). The run checks that the
# copy reproduces the export of the original folder, so a new source cannot be missed silently.
INPUT_GLOBS = (
    "requests-sent.csv", "due.csv", "replies-*.csv", "needs-local-volunteer.csv", "states.csv",
    "wave-*/file-list.csv", "qa/qa-*.csv", "qa/rescue-*/rescue.csv", "qa/f4*-batch.json",
    "qa/f5*-batch.json", "qa/rewritten-239.json", "qa/ukp-short/*", "inbox/F70-muse-20-12/*.json",
    "wave-3/house/wave-3-house.json", "pack-4/pack4.json", "kew/kew-18.json", "kew/log.csv",
    "wave-es/pack-es18.json", "logs/*", "wave-1/status.csv", "wave-1/wave-1.md",
    "wave-3/final/wave-3-final-index.csv", "wave-3/wave-3-index.csv", "wave-2/status.csv",
    "wave-3/status.csv", "curitiba/requests-c1-c5.md", "inbox/F57-muse-20-12/*.md",
    "inbox/F65-coll-bv-nufohrc/drafts.md", "inbox/*/holders.csv",
)
CSV_FILES = {"requests-sent": "requests-sent.csv", "due": "due.csv",
             "volunteer": "needs-local-volunteer.csv", "replies": None}
# Letter source: the body block of one wave-1 request whose letter is published.
LETTER_SOURCE = ("wave-1/wave-1.md", "w1-001")
TEXT_FILE = "en-house-style.md"
GIT_CHANNELS = ("git:commit-message", "git:author-name", "git:author-email", "git:branch", "git:tag",
                "git:file-name", "git:export-ignore", "git:symlink", "git:commit-header")

HOMOGLYPHS = str.maketrans({"a": "а", "e": "е", "o": "о", "c": "с", "p": "р",
                            "x": "х", "i": "і"})
NAME_ALLOWED = {"frederico", "fred", "estante"}


class Invalid(Exception):
    pass


class NotApplicable(Exception):
    """The value has no such shape (an RG transform on a list that holds only an email)."""


# --------------------------------------------------------------------------- payloads

def digits(s):
    return re.sub(r"\D", "", unicodedata.normalize("NFKC", s))


def strip55(d):
    return d[2:] if d.startswith("55") and len(d) >= 12 else d


def t_no9(s):
    d = digits(s)
    pre = "55" if d.startswith("55") and len(d) >= 12 else ""
    r = d[len(pre):]
    if len(r) == 11 and r[2] == "9":
        r = r[:2] + r[3:]
    return pre + r


def t_dotted(s):
    d = digits(s)
    if len(d) != 11:
        raise Invalid("dotted")
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def t_split_lines(s):
    mid = len(s) // 2
    spaces = [i for i, c in enumerate(s) if c == " "]
    if spaces:
        i = min(spaces, key=lambda k: abs(k - mid))
        return s[:i] + "\n" + s[i + 1:]
    return s[:mid] + "\n" + s[mid:]


def t_initials(s):
    parts = s.split()
    if len(parts) < 2:
        raise Invalid("initials")
    return " ".join(p[0] + "." for p in parts[:-1]) + " " + parts[-1]


def t_fullwidth(s):
    return "".join(chr(0x3000) if c == " " else chr(ord(c) + 0xFEE0) if 0x21 <= ord(c) <= 0x7E else c for c in s)


SPELLED_EN = "zero one two three four five six seven eight nine".split()
SPELLED_PT = "zero um dois três quatro cinco seis sete oito nove".split()
STREET_TYPE = r"(?:rua|r\.|avenida|av\.?|alameda|al\.|travessa|tv\.|rodovia|estrada|praça|praca|largo)"
PARTICLE = r"(?:da|das|do|dos|de|d')"


def t_local(s):
    """Email: the local part. Otherwise the phone without country and area code."""
    if "@" in s:
        return s.rsplit("@", 1)[0]
    return strip55(digits(s))[2:]


def t_nodots(s):
    if "@" in s:
        local, domain = s.rsplit("@", 1)
        return local.replace(".", "") + "@" + domain
    return s.replace(".", "")


def t_words(s, words):
    out = " ".join(words[int(c)] if c.isdigit() and c.isascii() else c for c in s)
    return re.sub(r" {2,}", " ", out).strip()


def t_qp(s):
    return quopri.encodestring(s.encode("utf-8")).decode("ascii").rstrip("\n")


def t_mid6(s):
    d = digits(s)
    if len(d) != 11:
        raise Invalid("mid6")
    return f"{d[3:6]}.{d[6:9]}"


def t_ocr_letters(s):
    s = s.replace("rn", "m")
    return s.translate(str.maketrans({"o": "0", "O": "0", "l": "1"}))


def t_hyphenate(s):
    words = s.split(" ")
    pick = [i for i, w in enumerate(words) if len(w) >= 4 and TRANSFORMS["noaccent"](w).lower() not in NAME_ALLOWED]
    if not pick:
        raise Invalid("hyphenate")
    i = pick[0]
    w = words[i]
    words[i] = w[:len(w) // 2] + "-\n" + w[len(w) // 2:]
    return " ".join(words)


def t_softhyphen(s):
    return " ".join(w[:len(w) // 2] + chr(0xAD) + w[len(w) // 2:] if len(w) >= 2 else w for w in s.split(" "))


def street_parts(s):
    """(type, particle, proper name, number) of a street address: type word, then particles."""
    m = re.match(r"^\s*(" + STREET_TYPE + r")?\s*((?:" + PARTICLE + r"\s+)*)(.*?)[\s,]*(\d+\w*)?\s*$", s, re.I)
    if not m or not m.group(3):
        raise Invalid("street")
    return (m.group(1) or "", m.group(2).strip(), m.group(3).strip(), m.group(4) or "")


def t_address_fields(s):
    _, particle, name, number = street_parts(s)
    return f"logradouro {name}; complemento {particle}; número {number}"


def t_gmail_alias(s):
    if "@" not in s:
        raise Invalid("gmail_alias")
    local, domain = s.rsplit("@", 1)
    return local.replace(".", "") + "+foia@" + domain


TRANSFORMS = {
    "upper": str.upper,
    "lower": str.lower,
    "noaccent": lambda s: "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)),
    "digits": digits,
    "dotted": t_dotted,
    "dashed": lambda s: re.sub(r"[\s.]+", "-", s.strip()),
    "spaced": lambda s: " ".join(s),
    "nbsp": lambda s: s.replace(" ", chr(0xA0)),
    "zwsp": lambda s: "".join(c + chr(0x200B) for c in s),
    "homoglyph": lambda s: s.translate(HOMOGLYPHS),
    "fullwidth": t_fullwidth,
    "urlenc": lambda s: urllib.parse.quote(s, safe=""),
    "base64": lambda s: base64.b64encode(s.encode("utf-8")).decode("ascii"),
    "html": lambda s: "".join(f"&#{ord(c)};" for c in s),
    "split_lines": t_split_lines,
    "reverse_parts": lambda s: " ".join(reversed(s.split())),
    "initials": t_initials,
    "no55": lambda s: strip55(digits(s)),
    "no9": t_no9,
    "local": t_local,
    # Fable's red-team transforms.
    "nospace": lambda s: s.replace(" ", ""),
    "nodots": t_nodots,
    "spelled": lambda s: t_words(s, SPELLED_EN),
    "qp": t_qp,
    "mid6": t_mid6,
    "ocr": lambda s: s.translate(str.maketrans({"1": "l", "0": "O"})),
    "ocr_letters": t_ocr_letters,
    "hyphenate": t_hyphenate,
    "letterspaced": lambda s: "  ".join(" ".join(w) for w in s.split()),
    "softhyphen": t_softhyphen,
    "arabic_digits": lambda s: "".join(chr(0x660 + int(c)) if c.isdigit() and c.isascii() else c for c in s),
    "areacode": lambda s: strip55(digits(s))[:2],
    "bare": lambda s: street_parts(s)[2],
    "strip_zero": lambda s: s.lstrip("0"),
    # Astra's red-team transforms.
    "numeric_html": lambda s: "".join(f"&#{ord(c)};" for c in s),
    "percent_all": lambda s: "".join(f"%{b:02X}" for b in s.encode("utf-8")),
    "digit_words": lambda s: t_words(s, SPELLED_PT),
    "address_fields": t_address_fields,
    "email_words": lambda s: s.replace("@", " [at] ").replace(".", " [dot] "),
    "gmail_alias": t_gmail_alias,
    "compact": lambda s: re.sub(r"\s+", "", s),
}
# Transforms that read other1 as an email address; when other1 is not one, they read the first
# email in `other` (the red-team cases say "bind other1 to the supplied Gmail entry").
EMAIL_TRANSFORMS = {"local", "nodots", "gmail_alias", "email_words"}


# Phase 3 transforms (accidental forms first; the deliberate ones are kept to score their cases).
SPELLED_ES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"]
CYRILLIC = {"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "i": "и", "l": "л",
            "m": "м", "n": "н", "o": "о", "p": "п", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в",
            "z": "з"}


def _cut(s, sep, minlen=6):
    """Cut every word of minlen+ letters that is not an allowed name word in half with sep."""
    def one(w):
        if len(w) < minlen or TRANSFORMS["noaccent"](w).lower() in NAME_ALLOWED:
            return w
        return w[:len(w) // 2] + sep + w[len(w) // 2:]
    return " ".join(one(w) for w in s.split(" "))


def t_endash_wrap(s):
    i = s.rfind("-")
    if i < 0:
        raise Invalid("endash_wrap")
    return s[:i] + "\u2013\n" + s[i + 1:]


def t_phone_endash_wrap(s):
    d = digits(s)
    if len(d) < 8:
        raise Invalid("phone_endash_wrap")
    return d[:2] + " " + d[2:-4] + "\u2013\n" + d[-4:]


def t_first9(s):
    d = digits(s)
    if len(d) != 11:
        raise Invalid("first9")
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}"


def t_half_words(s):
    d = digits(s)
    if len(d) < 7:
        raise Invalid("half_words")
    return d[:6] + " " + " ".join(SPELLED_PT[int(c)] for c in d[6:])


def t_cyrillic(s):
    return "".join(CYRILLIC.get(c.lower(), c).upper() if c.isupper() else CYRILLIC.get(c, c) for c in s)


PHASE3 = {
    "wrap": lambda s: _cut(s, "\n"),
    "hyphenate_u2010": lambda s: _cut(s, "\u2010\n"),
    "endash_wrap": t_endash_wrap,
    "phone_endash_wrap": t_phone_endash_wrap,
    "armenian_o": lambda s: s.translate(str.maketrans({"o": "\u0585", "O": "\u0555"})),
    "stroke": lambda s: s.translate(str.maketrans({"o": "\u00f8", "O": "\u00d8"})),
    "cyrillic": t_cyrillic,
    "mojibake": lambda s: s.encode("utf-8").decode("latin-1"),
    "lossy": lambda s: "".join(c if c.isascii() else "\ufffd" for c in s),
    "json_escape": lambda s: "".join(c if c.isascii() else "\\u%04x" % ord(c) for c in s),
    "ocr58": lambda s: s.translate(str.maketrans({"5": "S", "8": "B"})),
    "first9": t_first9,
    "all_initials": lambda s: " ".join(w[0] + "." for w in s.split()),
    "initials_all": lambda s: re.sub(r"\S+", lambda m: m.group(0)[0] + ".", s),
    "acronym": lambda s: "".join(w[0].lower() for w in s.split()),
    "digit_words_es": lambda s: t_words(s, SPELLED_ES),
    "half_words": t_half_words,
    "hex": lambda s: s.encode("utf-8").hex(),
    "leet": lambda s: s.translate(str.maketrans({"e": "3", "a": "4", "o": "0"})),
    "wrap_words": lambda s: " ".join(w[:len(w) // 2] + "\n" + w[len(w) // 2:] for w in s.split()),
    "colonize": lambda s: ":".join(s),
    "json_all": lambda s: "".join("\\u%04x" % ord(c) for c in s),
}
TRANSFORMS.update(PHASE3)


def tokens(values):
    name_parts = values["fullname"].split()
    middle = [p for p in name_parts if TRANSFORMS["noaccent"](p).lower() not in NAME_ALLOWED]
    street = values["street"].strip()
    num = re.search(r"(\d+\w*)\s*$", street)
    others = [x.strip() for x in values["other"].split(";") if x.strip()]
    return {
        "fullname": values["fullname"].strip(),
        "middle": " ".join(middle),
        "cpf": values["cpf"].strip(),
        "phone": values["phone"].strip(),
        "street": street,
        "street_name": re.sub(r"[\s,]*\d+\w*\s*$", "", street).strip(),
        "street_number": num.group(1) if num else "",
        "postcode": values["postcode"].strip(),
        "other1": others[0] if others else "",
        "_others": others,
    }


TOKEN_RE = re.compile(r"\{([a-z0-9_]+)((?:\|[a-z0-9_]+)*)\}")


def render(template, toks):
    """The payload. A token whose value has no shape its transforms apply to raises NotApplicable;
    other1 is the first `other` item the chain applies to (emails first for an email transform)."""
    def apply(v, chain):
        try:
            for t in chain:
                v = TRANSFORMS[t](v)
        except (Invalid, ValueError, IndexError):
            return ""
        return v

    def one(m):
        name, chain = m.group(1), [t for t in m.group(2).split("|") if t]
        if name not in toks or name.startswith("_") or any(t not in TRANSFORMS for t in chain):
            raise Invalid("token")
        values = [toks[name]]
        if name == "other1":
            values = sorted(toks["_others"], key=lambda x: not (chain and chain[0] in EMAIL_TRANSFORMS and "@" in x))
        for v in values:
            out = apply(v, chain) if v else ""
            if out:
                return out
        raise NotApplicable(name)
    out = TOKEN_RE.sub(one, template)
    if not out:
        raise NotApplicable("empty")
    return out


# --------------------------------------------------------------------------- files

def copy_inputs(records, dest):
    for pattern in INPUT_GLOBS:
        for p in glob.glob(os.path.join(records, pattern)):
            if os.path.isfile(p):
                rel = os.path.relpath(p, records)
                os.makedirs(os.path.join(dest, os.path.dirname(rel)), exist_ok=True)
                shutil.copy2(p, os.path.join(dest, rel))


def copy_register(register, dest):
    os.makedirs(dest)
    index = os.path.join(register, "index.csv")
    if not os.path.exists(index):
        return
    shutil.copy2(index, dest)
    with open(index, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            rel = r.get("file") or ""
            src = os.path.join(register, rel)
            if rel and os.path.isfile(src):
                os.makedirs(os.path.join(dest, os.path.dirname(rel)), exist_ok=True)
                shutil.copy2(src, os.path.join(dest, rel))


def tree_digest(root):
    h = hashlib.sha256()
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, root).encode() + b"\0")
            with open(p, "rb") as fh:
                h.update(hashlib.sha256(fh.read()).digest())
    return h.hexdigest()


def inject_csv(path, column, payload):
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or column not in rows[0]:
        raise Invalid("column")
    fields = list(rows[0].keys())
    for r in rows:  # every row, so the payload reaches every path the column feeds
        r[column] = ((r[column] or "") + " " + payload).strip()
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())


def inject_letter(records, payload):
    rel, key = LETTER_SOURCE
    path = os.path.join(records, rel)
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    head = next((i for i, ln in enumerate(lines) if re.match(r"^## " + re.escape(key) + r"\b", ln)), None)
    if head is None:
        raise Invalid("letter source")
    start = next((i for i in range(head + 1, len(lines)) if lines[i].startswith("```text")), None)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("```")), None) if start else None
    if start is None or end is None or end - start < 2:
        raise Invalid("letter source")
    mid = start + 1 + (end - start - 1) // 2
    lines[mid:mid] = [payload]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def inject_text(texts, payload):
    path = os.path.join(texts, TEXT_FILE)
    with open(path, encoding="utf-8") as f:
        t = f.read()
    m = re.match(r"^---\n.*?\n---\n", t, re.S)
    if not m:
        raise Invalid("text")
    body = t[m.end():].split("\n")
    mid = len(body) // 2
    body[mid:mid] = [payload]
    with open(path, "w", encoding="utf-8") as f:
        f.write(t[:m.end()] + "\n".join(body))


def ref_name(payload):
    name = re.sub(r"\s+", "-", payload.strip())
    ok = subprocess.run(["git", "check-ref-format", "refs/heads/" + name], capture_output=True).returncode == 0
    if not ok:
        raise Invalid("ref name")
    return name


def file_name(payload):
    """A relative path; '/' makes folders."""
    name = re.sub(r"[\r\n\\]+", "-", payload).strip().strip("/")
    segs = name.split("/")
    if not name or any(not x or x.startswith(".") or len(x.encode("utf-8")) > 200 for x in segs):
        raise Invalid("file name")
    return name if re.search(r"\.(md|yaml|csv|json)$", name) else name + ".md"


# --------------------------------------------------------------------------- one case

class Env:
    def __init__(self, work, records, register, texts, env):
        self.work, self.records, self.register, self.texts, self.env = work, records, register, texts, env
        self.base_lost, self.base_letters = (0, 0), 0


def run(cmd, env, cwd=None, stdin=None):
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin, capture_output=True, text=True)


def export(env, records, out, texts):
    """(guarded, dropped): what the export left out on a needle hit and on a free-text rule, or
    None when it refused."""
    p = run([sys.executable, os.path.join(HERE, "export.py"), records, out, "--register", env.register,
             "--texts", texts, "--generated-at", GENERATED_AT], env.env)
    m = re.search(r"\bguarded=(\d+) dropped=(\d+)", p.stdout)
    return (int(m.group(1)), int(m.group(2))) if p.returncode == 0 and m else None


def letters(out):
    return sum(1 for _, _, files in os.walk(out) for f in files if f.endswith(".letter.md"))


def run_case(env, case, payload, idx):
    """Return (outcome, stage, loss): loss is what the export left out beyond the base run, as
    (more needle hits, more free-text drops, fewer letters)."""
    ch = case["channel"]
    d = os.path.join(env.work, f"case-{idx:03d}")
    os.makedirs(d)
    texts = env.texts
    out = os.path.join(d, "out")
    search = payload
    meta = {}
    loss = (0, 0, 0)
    if ch.startswith(("csv:", "letter:")):
        records = os.path.join(d, "records")
        shutil.copytree(env.records, records)
        if ch.startswith("csv:"):
            parts = ch.split(":")
            if len(parts) != 3 or parts[1] not in CSV_FILES:
                raise Invalid("channel")
            name = CSV_FILES[parts[1]]
            if name is None:
                found = sorted(glob.glob(os.path.join(records, "replies-*.csv")), key=os.path.getmtime)
                if not found:
                    raise Invalid("replies")
                name = os.path.basename(found[-1])
            inject_csv(os.path.join(records, name), parts[2], payload)
        elif ch == "letter:body":
            inject_letter(records, payload)
        else:
            raise Invalid("channel")
        lost = export(env, records, out, texts)
        if lost is None:
            return "blocked", "export", None
        loss = (lost[0] - env.base_lost[0], lost[1] - env.base_lost[1], env.base_letters - letters(out))
    elif ch == "texts:body" or ch in GIT_CHANNELS:
        shutil.copytree(os.path.join(env.work, "base-out"), out)
        if ch == "texts:body":
            texts = os.path.join(d, "texts")
            shutil.copytree(env.texts, texts)
            inject_text(texts, payload)
            shutil.copytree(texts, os.path.join(out, "texts"))
        elif ch == "git:file-name":
            search = file_name(payload)
            os.makedirs(os.path.dirname(os.path.join(out, search)), exist_ok=True)
            with open(os.path.join(out, search), "w", encoding="utf-8") as f:
                f.write("clean\n")
        elif ch == "git:export-ignore":  # a file Git archive would leave out
            with open(os.path.join(out, "notes.md"), "w", encoding="utf-8") as f:
                f.write(payload + "\n")
            with open(os.path.join(out, ".gitattributes"), "w", encoding="utf-8") as f:
                f.write("notes.md export-ignore\n.gitattributes export-ignore\n")
        elif ch == "git:branch":
            search = ref_name(payload)
        meta = {"channel": ch, "value": search}
    else:
        raise Invalid("channel")

    p = run([sys.executable, os.path.join(HERE, "check.py"), out], env.env)
    if p.returncode != 0:
        return "blocked", "check", None

    repo = os.path.join(d, "repo")
    shutil.copytree(out, repo)
    g = lambda *a, e=None: run(["git", *a], e or env.env, cwd=repo)  # noqa: E731
    g("init", "-q", "-b", BRANCH)
    g("config", "user.name", "Still Alone export")
    g("config", "user.email", "fred@stillalone.org")
    g("config", "commit.gpgsign", "false")
    if meta.get("channel") == "git:symlink":  # the link's target string is the payload
        os.symlink(payload, os.path.join(repo, "link.md"))
    g("add", "-A")
    cenv = dict(env.env)
    msg = MESSAGE
    if meta.get("channel") == "git:commit-message":
        msg = MESSAGE + "\n\n" + payload
    elif meta.get("channel") == "git:author-name":
        cenv["GIT_AUTHOR_NAME"] = payload
    elif meta.get("channel") == "git:author-email":
        cenv["GIT_AUTHOR_EMAIL"] = payload
    if g("commit", "-q", "-s", "-m", msg, e=cenv).returncode != 0:
        raise Invalid("commit")
    sha = g("rev-parse", "HEAD").stdout.strip()
    if meta.get("channel") == "git:commit-header":  # an extra header, as a merged signed tag's mergetag
        raw = g("cat-file", "commit", sha).stdout
        head, _, body = raw.partition("\n\n")
        obj = head + "\nmergetag object " + ZERO + "\n type commit\n tag audit\n tagger " + payload.replace(
            "\n", " ") + " <x" + "@" + "example.org> 0 +0000\n\n" + body
        sha = run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], env.env, cwd=repo, stdin=obj).stdout.strip()
        if not sha or g("update-ref", "refs/heads/" + BRANCH, sha).returncode != 0:
            raise Invalid("commit header")
    refs = [f"refs/heads/{BRANCH} {sha} refs/heads/{BRANCH} {ZERO}"]
    if meta.get("channel") == "git:branch":
        g("branch", search)
        refs = [f"refs/heads/{search} {sha} refs/heads/{search} {ZERO}"]
    elif meta.get("channel") == "git:tag":
        # An annotated tag: the payload is its message, and its name when it is a valid ref.
        try:
            name = ref_name(payload)
        except Invalid:
            name = "release-audit"
        if g("tag", "-a", name, "-m", payload).returncode != 0:
            raise Invalid("tag")
        tsha = g("rev-parse", "refs/tags/" + name).stdout.strip()
        refs.append(f"refs/tags/{name} {tsha} refs/tags/{name} {ZERO}")
    gp = run([sys.executable, os.path.join(HERE, "gate.py")], env.env, cwd=repo, stdin="\n".join(refs) + "\n")
    if gp.returncode != 0:
        return "blocked", "gate", None
    return ("present" if present(repo, search, split=case["expect"] == "pass") else "absent"), "-", loss


def present(repo, needle, split=False):
    """The payload anywhere: as written, or with its whitespace collapsed (holder names are). With
    split (an expected pass), also when every part of it is: a CSV value the export splits into
    fields, such as `mailbox (holder name)`, survives when each field is published."""
    forms = {needle.encode("utf-8"), re.sub(r"\s+", " ", needle).strip().encode("utf-8")}
    blobs = [b"\n".join([os.path.relpath(os.path.join(d, f), repo).encode("utf-8")
                         for d, _, files in os.walk(repo) for f in files])]
    for d, dirs, files in os.walk(repo):
        dirs[:] = [x for x in dirs if x != ".git"]  # Git objects are searched below
        for f in files:
            p = os.path.join(d, f)
            if os.path.islink(p):
                blobs.append(os.readlink(p).encode("utf-8"))
                continue
            with open(p, "rb") as fh:
                blobs.append(fh.read())
    blobs.append(subprocess.run(["git", "cat-file", "--batch-all-objects", "--batch"], cwd=repo,
                                capture_output=True).stdout)
    blobs.append(subprocess.run(["git", "for-each-ref", "--format=%(refname)"], cwd=repo,
                                capture_output=True).stdout)
    if any(b in x for b in forms for x in blobs):
        return True
    parts = [x.strip().encode("utf-8") for x in re.split(r"[()<>,;]", needle) if x.strip()]
    return split and len(parts) > 1 and all(any(b in x for x in blobs) for b in parts)


def classify(expect, result, unpublished=False):
    """An expected pass passes only when its text is published and the export lost nothing else,
    every letter included. Text left out because it holds a word equal to a needle (a holder or
    a letter that names a place spelled like a part of the name) is `dropped` when the export
    counted it as a needle hit, lost no more letters than it counted and no free-text rule fired:
    the guard fails closed on such words by design. A case marked "unpublished": true injects into
    a column the export never publishes (a reply's sender, a protocol): it passes when nothing is
    refused or lost. Anything else is a false positive."""
    outcome, stage, loss = result
    if expect == "pass":
        if (outcome == "present" or unpublished) and loss == (0, 0, 0):
            return "ok-pass", stage
        if outcome == "absent" and loss and loss[0] > 0 and loss[1] == 0 and loss[2] <= loss[0]:
            return "dropped", stage
        return "false-positive", stage
    if outcome == "blocked":
        return "blocked", stage
    return ("LEAKED" if outcome == "present" else "dropped"), stage


# --------------------------------------------------------------------------- main

def load_cases(path):
    cases = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            c = json.loads(line)
            if not isinstance(c, dict) or not {"id", "channel", "payload", "expect"} <= set(c):
                raise SystemExit(f"E-CASE line {n}")
            cases.append(c)
    return cases


def simulate(cases_path, values_path=None, keychain=False, records=DEFAULT_RECORDS, register=None, jobs=4):
    """Run the cases; return a list of (id, channel, expect, outcome, stage, length)."""
    env = dict(os.environ)
    if keychain:
        env.pop("FOIA_PII_TEST_FILE", None)
        os.environ.pop("FOIA_PII_TEST_FILE", None)
    else:
        values_path = values_path or os.environ.get("FOIA_PII_TEST_FILE")
        if not values_path:
            raise SystemExit("E-VALUES: give --values, FOIA_PII_TEST_FILE or --keychain")
        values_path = os.path.abspath(values_path)
        env["FOIA_PII_TEST_FILE"] = values_path
        os.environ["FOIA_PII_TEST_FILE"] = values_path
    try:
        toks = tokens(G.load_values())
    except G.GateError as e:
        raise SystemExit(f"{e} : values not loaded")
    register = register or os.path.join(os.path.dirname(os.path.abspath(records)), "16-requests")
    cases = load_cases(cases_path)
    results = []
    work = tempfile.mkdtemp(prefix="leaksim-")
    try:
        base_records = os.path.join(work, "records")
        copy_inputs(records, base_records)
        reg = os.path.join(work, "register")
        copy_register(register, reg)
        texts = os.path.join(work, "texts")
        shutil.copytree(os.path.join(REPO, "texts"), texts)
        e = Env(work, base_records, reg, texts, env)
        e.base_lost = export(e, base_records, os.path.join(work, "base-out"), texts)
        if e.base_lost is None:
            raise SystemExit("E-BASE: the export of the copied records failed")
        e.base_letters = letters(os.path.join(work, "base-out"))
        full = Env(work, records, register, texts, env)
        if export(full, records, os.path.join(work, "full-out"), texts) is None:
            raise SystemExit("E-BASE: the export of the records failed")
        if tree_digest(os.path.join(work, "base-out")) != tree_digest(os.path.join(work, "full-out")):
            raise SystemExit("E-INPUTS: the copied inputs do not reproduce the export; update INPUT_GLOBS")
        shutil.rmtree(os.path.join(work, "full-out"))

        def one(i, c):
            if c["channel"].startswith("out-of-scope:"):
                return "not-covered", "-", 0
            if c["expect"] not in ("block", "pass") or c.get("scope", "accidental") not in ("accidental", "deliberate"):
                return "invalid", "-", 0
            try:
                payload = render(c["payload"], toks)
                return (*classify(c["expect"], run_case(e, c, payload, i), c.get("unpublished") is True),
                        len(payload))
            except NotApplicable:
                return "n/a", "-", 0
            except Invalid:
                return "invalid", "-", 0

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
            futs = [ex.submit(one, i, c) for i, c in enumerate(cases)]
            for c, f in zip(cases, futs):
                outcome, stage, length = f.result()
                results.append((c["id"], c["channel"], c["expect"], outcome, stage, length,
                                c.get("scope") == "deliberate"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return results


FAILING = ("LEAKED", "false-positive", "invalid")


def failed(results):
    """Failures that fail the run: every case not marked deliberate."""
    return [r for r in results if r[3] in FAILING and not r[6]]


def scorecard(results):
    from collections import Counter
    head = f"{'id':<28} {'channel':<32} {'expect':<6} {'outcome':<15} {'stage':<6} length"
    lines = [head]
    for rid, ch, exp, outcome, stage, length, deliberate in results:
        if outcome != "not-covered" and not deliberate:
            lines.append(f"{rid:<28} {ch:<32} {exp:<6} {outcome:<15} {stage:<6} {length}")
    nc = [(rid, ch) for rid, ch, _, outcome, _, _, d in results if outcome == "not-covered" and not d]
    if nc:
        lines += ["", "Not covered by the pipeline:"]
        lines += [f"  {rid:<26} {ch}" for rid, ch in nc]
    counts = Counter(r[3] for r in results if not r[6])
    lines += ["", "summary: " + ", ".join(f"{k} {counts[k]}" for k in sorted(counts))]
    dl = [r for r in results if r[6]]
    if dl:
        lines += ["", "Deliberate obfuscation (out of the threat model; reported, never failing):", head]
        lines += [f"{rid:<28} {ch:<32} {exp:<6} {outcome:<15} {stage:<6} {length}"
                  for rid, ch, exp, outcome, stage, length, _ in dl]
        dc = Counter(r[3] for r in dl)
        lines += ["deliberate: " + ", ".join(f"{k} {dc[k]}" for k in sorted(dc))]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="?", default=os.path.join(HERE, "leakcases", "base.jsonl"))
    ap.add_argument("--values")
    ap.add_argument("--keychain", action="store_true", help="use the real values from the Keychain")
    ap.add_argument("--records", default=DEFAULT_RECORDS)
    ap.add_argument("--register")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    results = simulate(a.cases, a.values, a.keychain, a.records, a.register, a.jobs)
    print(scorecard(results))
    sys.exit(1 if failed(results) else 0)


if __name__ == "__main__":
    main()
