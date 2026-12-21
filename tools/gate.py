#!/usr/bin/env python3
"""Pre-push gate. Refuses a push that carries the founder's personal data.

As a pre-push hook (installed by tools/install-hooks.sh) it reads the refs being pushed on
stdin. It can also check a folder: python3 tools/gate.py --dir <folder>.

(1) Exact match against the private list in the macOS Keychain, read with
    `cred get stillalone/foia-pii/prod/<key>` for the keys below. For tests only,
    FOIA_PII_TEST_FILE names a JSON file of fake values that replaces the Keychain.
(2) The same pattern check as CI (tools/check.py).

It checks every entry of every pushed commit's tree (read with git ls-tree and cat-file, so
export-ignore hides nothing; any mode but a regular file is refused), every commit and tag object
whole (every header, with the free-text rules of schema.text_flags) and the branch and tag names.
If any value cannot be loaded (cred has 20 seconds) the push is refused. Output is codes and Git
blob ids only; no value, no path and no matched text is ever printed.
"""
import base64
import hashlib
import html
import json
import os
import quopri
import re
import subprocess
import sys
import tempfile
import unicodedata
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schema as S  # noqa: E402
import check as C  # noqa: E402

KEYS = ("cpf", "phone", "street", "postcode", "fullname", "other")
CRED_PATH = "stillalone/foia-pii/prod/{}"
ALLOWED_NAME_WORDS = {"fred", "frederico", "estante"}
ZERO = "0" * 40
# Fixed, non-personal addresses allowed in commit metadata only (the co-author trailer).
META_EMAILS = ("noreply" + "@" + "anthropic.com", "noreply" + "@" + "github.com")
META_ALLOWED_RE = re.compile(r"[A-Za-z0-9._+-]+" + "@" + r"users\.noreply\.github\.com\b", re.I)


class GateError(Exception):
    pass


# --------------------------------------------------------------------------- values

def load_values():
    test_file = os.environ.get("FOIA_PII_TEST_FILE")
    if test_file:
        try:
            with open(test_file, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            raise GateError("G-LOAD test-file")
        values = {}
        for k in KEYS:
            v = data.get(k)
            if not isinstance(v, str) or not v.strip():
                raise GateError(f"G-LOAD {k}")
            values[k] = v
        return values
    values = {}
    for k in KEYS:
        try:
            p = subprocess.run(["cred", "get", CRED_PATH.format(k)], capture_output=True, check=True, text=True,
                               timeout=20)
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise GateError(f"G-LOAD {k}")
        v = p.stdout.strip()
        if not v:
            raise GateError(f"G-LOAD {k}")
        values[k] = v
    return values


STREET_TYPES = r"(?:rua|r\.|avenida|av\.?|alameda|al\.|travessa|tv\.|rodovia|estrada|praca|praça|largo|via)"
PARTICLES = r"(?:(?:da|das|do|dos|de|d')\s+)*"
DIGIT_WORDS = {
    "zero": "0", "um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4",
    "cinco": "5", "seis": "6", "meia": "6", "sete": "7", "oito": "8", "nove": "9", "one": "1",
    "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
    "nine": "9",
}
DIGIT_WORD_RUN = re.compile(
    r"\b(?:" + "|".join(DIGIT_WORDS) + r")(?:[\s,.\-+()/]+(?:" + "|".join(DIGIT_WORDS) + r"))+\b")
OCR_TO_DIGIT = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8"})
# A line break inside a word: bare, or after a hyphen (U+2011 folds to U+2010 under NFKC; the soft
# hyphen is a format character and is already gone).
WRAP = re.compile("(\\w)[-\u2010]?[ \t]*\r?\n[ \t]*(\\w)")
# Cyrillic read for sound, not shape: a letter to a Russian, Ukrainian or Bulgarian holder may
# spell the founder's name in Cyrillic.
CYRILLIC_SOUNDS = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "ґ": "g", "д": "d", "е": "e", "ё": "e", "є": "ye", "ж": "zh",
    "з": "z", "и": "i", "і": "i", "ї": "yi", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})
MASK = "*xX#\u2022_"
OCR_TO_LETTER = (str.maketrans({"0": "o", "1": "l", "5": "s"}), str.maketrans({"0": "o", "1": "i", "5": "s"}))


def norm(text):
    return S.normalize_letters(text)


def digits(text):
    return re.sub(r"\D", "", unicodedata.normalize("NFKC", text))


def ascii_digits(text):
    return "".join(str(unicodedata.decimal(c)) if c.isdigit() and not "0" <= c <= "9" else c for c in text)


def prepare(text):
    """NFKC, no format characters, confusables to Latin, ASCII digits, then HTML entities and
    percent escapes decoded until the text stops changing."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(c for c in t if unicodedata.category(c) != "Cf")
    t = ascii_digits(t.translate(S.CONFUSABLES))
    for _ in range(8):
        u = urllib.parse.unquote(html.unescape(t))
        if u == t:
            break
        t = u
    return t


def decoded_parts(t):
    """Text hidden in base64-like and quoted-printable tokens, decoded."""
    out = []
    for m in re.finditer(r"[A-Za-z0-9+/_-]{8,}={0,2}", t):
        tok = m.group(0)
        if len(tok) < 12:
            continue
        for alt in (tok, tok.replace("-", "+").replace("_", "/")):
            try:
                raw = base64.b64decode(alt + "=" * (-len(alt) % 4), validate=True)
                s = raw.decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                continue
            if s and sum(c.isprintable() or c.isspace() for c in s) >= 0.9 * len(s):
                out.append(s)
                break
    if S.T_QP.search(t):
        try:
            out.append(quopri.decodestring(t.encode("utf-8")).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            pass
    return out


def views(text):
    """Every reading of the text that is matched against the needles."""
    t = prepare(text)
    out = [t]
    if re.search("[\u0400-\u04ff]", text):
        out.append(prepare(unicodedata.normalize("NFKC", text).lower().translate(CYRILLIC_SOUNDS)))
    d = WRAP.sub(r"\1\2", t)
    if d != t:
        out.append(d)
    for part in decoded_parts(t):
        out.append(prepare(part))
    return out


def ocr_letters(t, table=OCR_TO_LETTER[0]):
    """Digits read for letters inside words that hold letters (M0ntenegr0), and rn read as m."""
    t = re.sub(r"\w+", lambda m: m.group(0).translate(table)
               if re.search(r"[^\W\d_]", m.group(0)) and re.search(r"\d", m.group(0)) else m.group(0), t)
    return t.replace("rn", "m")


def ocr_digits(t):
    """Letters read for digits inside words that hold digits (l23, O9)."""
    return re.sub(r"\w+", lambda m: m.group(0).translate(OCR_TO_DIGIT)
                  if re.search(r"\d", m.group(0)) else m.group(0), t)


def compact(s):
    return re.sub(r"[^a-z0-9]", "", norm(s))


def word_digits(t):
    """Digit strings spelled as Portuguese or English words (cinco cinco um um ...)."""
    return ["".join(DIGIT_WORDS[w] for w in re.findall(r"[a-z]+", m.group(0)))
            for m in DIGIT_WORD_RUN.finditer(norm(t))]


def canonical_email(e):
    local, _, domain = e.lower().rpartition("@")
    domain = {"googlemail.com": "gmail.com"}.get(domain, domain)
    if domain == "gmail.com":
        local = local.split("+", 1)[0].replace(".", "")
    return local + "@" + domain


class Needles:
    """phrases: normalised word sequences on word boundaries; compact: letters and digits only,
    matched inside the compact view of the whole text (so across line breaks); digits: inside
    digit tokens; emails: canonical forms; regexes: compiled patterns on the normalised text
    (letters lost in a bad decode, a street name near its number); masked: digit strings that a
    mask may partly hide (***.456.789-**). Each needle carries only its key."""

    def __init__(self):
        self.phrases, self.compact, self.digits, self.emails, self.regexes, self.masked = [], [], [], [], [], []


def lossy_pattern(raw):
    """A regex for a value whose non-ASCII letters came out as mojibake, U+FFFD or a JSON escape."""
    out = []
    for c in unicodedata.normalize("NFC", raw).lower():
        if c.isascii() and c.isalnum():
            out.append(re.escape(c))
        elif c.isspace() or (c.isascii() and not c.isalnum()):
            if not out or out[-1] != r"[\s,.]*":
                out.append(r"[\s,.]*")
        else:
            out.append(r"\S{1,6}?")
    return r"(?<![a-z0-9])" + "".join(out).strip() + r"(?![a-z0-9])"


def build_needles(values):
    n = Needles()

    def phrase(key, s):
        s = norm(s).strip()
        if s and (key, s) not in n.phrases:
            n.phrases.append((key, s))

    def comp(key, s, minlen=5):
        s = compact(s)
        if len(s) >= minlen and (key, s) not in n.compact:
            n.compact.append((key, s))

    def regex(key, pattern):
        n.regexes.append((key, re.compile(pattern)))

    def lossy(key, raw):
        if not raw.isascii():
            regex(key, lossy_pattern(raw))

    # CPF: digits only, formatted, its first nine digits (the last two are computed from them) and
    # masked forms that show six or more of its digits in place.
    c = digits(values["cpf"])
    if len(c) < 6:
        raise GateError("G-LOAD cpf")
    for d in {c, c[:9]}:
        if len(d) >= 6:
            n.digits.append(("cpf", d))
            comp("cpf", d)
    phrase("cpf", f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else c)
    n.masked.append(("cpf", c))

    # Phone: with and without 55, with and without the leading 9 after the area code.
    p = digits(values["phone"])
    if p.startswith("55") and len(p) >= 12:
        p = p[2:]
    if len(p) < 8:
        raise GateError("G-LOAD phone")
    variants = {p}
    if len(p) == 11 and p[2] == "9":
        variants.add(p[:2] + p[3:])
    elif len(p) == 10:
        variants.add(p[:2] + "9" + p[2:])
    for v in list(variants):
        variants.add("55" + v)
        variants.add(v[2:])  # without area code
    for v in sorted(variants):
        if len(v) >= 8:
            n.digits.append(("phone", v))
            comp("phone", v, 8)

    # Postcode: digits only, formatted, and without its leading zeros (a spreadsheet's number).
    pc = values["postcode"]
    pd = digits(pc)
    for d in {pd, pd.lstrip("0")}:
        if len(d) >= 5:
            n.digits.append(("postcode", d))
            comp("postcode", d)
    phrase("postcode", pc)
    if len(pd) == 8:
        phrase("postcode", f"{pd[:5]}-{pd[5:]}")

    # Street: whole, name with its type, name without its type, and the proper name near the
    # number. The proper name alone is not a needle: it is often a place name too.
    st = values["street"]
    phrase("street", st)
    lossy("street", st)
    num = re.search(r"(\d+)\w*\s*$", st)
    name_only = re.sub(r"[\s,]*\d+\w*\s*$", "", st).strip()
    if name_only and name_only != st:
        phrase("street", name_only)
        lossy("street", name_only)
    bare = re.sub(r"^" + STREET_TYPES + r"\s*", "", norm(name_only))
    if bare and len(bare) >= 6 and bare != norm(name_only):
        phrase("street", bare)
    proper = re.sub(r"^" + PARTICLES, "", bare).strip()
    comp("street", name_only)
    if num and len(proper) >= 4:
        nb, pr = num.group(1), re.escape(proper)
        comp("street", proper + nb)
        regex("street", r"(?<![a-z0-9])" + pr + r"(?![a-z0-9])[^\n]{0,40}?(?<![0-9])" + nb + r"(?![0-9])")
        regex("street", r"(?<![0-9])" + nb + r"(?![0-9])[^\n]{0,20}?(?<![a-z0-9])" + pr + r"(?![a-z0-9])")
        raw_proper = re.sub(r"^\s*\S+\s+(?:(?:da|das|do|dos|de|d')\s+)*", "", name_only, flags=re.I)
        if not raw_proper.isascii():
            regex("street", lossy_pattern(raw_proper)[:-len(r"(?![a-z0-9])")] + r"[^\n]{0,40}?(?<![0-9])" + nb
                  + r"(?![0-9])")

    # Full name: whole, each part of length >= 4 except the allowed words, consecutive pairs,
    # initials with the surname (all of them, or the first name in full), and run together.
    raw_fn = values["fullname"]
    fn = norm(raw_fn)
    parts = [x for x in re.split(r"[\s.-]+", fn) if x]
    phrase("fullname", fn)
    comp("fullname", fn)
    lossy("fullname", raw_fn)
    for raw_part in raw_fn.split():
        x = norm(raw_part)
        if len(x) >= 4 and x not in ALLOWED_NAME_WORDS:
            phrase("fullname", x)
            lossy("fullname", raw_part)
    for a, b in zip(parts, parts[1:]):
        pair = f"{a} {b}"
        if pair not in ("fred estante", "frederico estante"):
            phrase("fullname", pair)
            comp("fullname", pair, 10)
    # Every run of two or more parts written together (a slug, a login), with its particles and
    # without them: a short particle (de, da) leaves the pairs around it under 10 letters.
    for i in range(len(parts)):
        for j in range(i + 2, len(parts) + 1):
            run = parts[i:j]
            if all(x in ALLOWED_NAME_WORDS for x in run):
                continue
            comp("fullname", "".join(run), 10)
            comp("fullname", "".join(x for x in run if len(x) > 3), 10)
    if len(parts) >= 3:
        first, mids, last = parts[0], [x[0] for x in parts[1:-1]], parts[-1]
        ini = [first[0]] + mids
        for form in (". ".join(ini) + ". " + last, ".".join(ini) + ". " + last, " ".join(ini) + " " + last,
                     "".join(ini) + " " + last, ".".join(ini) + "." + last):
            phrase("fullname", form)
        comp("fullname", "".join(ini) + last)
        comp("fullname", first + "".join(mids) + last)
        for m in (". ".join(mids) + ".", ".".join(mids) + ".", " ".join(mids), "".join(mids)):
            phrase("fullname", f"{first} {m} {last}")
            phrase("fullname", f"{last}, {first} {m}")
            phrase("fullname", f"{last} {first} {m}")

    # Other: ';'-separated list. Digits also run together (12:345:678), emails also by their
    # local part alone (a login, a GitHub noreply address).
    for item in values["other"].split(";"):
        item = item.strip()
        if not item:
            continue
        phrase("other", item)
        d = digits(item)
        if len(d) >= 6:
            n.digits.append(("other", d))
            comp("other", d, 6)
        if "@" in item:
            n.emails.append(("other", canonical_email(item)))
            local = item.rsplit("@", 1)[0].lower()
            for form in {local, local.replace(".", ""), canonical_email(item).rsplit("@", 1)[0]}:
                if len(form) >= 4:
                    phrase("other", form)
    return n


MASKED = re.compile(r"(?<![\w*#•])([\d" + re.escape(MASK) + r"]{3})[.\s]?([\d" + re.escape(MASK)
                    + r"]{3})[.\s]?([\d" + re.escape(MASK) + r"]{3})[-\s]?([\d" + re.escape(MASK)
                    + r"]{2})(?![\w*#•])")


def masked_hit(text, d):
    """A CPF-shaped string with a mask over some digits and six or more of d's digits in place."""
    for m in MASKED.finditer(text):
        s = "".join(m.groups())
        if len(s) != len(d) or not any(ch in MASK for ch in s):
            continue
        shown = [(a, b) for a, b in zip(s, d) if a.isdigit()]
        if len(shown) >= 6 and all(a == b for a, b in shown):
            return True
    return False


def exact_hits(text, needles):
    """Codes for every needle found in any reading of the text."""
    codes = set()
    for v in views(text):
        nv = norm(v)
        ocr = [ocr_letters(nv, table) for table in OCR_TO_LETTER]
        for key, s in needles.phrases:
            pat = r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])"
            if re.search(pat, nv) or any(re.search(pat.replace("rn", "m"), o) for o in ocr):
                codes.add("G-" + key.upper())
        for key, rx in needles.regexes:
            if rx.search(nv):
                codes.add("G-" + key.upper())
        whole = compact(v)
        ocr_whole = [compact(ocr_letters(nv, table)) for table in OCR_TO_LETTER]
        for key, s in needles.compact:
            if s in whole or any(s.replace("rn", "m") in o for o in ocr_whole):
                codes.add("G-" + key.upper())
        od = ocr_digits(v)
        tokens = S.digit_tokens(v) + S.digit_tokens(od) + word_digits(v)
        for key, d in needles.digits:
            if any(d in tok for tok in tokens):
                codes.add("G-" + key.upper())
        for key, d in needles.masked:
            if masked_hit(v, d) or masked_hit(od, d):
                codes.add("G-" + key.upper())
        if needles.emails:
            found = {canonical_email(e) for e in S.EMAIL_RE.findall(v)}
            for key, e in needles.emails:
                if e in found:
                    codes.add("G-" + key.upper())
    return sorted(codes)


# --------------------------------------------------------------------------- git

REGULAR_MODES = ("100644", "100755")
# Lines of a commit or tag object that hold only hashes, times or a signature: matched exactly
# against the needles, but kept out of the pattern and free-text checks.
OBJECT_NOISE = re.compile(r"^(?:tree|parent|object) [0-9a-f]{40,64}$|(?<=>) \d+ [+-]\d{4}$", re.M)
SIGNATURE = re.compile(r"^(gpgsig(?:-sha256)?|mergetag) .*?(?=^\S|\Z)", re.M | re.S)


def git(*args, text=True):
    p = subprocess.run(["git", *args], capture_output=True, check=True, text=text)
    return p.stdout


def commits_for(local_sha, remote_sha):
    if remote_sha == ZERO:
        out = git("rev-list", local_sha, "--not", "--remotes")
        shas = out.split()
        if not shas:
            shas = [local_sha]
        return shas
    return git("rev-list", f"{remote_sha}..{local_sha}").split()


def label(data):
    """Where a finding is, without a path that may itself carry data: the Git blob id of the
    file's bytes (find it with git ls-tree -r <commit> | grep <id>)."""
    return "blob " + hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()[:12]


def meta_hits(raw, needles):
    """A commit or tag object, every header included: exact match on all of it; patterns and the
    free-text rules on it without hashes, times, signatures and the allowed noreply addresses."""
    text = SIGNATURE.sub(lambda m: m.group(0) if m.group(1) == "mergetag" else "", raw)
    plain = META_ALLOWED_RE.sub(" ", OBJECT_NOISE.sub("", text))
    return exact_hits(raw, needles) + S.pattern_hits(plain, allowed_emails=META_EMAILS) + S.text_flags(plain)


def tree_files(commit):
    """(mode, blob id, path) of every entry of a commit's tree, export-ignore or not."""
    out = git("ls-tree", "-r", "-z", "--full-tree", commit, text=False)
    for entry in out.split(b"\0"):
        if not entry:
            continue
        info, path = entry.split(b"\t", 1)
        mode, _, sha = info.decode().split(" ")
        yield mode, sha, path


def read_blobs(shas):
    """The bytes of each blob, read in one git cat-file --batch."""
    if not shas:
        return {}
    p = subprocess.run(["git", "cat-file", "--batch"], input="\n".join(shas).encode() + b"\n",
                       capture_output=True, check=True)
    buf, out, i = p.stdout, {}, 0
    for sha in shas:
        nl = buf.index(b"\n", i)
        head = buf[i:nl].split()
        if len(head) != 3:
            raise subprocess.CalledProcessError(1, "cat-file")
        size = int(head[2])
        out[sha] = buf[nl + 1:nl + 1 + size]
        i = nl + 1 + size + 1
    return out


def check_push(lines, needles):
    findings = []
    trees = set()
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        for ref in (local_ref, remote_ref):
            for code in exact_hits(ref.replace("/", " "), needles) + S.pattern_hits(ref):
                findings.append((code, "ref"))
        if local_sha == ZERO:
            continue
        # Annotated tags: the whole object, through every level of tag.
        obj = local_sha
        while git("cat-file", "-t", obj).strip() == "tag":
            body = git("cat-file", "tag", obj)
            for code in meta_hits(body, needles):
                findings.append((code, f"tag {obj[:12]}"))
            obj = body.split("\n", 1)[0].split()[-1]
        for sha in commits_for(local_sha, remote_sha):
            for code in meta_hits(git("cat-file", "commit", sha), needles):
                findings.append((code, f"commit {sha[:12]}"))
            # The full tree of every pushed commit, merges included, read entry by entry.
            tree = git("rev-parse", sha + "^{tree}").strip()
            if tree in trees:
                continue
            trees.add(tree)
            entries = list(tree_files(sha))
            data = read_blobs(sorted({b for m, b, _ in entries if m in REGULAR_MODES + ("120000",)}))
            with tempfile.TemporaryDirectory() as tmp:
                for mode, blob, path in entries:
                    if mode not in REGULAR_MODES:
                        findings.append(("G-MODE", f"{label(path)} in {sha[:12]}"))
                        if mode == "120000":  # a symlink: its target is text too
                            for code in exact_hits(data[blob].decode("utf-8", "replace"), needles):
                                findings.append((code, f"{label(path)} target in {sha[:12]}"))
                        continue
                    dest = os.path.join(tmp, os.fsdecode(path))
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with open(dest, "wb") as f:
                        f.write(data[blob])
                for code, where in check_dir(tmp, needles):
                    findings.append((code, f"{where} in {sha[:12]}"))
    return findings


def check_dir(root, needles):
    findings = []
    labels = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != ".git"]
        for x in dirs + files:
            if os.path.islink(os.path.join(d, x)):
                findings.append(("G-MODE", label(os.fsencode(os.path.relpath(os.path.join(d, x), root)))))
    for rel in C.walk(root):
        p = os.path.join(root, rel)
        if os.path.islink(p):
            continue
        with open(p, "rb") as f:
            raw = f.read()
        where = labels[rel] = label(raw)
        for code in exact_hits(rel.replace("/", " "), needles):
            findings.append((code, where + " path"))
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            findings.append(("G-BINARY", where))
            continue
        for code in exact_hits(text, needles):
            findings.append((code, where))
    for code, rel in C.run(root):
        findings.append((code, labels.get(rel, "tree")))
    return findings


def main():
    try:
        needles = build_needles(load_values())
    except GateError as e:
        print(f"{e} : value missing or unreadable; push refused")
        sys.exit(1)
    try:
        if len(sys.argv) >= 3 and sys.argv[1] == "--dir":
            findings = check_dir(sys.argv[2], needles)
        else:
            findings = check_push(sys.stdin.read().splitlines(), needles)
    except subprocess.CalledProcessError:
        print("G-GIT : git failed; push refused")
        sys.exit(1)
    seen = set()
    for code, where in findings:
        if (code, where) not in seen:
            seen.add((code, where))
            print(f"{code} {where}")
    if findings:
        print("gate: refused")
        sys.exit(1)
    print("gate: ok")


if __name__ == "__main__":
    main()
