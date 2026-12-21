"""Schema, YAML subset and pattern checks shared by export.py, check.py and gate.py.

Python 3 standard library only. Nothing here prints a matched value.
"""
import csv
import io
import json
import re
import unicodedata

SCHEMA_VERSION = 1

STATES = ("draft", "filed", "answered", "refused", "appealed", "closed")
EVIDENCE = ("none", "reported", "confirmed")
EVENT_KINDS = ("filed", "acknowledged", "answered", "refused", "appealed", "closed", "reported", "confirmed")
CHANNELS = ("email", "portal", "web-form", "post", "other")
FILED_BY = ("fred", "volunteer")
AVAILABILITY = ("none", "fred-files-first", "local-only")
FEE_RULES = ("unknown", "fee-possible")
LAWS = (
    "br-lai", "us-foia", "us-state-records", "gb-foia", "ie-foi", "ca-atia", "au-foi", "nz-oia",
    "eu-1049", "ar-27275", "mx-lgtaip", "cl-20285", "pe-27806", "co-1712", "uy-18381", "es-19-2013",
    "in-rti", "access-law", "voluntary", "unknown",
)
LANGUAGES = (
    "en", "pt", "es", "fr", "de", "it", "nl", "ru", "ja", "zh", "ko", "sv", "no", "da", "fi", "is",
    "pl", "cs", "sk", "hu", "ro", "bg", "uk", "el", "tr", "ar", "he", "et", "lv", "lt", "hr", "sl",
    "sr", "ca", "id", "th", "vi", "ka", "hy", "kk", "be", "ms", "fa", "und",
)

REQUEST_FIELDS = (
    "schema_version", "id", "jurisdiction", "holder_id", "law", "language", "channel", "filed_by",
    "date_filed", "legal_deadline", "state", "evidence", "last_checked", "last_changed", "summary",
    "text_ref", "letter", "outcome", "events",
)
OUTCOME_FIELDS = ("pages", "archive_url")
EVENT_FIELDS = ("date", "kind", "state")
INDEX_FIELDS = (
    "id", "path", "jurisdiction", "holder_id", "state", "evidence", "last_changed",
    "volunteer_issue", "availability", "claim_expires",
)
HOLDER_FIELDS = ("holder_id", "name", "jurisdiction", "public_contact", "source_url", "checked_at", "fee_rule")
QUEUE_FIELDS = ("id", "jurisdiction", "holder_id", "availability", "reason")

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
JURIS_RE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{1,3})?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
TEXT_REF_RE = re.compile(r"^texts/[a-z0-9-]+\.md$")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Hosts a published URL may point to: government, military, parliament, academic and
# intergovernmental suffixes, plus a short explicit list.
URL_HOST_SUFFIXES = (
    ".gov", ".mil", ".edu", ".int", ".europa.eu", ".police.uk", ".gov.uk", ".parliament.uk",
    ".nhs.uk", ".ac.uk", ".gc.ca", ".gov.au", ".govt.nz", ".gov.br", ".jus.br", ".leg.br",
    ".mil.br", ".gob.ar", ".gob.mx", ".gob.cl", ".gob.pe", ".gov.co", ".gub.uy", ".gouv.fr",
    ".bund.de", ".admin.ch", ".gov.ie", ".gov.in", ".go.jp", ".gov.tw", ".gov.ph", ".go.ke",
    ".gov.za", ".gov.hk", ".gov.je", ".gov.pt", ".gob.es", ".gov.it", ".gov.pl",
)
URL_HOSTS = ("www.stillalone.org", "stillalone.org", "github.com", "raw.githubusercontent.com")

ALLOWED_EXTENSIONS = (".md", ".yaml", ".csv", ".json", ".jsonl", ".py", ".sh", ".yml")


class SchemaError(ValueError):
    pass


# --------------------------------------------------------------------------- URLs

def clean_url(url):
    """Return scheme+host+path of an allowlisted https/http URL, or '' if not allowed."""
    m = re.match(r"^(https?)://([A-Za-z0-9.-]+)(/[^?#\s]*)?", (url or "").strip())
    if not m:
        return ""
    if "@" in url.split("?")[0].split("#")[0][: len(m.group(0))]:
        return ""
    host = m.group(2).lower()
    if not url_host_allowed(host):
        return ""
    path = m.group(3) or "/"
    # No ids in paths: drop any path segment holding a long digit run or a session token.
    if re.search(r"\d{6,}|;jsessionid|sessionid|token", path, re.I):
        path = "/"
    return f"{m.group(1)}://{host}{path}"


def url_host_allowed(host):
    host = host.lower()
    if host in URL_HOSTS:
        return True
    return any(host.endswith(s) or host == s.lstrip(".") for s in URL_HOST_SUFFIXES)


# --------------------------------------------------------------------------- YAML subset
# Every value is written as JSON on one line, which is valid YAML. The reader accepts only
# what the writer emits: no tags, anchors, block scalars or multi-line values.

def dump_request(req):
    keys = tuple(req.keys())
    if keys != REQUEST_FIELDS:
        raise SchemaError("field order")
    out = []
    for k in REQUEST_FIELDS:
        v = req[k]
        if k == "outcome":
            out.append("outcome:")
            for ok in OUTCOME_FIELDS:
                out.append(f"  {ok}: {json.dumps(v[ok], ensure_ascii=False)}")
        elif k == "events":
            if not v:
                out.append("events: []")
            else:
                out.append("events:")
                for e in v:
                    out.append("  - " + json.dumps({ek: e[ek] for ek in EVENT_FIELDS}, ensure_ascii=False))
        else:
            out.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    return "\n".join(out) + "\n"


def load_request(text):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    req = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([a-z_]+):(?: (.*))?$", line)
        if not m:
            raise SchemaError(f"line {i + 1}")
        key, raw = m.group(1), m.group(2)
        if key in req:
            raise SchemaError(f"duplicate {key}")
        if key == "outcome" and raw is None:
            sub = {}
            i += 1
            while i < len(lines) and lines[i].startswith("  ") and not lines[i].startswith("  - "):
                sm = re.match(r"^  ([a-z_]+): (.*)$", lines[i])
                if not sm:
                    raise SchemaError(f"line {i + 1}")
                sub[sm.group(1)] = _json_scalar(sm.group(2), i)
                i += 1
            req[key] = sub
            continue
        if key == "events" and raw is None:
            evs = []
            i += 1
            while i < len(lines) and lines[i].startswith("  - "):
                raw_e = lines[i][4:]
                if not raw_e.startswith("{"):
                    raise SchemaError(f"line {i + 1}")
                try:
                    e = json.loads(raw_e)
                except ValueError:
                    raise SchemaError(f"line {i + 1}")
                if not isinstance(e, dict):
                    raise SchemaError(f"line {i + 1}")
                evs.append(e)
                i += 1
            req[key] = evs
            continue
        if raw is None:
            raise SchemaError(f"line {i + 1}")
        if key == "events":
            if raw != "[]":
                raise SchemaError(f"line {i + 1}")
            req[key] = []
        else:
            req[key] = _json_scalar(raw, i)
        i += 1
    return req


def _json_scalar(raw, i):
    if raw.startswith(("!", "&", "*", "|", ">")):
        raise SchemaError(f"line {i + 1}")
    try:
        v = json.loads(raw)
    except ValueError:
        raise SchemaError(f"line {i + 1}")
    if isinstance(v, (dict, list, float, bool)):
        raise SchemaError(f"line {i + 1}")
    return v


# --------------------------------------------------------------------------- validation

def _date_or_empty(v, name):
    if v is None or v == "":
        return
    if not isinstance(v, str) or not DATE_RE.match(v):
        raise SchemaError(f"{name} not a date")


def _enum(v, allowed, name):
    if v not in allowed:
        raise SchemaError(f"{name} not allowed")


def _plain(v, name, maxlen=300, empty=True):
    if not isinstance(v, str):
        raise SchemaError(f"{name} not text")
    if not v and not empty:
        raise SchemaError(f"{name} empty")
    if len(v) > maxlen or "\n" in v or "\r" in v:
        raise SchemaError(f"{name} too long or multi-line")


def validate_request(req, holder_ids=None):
    if tuple(req.keys()) != REQUEST_FIELDS:
        raise SchemaError("fields differ from schema")
    if req["schema_version"] != SCHEMA_VERSION:
        raise SchemaError("schema_version")
    if not isinstance(req["id"], str) or not ID_RE.match(req["id"]) or len(req["id"]) > 64:
        raise SchemaError("id")
    if not isinstance(req["jurisdiction"], str) or not JURIS_RE.match(req["jurisdiction"]):
        raise SchemaError("jurisdiction")
    if not isinstance(req["holder_id"], str) or not ID_RE.match(req["holder_id"]):
        raise SchemaError("holder_id")
    if holder_ids is not None and req["holder_id"] not in holder_ids:
        raise SchemaError("holder_id unknown")
    _enum(req["law"], LAWS, "law")
    _enum(req["language"], LANGUAGES, "language")
    _enum(req["channel"], CHANNELS, "channel")
    _enum(req["filed_by"], FILED_BY, "filed_by")
    _enum(req["state"], STATES, "state")
    _enum(req["evidence"], EVIDENCE, "evidence")
    for k in ("date_filed", "legal_deadline", "last_checked", "last_changed"):
        _date_or_empty(req[k], k)
    _plain(req["summary"], "summary", 300, empty=False)
    if req["text_ref"] and not TEXT_REF_RE.match(req["text_ref"]):
        raise SchemaError("text_ref")
    expected_letter = f"{req['id']}.letter.md"
    if req["letter"] not in ("", expected_letter):
        raise SchemaError("letter")
    out = req["outcome"]
    if not isinstance(out, dict) or tuple(out.keys()) != OUTCOME_FIELDS:
        raise SchemaError("outcome")
    if out["pages"] is not None and (not isinstance(out["pages"], int) or out["pages"] < 0):
        raise SchemaError("outcome.pages")
    if out["archive_url"] is not None and out["archive_url"] != "":
        if clean_url(out["archive_url"]) != out["archive_url"]:
            raise SchemaError("outcome.archive_url")
    if not isinstance(req["events"], list):
        raise SchemaError("events")
    for e in req["events"]:
        if tuple(e.keys()) != EVENT_FIELDS:
            raise SchemaError("event fields")
        _date_or_empty(e["date"], "event.date")
        if not e["date"]:
            raise SchemaError("event.date empty")
        _enum(e["kind"], EVENT_KINDS, "event.kind")
        _enum(e["state"], STATES, "event.state")


def validate_holder_row(row):
    if tuple(row.keys()) != HOLDER_FIELDS:
        raise SchemaError("holders.csv header")
    if not ID_RE.match(row["holder_id"]):
        raise SchemaError("holder_id")
    _plain(row["name"], "name", 200, empty=False)
    if not JURIS_RE.match(row["jurisdiction"]):
        raise SchemaError("jurisdiction")
    pc = row["public_contact"]
    if pc:
        if pc.startswith("http"):
            if clean_url(pc) != pc:
                raise SchemaError("public_contact url")
        elif not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", pc):
            raise SchemaError("public_contact")
    if row["source_url"] and clean_url(row["source_url"]) != row["source_url"]:
        raise SchemaError("source_url")
    _date_or_empty(row["checked_at"], "checked_at")
    _enum(row["fee_rule"], FEE_RULES, "fee_rule")


def validate_queue_row(row, holder_ids=None):
    if tuple(row.keys()) != QUEUE_FIELDS:
        raise SchemaError("volunteer-queue.csv header")
    if not ID_RE.match(row["id"]):
        raise SchemaError("id")
    if not JURIS_RE.match(row["jurisdiction"]):
        raise SchemaError("jurisdiction")
    if not ID_RE.match(row["holder_id"]) or (holder_ids is not None and row["holder_id"] not in holder_ids):
        raise SchemaError("holder_id")
    _enum(row["availability"], AVAILABILITY[1:], "availability")
    _plain(row["reason"], "reason", 200, empty=False)


def validate_index(idx, request_ids=None):
    if tuple(idx.keys()) != ("schema_version", "generated_at", "requests"):
        raise SchemaError("index keys")
    if idx["schema_version"] != SCHEMA_VERSION:
        raise SchemaError("index schema_version")
    if not isinstance(idx["generated_at"], str) or not DATETIME_RE.match(idx["generated_at"]):
        raise SchemaError("generated_at")
    for row in idx["requests"]:
        if tuple(row.keys()) != INDEX_FIELDS:
            raise SchemaError("index row fields")
        if not ID_RE.match(row["id"]):
            raise SchemaError("index id")
        if not re.fullmatch(r"requests/[a-z]{2,3}/" + re.escape(row["id"]) + r"\.yaml", row["path"]):
            raise SchemaError("index path")
        if not JURIS_RE.match(row["jurisdiction"]) or not ID_RE.match(row["holder_id"]):
            raise SchemaError("index jurisdiction or holder")
        _enum(row["state"], STATES, "index state")
        _enum(row["evidence"], EVIDENCE, "index evidence")
        _date_or_empty(row["last_changed"], "index last_changed")
        if row["volunteer_issue"] is not None and not isinstance(row["volunteer_issue"], int):
            raise SchemaError("volunteer_issue")
        _enum(row["availability"], AVAILABILITY, "availability")
        _date_or_empty(row["claim_expires"], "claim_expires")


def csv_text(fields, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


# --------------------------------------------------------------------------- pattern check
# Codes only; callers print the code and the file path, never the text matched.

def _cpf_ok(d):
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def _cnpj_ok(d):
    if len(d) != 14 or d == d[0] * 14:
        return False
    for n, w in ((12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]), (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])):
        s = sum(int(d[i]) * w[i] for i in range(n))
        r = s % 11
        if (0 if r < 2 else 11 - r) != int(d[n]):
            return False
    return True


P_CPF_FMT = re.compile(r"(?<![\d.])\d{3}\.\d{3}\.\d{3}-\d{2}(?![\d])")
P_CNPJ_FMT = re.compile(r"(?<![\d.])\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
P_BARE11 = re.compile(r"(?<![\d.\-/])\d{11}(?![\d.\-/])")
P_BARE14 = re.compile(r"(?<![\d.\-/])\d{14}(?![\d.\-/])")
P_PHONE_INTL = re.compile(r"(?<![\w/])\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d){6,10}(?!\d)")
P_PHONE_BR = re.compile(r"\(\d{2}\)\s?9?\d{4}-?\d{4}(?!\d)|(?<![\d.\-/])\d{2}\s9?\d{4}-\d{4}(?!\d)")
P_PHONE_NANP = re.compile(r"(?<![\d.\-/])\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\d\-/])")
P_CEP = re.compile(r"(?<![\d.\-/])\d{5}-\d{3}(?![\d\-/])")
P_ZIP4 = re.compile(r"(?<![\d.\-/])\d{5}-\d{4}(?![\d\-/])")
P_UKPC = re.compile(r"\b(?:[A-Z]{1,2}\d[A-Z\d]?|[A-Z]{1,2}\d{2})\s\d[A-Z]{2}\b")
P_STREET_LATIN = re.compile(
    r"\b(?:rua|avenida|av\.|alameda|travessa|rodovia|estrada|calle|carrera|rue|boulevard)\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ý][\w.'-]+",
    re.I,
)
P_STREET_EN = re.compile(
    r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][\w.'-]+\s+){1,3}(?:street|st\.?|road|rd\.?|avenue|ave\.?|lane|ln\.?|drive|dr\.?|boulevard|blvd\.?|way|court|ct\.?|place|pl\.?)(?=[\s,.]|$)",
    re.I,
)
P_STREET_DE = re.compile(r"\b[A-ZÄÖÜ][\wäöüß-]+(?:straße|strasse|weg|platz|allee)\s+\d", re.U)


def pattern_hits(text, allowed_emails=(), street_exempt=False):
    """Return a sorted list of codes for shapes of personal data found in text."""
    codes = set()
    if P_CPF_FMT.search(text):
        codes.add("P-CPF")
    if P_CNPJ_FMT.search(text):
        codes.add("P-CNPJ")
    for m in P_BARE11.finditer(text):
        if _cpf_ok(m.group(0)):
            codes.add("P-CPF")
    for m in P_BARE14.finditer(text):
        if _cnpj_ok(m.group(0)):
            codes.add("P-CNPJ")
    if P_PHONE_INTL.search(text) or P_PHONE_BR.search(text) or P_PHONE_NANP.search(text):
        codes.add("P-PHONE")
    if not street_exempt:
        if P_CEP.search(text) or P_ZIP4.search(text) or P_UKPC.search(text):
            codes.add("P-POSTCODE")
        if P_STREET_LATIN.search(text) or P_STREET_EN.search(text) or P_STREET_DE.search(text):
            codes.add("P-STREET")
    allowed = {e.lower() for e in allowed_emails}
    for m in EMAIL_RE.finditer(text):
        e = m.group(0).lower().strip(".")
        if e in allowed or e.endswith("@stillalone.org"):
            continue
        codes.add("P-EMAIL")
    return sorted(codes)


# Latin letters that do not decompose under NFKD, folded to their base letters.
STROKE_LETTERS = str.maketrans({
    "\u00f8": "o", "\u00d8": "O", "\u0142": "l", "\u0141": "L", "\u0111": "d", "\u0110": "D",
    "\u0127": "h", "\u0126": "H", "\u0131": "i", "\u0167": "t", "\u0166": "T", "\u0180": "b",
    "\u0268": "i", "\u0289": "u", "\u01b6": "z", "\u01b5": "Z", "\u0251": "a", "\u00f0": "d",
    "\u00d0": "D", "\u00e6": "ae", "\u00c6": "AE", "\u0153": "oe", "\u0152": "OE", "\u00df": "ss",
    "\u00fe": "th", "\u00de": "TH",
})


def normalize_letters(text):
    """NFKC, no accents, stroke letters to their base letters, lower case, single spaces."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    t = t.translate(STROKE_LETTERS)
    t = t.lower()
    return re.sub(r"\s+", " ", t)


def digit_tokens(text):
    """Digit strings of each number-like token, with separators inside the token removed."""
    t = unicodedata.normalize("NFKC", text)
    return ["".join(ch for ch in m.group(0) if ch.isdigit()) for m in re.finditer(r"\d[\d\s.\-/()]*\d|\d", t)]


# --------------------------------------------------------------------------- free-text shapes
# Published free text (letters, texts, summaries, holder names) fails closed on shapes that hide
# or encode content. Codes only, as above.

# Cyrillic and Greek letters that look like Latin ones.
CONFUSABLES = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c",
    "т": "t", "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "ӏ": "l",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "У": "Y", "Х": "X", "І": "I", "Ј": "J", "Ѕ": "S",
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u",
    "χ": "x", "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M",
    "Ν": "N", "Ο": "O", "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
})
# Character references; a plain &amp; (not followed by another reference) passes.
T_ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][0-9A-Fa-f]{1,6}|(?!amp;(?![#A-Za-z]))[A-Za-z][A-Za-z0-9]{1,31});")
T_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")
# Quoted-printable: two escapes in a row or a soft line break; one x=AB in prose passes.
T_QP = re.compile(r"(?:=[0-9A-F]{2}){2,}|=\r?\n")
T_B64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/=])")
T_OBF_EMAIL = re.compile(
    r"[\[(]\s*(?:at|arroba|dot|ponto)\s*[\])]"
    r"|\b[\w.+-]+\s+(?:at|arroba)\s+[\w-]+(?:\s+(?:dot|ponto)\s+[a-z]{2,})+\b",
    re.I,
)


# Spectral lines (H\u03b1, H\u03b2): H and one Greek letter is the one mixed word allowed.
H_LINE = re.compile("H[\u03b1-\u03c9]")


def base64_like(tok):
    """A run that looks like base64: padded, or mixing upper case, lower case and digits."""
    return tok.endswith("=") or (re.search(r"[A-Z]", tok) and re.search(r"[a-z]", tok) and re.search(r"\d", tok))


def _script(ch):
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return ""
    for s in ("LATIN", "CYRILLIC", "GREEK", "ARMENIAN"):
        if name.startswith(s):
            return s
    return ""


def text_flags(text):
    """Codes for hidden or encoded content in published free text."""
    codes = set()
    if any(unicodedata.category(c) == "Cf" for c in text):
        codes.add("T-FORMAT")
    if any(c.isdigit() and not ("0" <= c <= "9") for c in text):
        codes.add("T-DIGITS")
    for word in re.findall(r"\w+", text):
        if not word.isascii():
            scripts = {_script(c) for c in word if c.isalpha()}
            if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK", "ARMENIAN"} and not H_LINE.fullmatch(word):
                codes.add("T-SCRIPT")
                break
    if T_ENTITY.search(text) or T_PERCENT.search(text) or T_QP.search(text):
        codes.add("T-ENCODED")
    if any(base64_like(m.group(0)) for m in T_B64.finditer(text)):
        codes.add("T-BASE64")
    if T_OBF_EMAIL.search(text):
        codes.add("T-EMAIL")
    return sorted(codes)
