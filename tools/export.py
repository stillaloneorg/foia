#!/usr/bin/env python3
"""Build the data branch tree from the FOIA records folder.

Usage:
  python3 tools/export.py <records-dir> <out-dir> [--register <16-requests dir>]
                          [--texts <texts dir>] [--generated-at 2026-12-20T00:00:00Z]

Only typed, allowlisted fields leave the records folder. Free text is copied only from request
subject lines, holder names and our own request letters, and a letter is left out when it holds
anything beyond our text (protocol numbers, personal-data shapes, other people's addresses).
Protocol numbers are read only to keep them out. Nothing read here is printed.
"""
import argparse
import csv
import datetime as dt
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schema as S  # noqa: E402

# --------------------------------------------------------------------------- reference maps

COUNTRY_NAMES = {
    "us": "us", "united states": "us", "usa": "us", "united kingdom": "gb", "uk": "gb", "gb": "gb",
    "canada": "ca", "new zealand": "nz", "australia": "au", "ireland": "ie", "eu": "eu",
    "un": "int", "esa": "int", "eurocontrol": "int", "icao": "int", "nato": "int", "oas": "int",
    "commonwealth secretariat": "int", "russia": "ru", "japan": "jp", "kazakhstan": "kz",
    "turkey": "tr", "india": "in", "saudi arabia": "sa", "taiwan": "tw", "philippines": "ph",
    "israel": "il", "indonesia": "id", "armenia": "am", "belarus": "by", "bahrain": "bh",
    "georgia": "ge", "iran": "ir", "jordan": "jo", "kuwait": "kw", "malaysia": "my", "oman": "om",
    "qatar": "qa", "singapore": "sg", "south korea": "kr", "thailand": "th",
    "united arab emirates": "ae", "vietnam": "vn", "ar": "ar", "pe": "pe", "es": "es", "co": "co",
    "mx": "mx", "cl": "cl", "uy": "uy", "br": "br", "ecuador": "ec", "bolivia": "bo",
    "paraguay": "py", "cuba": "cu", "venezuela": "ve", "república dominicana": "do",
    "nicaragua": "ni", "panamá": "pa", "guatemala": "gt", "costa rica": "cr", "honduras": "hn",
    "el salvador": "sv", "de": "de", "fr": "fr", "it": "it", "nl": "nl", "be": "be", "ch": "ch",
    "lu": "lu", "at": "at", "portugal": "pt", "south africa": "za", "kenya": "ke", "macau": "mo",
    "são tomé e príncipe": "st", "angola": "ao", "cabo verde": "cv", "moçambique": "mz",
    "timor-leste": "tl", "guiné-bissau": "gw", "ukraine": "ua", "czechia": "cz", "norway": "no",
    "bulgaria": "bg", "hungary": "hu", "poland": "pl", "iceland": "is", "finland": "fi",
    "romania": "ro", "slovakia": "sk", "denmark": "dk", "sweden": "se", "estonia": "ee",
    "greece": "gr", "latvia": "lv", "lithuania": "lt", "mexico": "mx", "germany": "de",
    "france": "fr", "spain": "es", "brazil": "br", "taiwan, china": "tw",
}

US_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia", "kansas": "ks",
    "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md", "massachusetts": "ma",
    "michigan": "mi", "minnesota": "mn", "mississippi": "ms", "missouri": "mo", "montana": "mt",
    "nebraska": "ne", "nevada": "nv", "new hampshire": "nh", "new jersey": "nj",
    "new mexico": "nm", "new york": "ny", "north carolina": "nc", "north dakota": "nd",
    "ohio": "oh", "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa", "rhode island": "ri",
    "south carolina": "sc", "south dakota": "sd", "tennessee": "tn", "texas": "tx", "utah": "ut",
    "vermont": "vt", "virginia": "va", "washington": "wa", "west virginia": "wv",
    "wisconsin": "wi", "wyoming": "wy", "district of columbia": "dc",
}
US_CODES = set(US_STATES.values())

# Brazilian state portals named in the records' channel column.
BR_PORTALS = {
    "sic.pa": "pa", "fala.sp": "sp", "ouverj": "rj", "df": "df", "ro": "ro", "ba": "ba",
    "ouve.pe": "pe", "e-ouv es": "es",
}
PORTAL_URLS = {
    "informa.br": "https://informabr.cgu.gov.br/",
    "fala.sp": "https://fala.sp.gov.br/",
}

TLD_COUNTRY = {"uk": "gb", "gov": "us", "mil": "us", "edu": "us", "int": "int", "eu": "eu"}
DOMAIN_COUNTRY = {
    "cufos.org": "us", "muckrock.com": "us", "amphilsoc.org": "us", "aip.org": "us",
    "nypl.org": "us", "churchofengland.org": "gb", "exmoorsociety.com": "gb",
    "pkporthcurno.com": "gb", "ohiohistory.org": "us", "chicagopolice.org": "us",
    "ccsheriff.org": "us", "columbuspolice.org": "us", "scsdma.org": "us",
    "baltimorepolice.org": "us", "miamigov.com": "us", "kernsheriff.org": "us", "pcsonet.com": "us",
    "durhamsheriff.org": "us", "parkercountytx.com": "us", "kaufmanso.com": "us",
    "oklahomacounty.org": "us", "mdso.com": "us", "cityofmadison.com": "us",
    "uoregon.libanswers.com": "us", "montana.libanswers.com": "us", "azsos.libanswers.com": "us",
    "njleg.org": "us", "comisionporlamemoria.org": "ar", "un.org": "int", "unesco.org": "int",
    "imo.org": "int", "wiktel.com": "us", "icp.pr.gov": "us", "canterbury-cathedral.org": "gb",
}
DOMAIN_HOLDER = {
    "nypl.org": "New York Public Library, Manuscripts and Archives Division",
    "amphilsoc.org": "American Philosophical Society Library",
    "uwyo.edu": "University of Wyoming, American Heritage Center",
    "bundesarchiv.de": "Bundesarchiv",
    "nrc.gov": "US Nuclear Regulatory Commission",
    "odni.gov": "Office of the Director of National Intelligence",
    "hq.dhs.gov": "Department of Homeland Security Headquarters",
    "nara.gov": "National Archives and Records Administration",
    "riksarkivet.se": "Riksarkivet",
    "nzdf.mil.nz": "New Zealand Defence Force",
    "bac-lac.gc.ca": "Library and Archives Canada",
}
FREEMAIL = ("gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "mail.ru", "entelnet.bo",
            "wiktel.com", "icloud.com", "aol.com", "yandex.ru", "proton.me")
ROLE_WORDS = re.compile(
    r"(foi|info|archiv|arquiv|archiv|referenc|ref|record|librar|biblio|contact|contato|contacto|"
    r"enquir|inquir|transparen|access|acceso|atip|aiprp|admin|office|secretar|ouvidor|sic|mail|post|"
    r"kontakt|kirjaamo|registr|special|help|consult|copyright|webmaster|clerk|legis|leg|press|public|"
    r"pia|opr|prr|request|cpra|service|research|reading|lecture|sala|collection|scua|manuscript|"
    r"heritage|doc|desk|ask|oia|bip|epodatelna|upplysingar|reception|central|general|mbox|"
    r"workflow|liaison|resource|officer|support|cada|despacho|museum|histor|gaishi|riyou|era|"
    r"division|dcu|pio|sheriff|police|cio|ministerial|hcenquiries|koblenz|riksarkivet|salg|"
    r"cushing|hargrett|woodson|nbl|rad|bancref|bentley|refdesk|ogcfiling|msp|hn\.|dps|ndhp|dot|"
    r"ng\.|uaf|lso|lib|ahc|semo|illiarch|nasic|saf\.|afimsc|nuouv|prefeitura|consultas|"
    r"inquire|mchs|ksrlref|kslegres|fko|postmottak|exp-hkv|daj|jr@|can@|acs|as-mi|abnb|"
    r"municipio|evair|arms|ahfa|militaer|informatie|archives)",
    re.I,
)

LANG_DEFAULT = {
    "br": "pt", "pt": "pt", "ao": "pt", "mz": "pt", "cv": "pt", "st": "pt", "gw": "pt", "tl": "pt",
    "us": "en", "gb": "en", "ca": "en", "au": "en", "nz": "en", "ie": "en", "za": "en", "ke": "en",
    "in": "en", "ph": "en", "sg": "en", "je": "en", "int": "en", "eu": "en", "hk": "en",
    "ar": "es", "mx": "es", "cl": "es", "pe": "es", "co": "es", "uy": "es", "es": "es", "ec": "es",
    "bo": "es", "py": "es", "cu": "es", "ve": "es", "do": "es", "ni": "es", "pa": "es", "gt": "es",
    "cr": "es", "hn": "es", "sv": "es", "fr": "fr", "lu": "fr", "de": "de", "at": "de", "it": "it",
    "nl": "nl", "ru": "ru", "jp": "ja", "se": "sv", "no": "no", "dk": "da", "fi": "fi", "is": "is",
    "pl": "pl", "cz": "cs", "sk": "sk", "hu": "hu", "ro": "ro", "bg": "bg", "ua": "uk", "gr": "el",
    "tr": "tr", "il": "he", "ee": "et", "lv": "lv", "lt": "lt",
}
LANG_WORDS = {
    "en": (" the ", " and ", " of ", "dear ", "request", " please ", " we "),
    "pt": (" não ", "ção", "ções", "prezad", "escrevo", "gostaríamos", " do ", " da ", " solicito"),
    "es": ("ción", "estimad", " el ", " los ", "información", "solicitud", " del ", " solicito"),
    "fr": (" le ", " les ", " des ", "madame", "monsieur", " vous ", " je ", " du "),
    "de": (" der ", " die ", " und ", "sehr geehrte", "bitte", " zu ", " den "),
    "it": (" il ", " della ", "gentili", " gli ", " delle ", " di ", " richiesta"),
    "nl": (" het ", " van ", " een ", "geachte", " voor ", "verzoek", " bij "),
    "sv": (" och ", " för ", "begäran", "handlingar", " att "),
    "da": (" og ", "anmodning", "aktindsigt", " til ", " af ", " fra "),
    "no": (" og ", "innsyn", "anmodning", " til ", " fra ", " av "),
    "ro": ("cerere", "informații", " și ", " pentru "),
}

MONTHS_PT = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8,
             "set": 9, "out": 10, "nov": 11, "dez": 12}

# Text families published on main (texts/<name>.md).
BATCH_FAMILY = {
    "F50 (house style)": "house", "F51 (house style)": "house", "F50/51 (house style)": "house",
    "F49 (house style)": "house", "F71 new": "house", "16-requests register": "house",
    "F47": "direct", "F48": "direct", "F50 (old style)": "direct", "F71 held rework": "direct",
    "pack-4": "en-reuse-permission", "F37a es": "es-access-request",
    "Kew FOI (F55a)": "gb-tna-foi-review", "F49 UK police form": "gb-police-incident-log",
    "F49 police": "gb-police-incident-log", "wave-1": "pt-br-lai-short",
    "wave-2": "pt-br-lai-short", "wave-3": "pt-br-lai-short",
    "wave-3 day 2": "pt-br-lai-house-style", "curitiba": "pt-br-lai-house-style",
    "M2a (house style)": "house",
}
HOUSE_BY_LANG = {"en": "en-house-style", "fr": "fr-house-style", "de": "de-house-style",
                 "pt": "pt-br-lai-house-style"}
DIRECT_BY_LANG = {"en": "en-direct-style", "es": "es-access-request"}

SIGNATURE = "Fred Estante\nStill Alone — stillalone.org\nfred@stillalone.org"

OWN_ID = re.compile(
    r"^(w[123]-\d+(-[A-Za-z]+)?|ukp-[0-9x]+(-[a-z-]+)?|(an|am|es|es2|ew|ne|in|br|bl|uc1|uc2)-\d+"
    r"|cwb-C\d|m2a-[A-Za-z]\d+|kew-\d+(-C\d+)?|f45-[A-Za-z0-9]+|nufohrc-\d+|US-\d+|eu-L\d+"
    r"|[a-z]{2,3}-2026-\d{3}|[A-Z]+(?: [A-Z]+)?(?:sw)?-\d{3}|A[MSF]\d{2})$"
)


# --------------------------------------------------------------------------- helpers

def slug(text, maxlen=60):
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:maxlen].strip("-") or "x"


def public_id(raw):
    raw = raw.strip()
    if raw.startswith("pack4:"):
        return "pack4-" + slug(raw[6:], 30)
    m = re.match(r"^kew-(\d+)-C\d+$", raw)
    if m:
        return f"kew-{m.group(1)}"
    if OWN_ID.match(raw):
        s = re.sub(r"[^a-z0-9-]+", "-", raw.lower().replace(" ", "-")).strip("-")
        return re.sub(r"-+", "-", s)
    return "ref-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]


def need(path):
    """Every expected input must be there and readable: a missing one stops the export."""
    if not (os.path.isfile(path) and os.access(path, os.R_OK)):
        raise SystemExit("E-INPUT " + os.path.basename(path))
    return True


def read_csv(path):
    need(path)
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path):
    need(path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_date(v):
    v = (v or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", v)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(r"(\d{1,2}) de ([a-zç]{3})\.? de (\d{4})", v, re.I)
    if m and m.group(2).lower() in MONTHS_PT:
        return f"{m.group(3)}-{MONTHS_PT[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    return ""


def emails_in(text):
    return [e.strip(".") for e in S.EMAIL_RE.findall(text or "")]


def institutional_email(e):
    if not e or "@" not in e:
        return ""
    local, domain = e.rsplit("@", 1)
    if domain.lower() in FREEMAIL:
        return ""
    if not ROLE_WORDS.search(local):
        return ""
    return e


def domain_country(email):
    if not email or "@" not in email:
        return ""
    d = email.rsplit("@", 1)[1].lower()
    for k, v in DOMAIN_COUNTRY.items():
        if d == k or d.endswith("." + k):
            return v
    tld = d.rsplit(".", 1)[-1]
    if tld in TLD_COUNTRY:
        return TLD_COUNTRY[tld]
    if len(tld) == 2:
        return tld
    return ""


HOLDER_COUNTRY_HINTS = {"centro américa": "gt", "centro america": "gt"}


def country_in_name(name):
    n = (name or "").lower()
    for k, v in HOLDER_COUNTRY_HINTS.items():
        if k in n:
            return v
    for k, v in sorted(COUNTRY_NAMES.items(), key=lambda kv: -len(kv[0])):
        if len(k) >= 5 and v not in ("int", "eu") and re.search(r"\b" + re.escape(k) + r"\b", n):
            return v
    return ""


def detect_lang(text, country):
    t = " " + (text or "").lower() + " "
    if re.search(r"[぀-ヿ]", t):
        return "ja"
    if re.search(r"[Ѐ-ӿ]", t):
        return {"bg": "bg", "ua": "uk", "by": "be", "kz": "kk"}.get(country, "ru")
    if re.search(r"[一-鿿]", t):
        return "ja" if country == "jp" else "zh"
    if re.search(r"[가-힯]", t):
        return "ko"
    if re.search(r"[֐-׿]", t):
        return "he"
    if re.search(r"[؀-ۿ]", t):
        return "ar"
    if re.search(r"[Ͱ-Ͽ]", t):
        return "el"
    scores = {k: sum(t.count(w) for w in ws) for k, ws in LANG_WORDS.items()}
    best = max(sorted(scores), key=lambda k: scores[k])
    default = LANG_DEFAULT.get(country)
    if default in scores and scores[default] >= 2 and scores[default] * 2 >= scores[best]:
        return default
    if scores[best] >= 2:
        return best
    return default or "und"


# --------------------------------------------------------------------------- sources

class Sources:
    def __init__(self, root, register):
        self.root = root
        self.register = register
        j = lambda *p: os.path.join(root, *p)  # noqa: E731
        self.sent = read_csv(j("requests-sent.csv"))
        self.due = {r["id"]: r for r in read_csv(j("due.csv"))}
        self.reg_index = {r["id"]: r for r in read_csv(os.path.join(register, "index.csv"))}
        self.filelists = {}
        for f in sorted(glob.glob(j("wave-*", "file-list.csv"))):
            for r in read_csv(f):
                self.filelists.setdefault(r["id"], r)
        self.qa = {}
        for f in sorted(glob.glob(j("qa", "qa-*.csv")) + glob.glob(j("qa", "rescue-*", "rescue.csv"))):
            for r in read_csv(f):
                self.qa.setdefault(r.get("id", ""), r)
        self.batches = {}
        for name in ("f47-batch", "f48-batch", "f50-batch", "f51-batch"):
            for r in read_json(j("qa", name + ".json")) or []:
                self.batches.setdefault(name, {})[r["id"]] = r
        self.rewritten = {r["id"]: r for r in read_json(j("qa", "rewritten-239.json")) or []}
        self.nd = {r["id"]: r for r in read_json(j("inbox", "F70-muse-20-12", "nd-drafts.json")) or []}
        self.held = {r["id"]: r for r in read_json(j("inbox", "F70-muse-20-12", "held-rework.json")) or []}
        self.house = read_json(j("wave-3", "house", "wave-3-house.json")) or {}
        self.pack4 = read_json(j("pack-4", "pack4.json")) or []
        self.kew = {r["gid"]: r for r in read_json(j("kew", "kew-18.json")) or []}
        self.es18 = {r["id"]: r for r in read_json(j("wave-es", "pack-es18.json")) or []}
        self.m2a = {}
        p = j("logs", "m2a-sent.jsonl")
        if need(p):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        self.m2a[r["key"]] = r
        self.ukp_list = {}
        p = j("qa", "ukp-short", "list.tsv")
        if need(p):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 4:
                        self.ukp_list[parts[1]] = {"n": parts[0], "holder": parts[2], "url": parts[3]}
        self.w1 = {r["w1"]: r for r in read_csv(j("wave-1", "status.csv"))}
        self.w1_text = self._md_blocks(j("wave-1", "wave-1.md"), r"^## (w1-\d+)")
        self.w2_first = {r["id"]: r for r in read_csv(j("logs", "w2-first.csv"))}
        self.w2_file2 = {r["id"]: r for r in read_csv(j("logs", "w2-file2.csv"))}
        self.w3_d1 = {}
        for name in ("w3-d1-informabr.csv", "w3-d1-states.csv"):
            for r in read_csv(j("logs", name)):
                self.w3_d1.setdefault(r["id"], r)
        self.w3_week1 = {r["id"]: r for r in read_csv(j("logs", "w3-week1.csv"))}
        self.w3_final = {r["id"]: r for r in read_csv(j("wave-3", "final", "wave-3-final-index.csv"))}
        self.w3_index = {r["id"]: r for r in read_csv(j("wave-3", "wave-3-index.csv"))}
        self.status = {}
        for f in (j("wave-2", "status.csv"), j("wave-3", "status.csv"), j("logs", "w2-filed.csv"),
                  j("logs", "w3-filed.csv")):
            for r in read_csv(f):
                self.status.setdefault(r["id"], r)
        self.curitiba = self._md_sections(j("curitiba", "requests-c1-c5.md"), r"^## (C\d) ")
        self.f57 = {}
        for name in ("job2-archive-letters.md", "job3-us-prior-releases.md"):
            p = j("inbox", "F57-muse-20-12", name)
            if need(p):
                with open(p, encoding="utf-8") as f:
                    for part in re.split(r"^### ", f.read(), flags=re.M)[1:]:
                        key, _, rest = part.partition("\n")
                        self.f57.setdefault(key.strip(), rest.strip("\n"))
        self.curitiba_heads = {}
        p = j("curitiba", "requests-c1-c5.md")
        if need(p):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"^## (C\d) · ([^·]+)", line)
                    if m:
                        self.curitiba_heads[m.group(1)] = m.group(2).strip()
        self.f65 = self._md_sections(j("inbox", "F65-coll-bv-nufohrc", "drafts.md"), r"^## ([a-z0-9-]+) ")
        self.city_state = {}
        for f in sorted(glob.glob(j("inbox", "F42-us-cities-*", "holders.csv"))):
            for r in read_csv(f):
                self.city_state.setdefault(r["holder"].strip().lower(), r["state"].strip().lower())
        self.email_country = {}
        for f in sorted(glob.glob(j("inbox", "*", "holders.csv"))):
            for r in read_csv(f):
                c = COUNTRY_NAMES.get((r.get("country") or "").strip().lower(), "")
                for e in emails_in(" ".join(str(v) for v in r.values())):
                    if c:
                        self.email_country.setdefault(e.lower(), c)
        replies = sorted(glob.glob(j("replies-*.csv")))
        if not replies:
            raise SystemExit("E-INPUT replies-*.csv")
        self.replies = [r for f in replies for r in read_csv(f)]
        self.volunteer = read_csv(j("needs-local-volunteer.csv"))
        # Optional: what each holder answered, one row per request (request_id,state,date,pages,evidence).
        p = j("states.csv")
        self.states = {r["request_id"]: r for r in read_csv(p)} if os.path.exists(p) else {}
        # Every protocol value in the records, kept only to keep letters free of them.
        self.protocols = set()
        for r in self.sent:
            if r.get("protocol"):
                self.protocols.add(r["protocol"].strip())
        for d in (self.status, self.w1):
            for r in d.values():
                if r.get("protocol"):
                    self.protocols.add(r["protocol"].strip())
        for r in self.reg_index.values():
            if r.get("protocol"):
                self.protocols.add(r["protocol"].strip())
        for name in ("ukp-forms-filed.csv",):
            p = j("logs", name)
            if need(p):
                with open(p, encoding="utf-8") as f:
                    for row in csv.reader(f):
                        for c in row:
                            if re.search(r"\d{4,}", c):
                                self.protocols.add(c.strip())
        for r in read_csv(j("kew", "log.csv")):
            if r.get("reference"):
                self.protocols.add(r["reference"].strip())
        for r in self.replies:
            if r.get("ref"):
                self.protocols.add(r["ref"].strip())
        self.protocols = {p for p in self.protocols if len(re.sub(r"\D", "", p)) >= 6}

    @staticmethod
    def _md_blocks(path, head_re):
        """Map heading key -> first ```text block under it."""
        out = {}
        need(path)
        key, inblock, buf = None, False, []
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(head_re, line)
                if m and not inblock:
                    key = m.group(1)
                    continue
                if line.startswith("```text") and key and key not in out:
                    inblock, buf = True, []
                    continue
                if line.startswith("```") and inblock:
                    out[key] = "".join(buf).strip("\n")
                    inblock = False
                    continue
                if inblock:
                    buf.append(line)
        return out

    @staticmethod
    def _md_sections(path, head_re):
        """Map heading key -> (subject, body) where the body is the first ```text block or the
        plain text after the **Subject:**/**Assunto:** line up to the next heading."""
        out = {}
        need(path)
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
        key, sect = None, []
        sections = []
        for line in lines:
            m = re.match(head_re, line)
            if m:
                if key:
                    sections.append((key, sect))
                key, sect = m.group(1), []
            elif line.startswith("## ") and key:
                sections.append((key, sect))
                key, sect = None, []
            elif key:
                sect.append(line)
        if key:
            sections.append((key, sect))
        for key, sect in sections:
            subject, body = "", ""
            text = "\n".join(sect)
            m = re.search(r"\*\*(?:Subject|Assunto):?\*\*:?\s*(.+)", text)
            if m:
                subject = m.group(1).strip()
            b = re.search(r"```text\n(.*?)\n```", text, re.S)
            if b:
                body = b.group(1)
            out[key] = (subject, body)
        return out


# --------------------------------------------------------------------------- resolution

def split_subject(text):
    """Split 'Subject: ...' / 'Assunto: ...' first line from a body."""
    text = (text or "").strip("\n")
    m = re.match(r"^(?:Subject|Assunto|Asunto|Objet|Betreff)\s*:\s*(.+?)\n+(.*)$", text, re.S)
    if m:
        return m.group(1).strip(), m.group(2)
    return "", text


def register_text(register, file_rel):
    path = os.path.join(register, file_rel or "")
    if not file_rel or not os.path.exists(path):
        return "", ""
    with open(path, encoding="utf-8") as f:
        t = f.read()
    m = re.search(r"^## Text sent\s*\n(.*?)(?=^## )", t, re.S | re.M)
    if not m:
        return "", ""
    sect = m.group(1)
    sect = re.sub(r"<!--.*?-->", "", sect, flags=re.S)
    subject = ""
    sm = re.search(r"^\*\*Subject:?\*\*:?\s*(.+)$", sect, re.M)
    if sm:
        subject = sm.group(1).strip()
    body_lines = [ln for ln in sect.split("\n") if not re.match(r"^\*\*(To|Subject|Cc|From):?\*\*", ln)]
    body = "\n".join(body_lines).strip("\n")
    return subject, body


def base_id(raw):
    return re.sub(r"-(MISFILED|dup)$", "", raw)


def lookup(d, raw):
    for k in (raw, raw.replace("-", "\u2013"), base_id(raw)):
        if k in d:
            return d[k]
    return None


def resolve_text(src, r):
    """Return (subject, body) of what we sent, or ('', '') when not found."""
    raw, batch = r["id"], r["batch"]
    if batch.startswith(("F50 (house", "F51", "F50/51", "F49 (house")):
        x = lookup(src.rewritten, raw)
        if x:
            return x.get("subject_new") or x.get("subject", ""), x.get("body_new", "")
    if batch == "F50 (old style)":
        x = src.batches.get("f50-batch", {}).get(raw)
        if x:
            return x.get("subject", ""), x.get("body", "")
    if batch in ("F47", "F48"):
        x = src.batches.get(batch.lower() + "-batch", {}).get(raw)
        if x:
            return x.get("subject", ""), x.get("body", "")
    if batch == "F71 held rework":
        x = src.held.get(raw)
        if x:
            return split_subject(x.get("text", ""))
    if batch == "F71 new":
        x = src.nd.get(raw)
        if x:
            return split_subject(x.get("text", ""))
    if batch.startswith("M2a"):
        key = raw.split("-", 1)[1]
        x = src.m2a.get(key)
        if x:
            return x.get("su", ""), x.get("body", "")
        if key in src.f57:
            return split_subject(src.f57[key])
    if batch == "pack-4":
        name = raw[6:]
        for x in src.pack4:
            if x["holder"].startswith(name):
                return x.get("subject", ""), x.get("body", "")
    if batch == "F37a es":
        x = src.es18.get(raw)
        if x:
            return x.get("subject", ""), x.get("body", "")
    if batch.startswith("Kew"):
        gid = raw.rsplit("-", 1)[-1]
        x = src.kew.get(gid)
        if x:
            return x.get("subject", ""), x.get("text", "")
    if batch in ("F49 UK police form", "F49 police"):
        key = raw
        if "lancashire" in raw:
            key = "ukp-019"
        x = src.ukp_list.get(key)
        if x:
            n = f"{int(x['n']):02d}"
            d = os.path.join(src.root, "qa", "ukp-short")
            subj, body = "", ""
            if os.path.exists(os.path.join(d, n + ".subject")):
                subj = open(os.path.join(d, n + ".subject"), encoding="utf-8").read().strip()
            if os.path.exists(os.path.join(d, n + ".short.txt")):
                body = open(os.path.join(d, n + ".short.txt"), encoding="utf-8").read()
            return subj, body
    if batch == "wave-1":
        x = src.w1.get(raw)
        return (x or {}).get("subject", ""), src.w1_text.get(raw, "")
    if batch == "wave-2":
        x = lookup(src.w2_file2, raw) or lookup(src.w2_first, raw)
        if x:
            return x.get("subject", ""), x.get("text", "")
    if batch == "wave-3":
        x = lookup(src.w3_d1, raw) or lookup(src.w3_week1, raw)
        if x:
            return x.get("subject", ""), x.get("text", "")
    if batch == "wave-3 day 2":
        h = src.house.get(raw)
        if h:
            text = h if isinstance(h, str) else h.get("text", "")
            text = re.sub(r"^### \S+\n", "", text.strip())
            return split_subject(text)
        x = src.w3_week1.get(raw)
        if x:
            return x.get("subject", ""), x.get("text", "")
    if batch == "curitiba":
        return src.curitiba.get(raw.split("-", 1)[1], ("", ""))
    if batch == "16-requests register":
        reg = src.reg_index.get(raw, {})
        subj, body = register_text(src.register, reg.get("file", ""))
        return subj or reg.get("subject", ""), body
    if batch.startswith("COLL"):
        return src.f65.get(raw, ("", ""))[0], ""
    return "", ""


def fallback_subject(src, raw):
    for d in (src.w3_final, src.w3_index, src.filelists):
        x = lookup(d, raw)
        if x and x.get("subject"):
            return x["subject"]
    return ""


def resolve_holder(src, r):
    raw, batch, to = r["id"], r["batch"], r["to_or_portal"]
    if raw in src.reg_index:
        return src.reg_index[raw]["body"]
    for b in ("f47-batch", "f48-batch", "f50-batch", "f51-batch"):
        x = src.batches.get(b, {}).get(raw)
        if x and x.get("holder"):
            return x["holder"]
    x = lookup(src.rewritten, raw)
    if x and x.get("holder"):
        return x["holder"]
    if raw.startswith("cwb-") and raw.split("-", 1)[1] in src.curitiba_heads:
        return src.curitiba_heads[raw.split("-", 1)[1]]
    if raw in src.nd:
        m = re.search(r"holder: ([^|]+)", src.nd[raw].get("head", ""))
        if m:
            return m.group(1).strip()
    fl = src.filelists.get(raw)
    if fl and (fl.get("holder") or fl.get("body")):
        return fl.get("holder") or fl.get("body")
    if raw in src.qa and src.qa[raw].get("holder"):
        return src.qa[raw]["holder"]
    if batch == "pack-4":
        name = raw[6:]
        for x in src.pack4:
            if x["holder"].startswith(name):
                return x["holder"]
    if raw in src.ukp_list:
        return src.ukp_list[raw]["holder"]
    if raw in src.w3_final:
        return src.w3_final[raw]["body"]
    if raw in src.w3_index:
        return src.w3_index[raw]["body"]
    for d in (src.w2_file2, src.w2_first, src.w3_d1, src.w3_week1):
        if raw in d and d[raw].get("body"):
            return d[raw]["body"]
    if raw in src.w1:
        return src.w1[raw]["body"]
    m = re.search(r"\(([^,()]+)", to)
    if m and "@" in to:
        return m.group(1).strip()
    if batch == "wave-1":
        return r["channel"]
    if to and "@" not in to and to.lower() not in ("portal", ""):
        return to
    e = (emails_in(to) or emails_in(r["channel"]) or [""])[0]
    d = e.rsplit("@", 1)[-1].lower() if e else ""
    for k, v in DOMAIN_HOLDER.items():
        if d == k or d.endswith("." + k):
            return v
    return ""


def resolve_jurisdiction(src, r, holder, email):
    raw, batch = r["id"], r["batch"]
    country = ""
    if raw in src.reg_index:
        country = src.reg_index[raw]["country"].lower()
    elif raw.startswith(("w1-", "w2-", "w3-", "cwb-", "bl-")) or batch.startswith("wave-"):
        country = "br"
    elif raw.startswith(("ukp-", "kew-")):
        country = "gb"
    elif raw.startswith(("US-", "uc1-", "uc2-", "nufohrc")) or re.match(r"^[A-Z]+( [A-Z]+)?(sw)?-\d{3}$", raw):
        country = "us"
    elif raw == "f45-nzdf":
        country = "nz"
    elif raw == "f45-AM01":
        country = "ca"
    if not country and raw in src.nd:
        m = re.search(r"country: ([^|]+)", src.nd[raw].get("head", ""))
        if m:
            country = COUNTRY_NAMES.get(m.group(1).strip().lower(), "")
    if not country and raw in src.filelists:
        fl = src.filelists[raw]
        c = (fl.get("country") or "").strip()
        country = COUNTRY_NAMES.get(c.lower(), "")
        if not country and raw.startswith("br-"):
            country = "br"
    if not country and batch == "pack-4":
        country = "au" if re.search(r"austral", holder, re.I) else "gb"
    if not country and email:
        country = src.email_country.get(email.lower(), "")
    if not country:
        country = country_in_name(holder)
    if not country and email:
        country = domain_country(email)
    if not country and raw.startswith("m2a-"):
        country = "us"
    if country == "uk":
        country = "gb"
    if not country:
        return ""
    sub = ""
    if country == "us":
        m = re.match(r"^([A-Z]+(?: [A-Z]+)?)(?:sw)?-\d{3}$", raw)
        if m:
            sub = US_STATES.get(m.group(1).lower(), "")
        elif raw.startswith(("uc1-", "uc2-")):
            s = src.city_state.get(holder.strip().lower(), "")
            sub = s if s in US_CODES else ""
    if country == "br":
        ch = (r["channel"] or "").strip().lower()
        sub = BR_PORTALS.get(ch, "")
        if raw.startswith("w3-") and raw in src.status:
            sub = BR_PORTALS.get(src.status[raw].get("portal", "").strip().lower(), sub)
    return f"{country}-{sub}" if sub else country


def resolve_channel(r):
    ch = (r["channel"] or "").lower()
    to = (r["to_or_portal"] or "").lower()
    if ch.startswith("email") or "@" in to and "form" not in ch:
        return "email"
    if "form" in ch:
        return "web-form"
    if "post" == ch:
        return "post"
    return "portal"


def resolve_law(country, juris, holder, email, batch, raw, src):
    reg = src.reg_index.get(raw)
    if reg is not None:
        law = reg.get("law", "")
        if not law:
            return "voluntary"
        for pat, code in (("12.527", "br-lai"), ("27.275", "ar-27275"), ("2000", "gb-foia"),
                          ("552", "us-foia"), ("Freedom of Information Act", "us-foia" if country == "us" else ""),
                          ("Access to Information Act", "ca-atia" if country == "ca" else ""),
                          ("Official Information Act", "nz-oia"), ("1049/2001", "eu-1049"),
                          ("Right to Information", "in-rti")):
            if pat in law and code:
                return code
        return "access-law"
    if batch.startswith(("pack-4", "F45", "COLL")) or (batch.startswith("M2a")):
        return "voluntary"
    if batch.startswith(("Kew", "F49")):
        return "gb-foia"
    default = {
        "br": "br-lai", "gb": "gb-foia", "ie": "ie-foi", "ca": "ca-atia", "au": "au-foi", "nz": "nz-oia",
        "eu": "eu-1049", "ar": "ar-27275", "mx": "mx-lgtaip", "cl": "cl-20285", "pe": "pe-27806",
        "co": "co-1712", "uy": "uy-18381", "es": "es-19-2013", "in": "in-rti",
    }.get(country, "access-law")
    if country == "us":
        default = "us-foia" if juris == "us" else "us-state-records"
    if country == "int":
        default = "voluntary"
    if country == "br":
        return default
    local = email.split("@")[0].lower() if email else ""
    if re.search(r"foi|atip|oia|pia|opr|prr|cpra|rti|transparen|acceso|access|openrecords|records", local):
        return default
    if re.search(r"archiv|arquiv|librar|biblio|universit|museum|society|historical|observat|college|"
                 r"special collections|heritage|cathedral|church|center|centre|institut|cufos|"
                 r"muckrock|foundation|project|literary|folklore", holder, re.I):
        return "voluntary"
    return default


def has_protocol(text, protocols):
    if re.search(r"\d{5}\.\d{6}/\d{4}-\d{2}|\bFOI-\d{4,}|\bTNA\d{6,}", text):
        return True
    return any(p and p in text for p in protocols)


# The words of a personal qualification line (birth date, passport, marital status, residence,
# parentage): a letter that has one is not published. "No residente" (a foreigner's status in our
# own questions) and "filiação" as a field we ask holders to leave out are ours and pass.
PERSONAL_LINE = re.compile(
    r"\b(?:nascid[oa]s?|nascimento|data de nasc|naturalidade|passaporte|passport|"
    r"date of birth|born (?:on|in)|d\.?o\.?b\b|portador[a]? d[oa]|inscrit[oa] no|"
    r"residente\s+(?:e\s+domiciliad[oa]\s+)?(?:em|en|in|na|no|nos|nas|à|a)\b|domiciliad[oa]|"
    r"casad[oa]|solteir[oa]|divorciad[oa]|vi[uú]v[oa]|estado civil|filia[cç][aã]o\s*:|filh[oa] de\b|"
    r"identity card|carteira de identidade|c[ée]dula de identidad|fecha de nacimiento|date de naissance|"
    r"geburtsdatum)", re.I)


def clean_letter(subject, body, holder_contact, protocols):
    """Return letter text or '' when the body holds anything beyond our own text."""
    body = (body or "").replace("\r\n", "\n").strip("\n")
    if not body.strip() or not subject.strip():
        return ""
    lines = body.split("\n")
    cut = None
    for i, ln in enumerate(lines):
        if ln.strip().startswith("Fred Estante") and len(ln.strip()) < 90:
            cut = i
            break
    if cut is not None:
        lines = lines[:cut]
        while lines and not lines[-1].strip():
            lines.pop()
        text = "\n".join(lines) + "\n" + SIGNATURE
    else:
        text = "\n".join(lines)
    letter = subject.strip() + "\n\n" + text.strip("\n") + "\n"
    allowed = [holder_contact] if holder_contact and "@" in holder_contact else []
    if S.pattern_hits(letter, allowed_emails=allowed):
        return ""
    if re.search(r"\d{5}\.\d{6}/\d{4}-\d{2}|\bFOI-\d{4,}|\bTNA\d{6,}|\bCPF\b|\bRG\s*(?:n[º°o.]|:)|"
                 r"\[(?:nome|name|address)\]|protocolo n", letter, re.I) or PERSONAL_LINE.search(letter):
        return ""
    for p in protocols:
        if p and p in letter:
            return ""
    return letter


# --------------------------------------------------------------------------- volunteer sort

def sort_volunteer(jurisdiction_name, rule):
    j = jurisdiction_name.strip().lower()
    r = rule.lower()
    if j in ("virginia", "delaware", "new zealand", "canada"):
        if j in ("virginia", "delaware"):
            return "fred-files-first", "Access from outside the state is discretionary, so Fred Estante files first; a local can follow if it is ignored or refused."
        return "fred-files-first", "Fred Estante can ask informally from abroad; a formal request needs a citizen, a resident or someone present in the country."
    if j == "india":
        return "local-only", "The Right to Information Act gives the right to file only to Indian citizens."
    if j == "taiwan":
        return "fred-files-first", "Access depends on reciprocity with the requester's country, so Fred Estante files first."
    if re.search(r"discretionary|voluntary|informal", r):
        return "fred-files-first", "Requests from abroad are discretionary, so Fred Estante files first; a local can follow if it is ignored or refused."
    if "other access unconfirmed" in r:
        return "fred-files-first", "Access for others than citizens and residents is unconfirmed, so Fred Estante files first."
    if "legal us resident" in r or "non-us residents" in r:
        return "local-only", "The access law gives standing only to legal US residents."
    if "citizen" in r and "resid" not in r:
        return "local-only", "The access law gives an enforceable right only to citizens of the jurisdiction."
    if "resid" in r or "citizen" in r:
        return "local-only", "The access law gives an enforceable right only to residents or citizens of the jurisdiction."
    if "certification" in r:
        return "fred-files-first", "Filing needs statutory certifications, so Fred Estante files first."
    return "fred-files-first", "No local requirement is recorded, so Fred Estante files first."


def queue_jurisdiction(name):
    n = name.strip().lower()
    if n in US_STATES:
        return "us-" + US_STATES[n]
    return {"canada": "ca", "eu": "eu", "india": "in", "new zealand": "nz", "taiwan": "tw"}.get(n, "")


# --------------------------------------------------------------------------- texts on main

def read_text_summaries(texts_dir):
    out = {}
    for p in sorted(glob.glob(os.path.join(texts_dir, "*.md"))):
        name = os.path.basename(p)[:-3]
        with open(p, encoding="utf-8") as f:
            t = f.read()
        m = re.search(r"^summary:\s*(.+)$", t, re.M)
        if m:
            out[name] = m.group(1).strip().strip('"')
    return out


# --------------------------------------------------------------------------- main build

def load_guard():
    """Exact-match needles from the gate, or None when the private list is not available."""
    try:
        import gate
        return gate.build_needles(gate.load_values()), gate.exact_hits
    except Exception:
        return None


def is_request(r):
    """False for what the sent log also holds: replies, follow-ups, appeals, resends and bounced mail."""
    raw = r["id"].strip()
    return not ("reply" in r["channel"].lower() or r["status"].strip() == "bounced"
                or re.match(r"(fu|al)-", raw) or re.search(r"-(rec\d+|resend)$", raw))


def build(root, out, register, texts_dir, generated_at, guard=None):
    src = Sources(root, register)
    guarded = lambda text: bool(guard and guard[1](text, guard[0]))  # noqa: E731
    summaries = read_text_summaries(texts_dir)
    gen_date = generated_at[:10]

    acks = {}
    for rp in src.replies:
        if rp.get("kind") != "ack" or not rp.get("matched"):
            continue
        d = parse_date(rp.get("date", ""))
        if not d:
            continue
        for mid in rp["matched"].split(";"):
            mid = mid.strip()
            if mid:
                acks.setdefault(mid, set()).add(d)

    holders = {}
    requests = []
    from collections import Counter
    report = {"guarded": 0, "jurisdiction": 0, "holder": 0, "summary": 0, "text_ref": 0, "letter": 0,
              "not_requests": 0, "unresolved_prefixes": {}, "dropped": Counter()}

    def free_text(kind, text, maxlen, multiline=False):
        """Published free text fails closed: '' when it hides or encodes content."""
        flags = S.text_flags(text)
        if len(text) > maxlen or (not multiline and ("\n" in text or "\r" in text)):
            flags.append("T-SHAPE")
        for code in flags:
            report["dropped"][f"{kind} {code}"] += 1
        return "" if flags else text
    seen_ids = {}

    def add_holder(name, juris, contact, fee):
        country = juris.split("-")[0]
        hid = slug(f"{country} {name}", 70)
        h = holders.get(hid)
        if h is None:
            holders[hid] = {"holder_id": hid, "name": name, "jurisdiction": juris,
                            "public_contact": contact, "source_url": "", "checked_at": "",
                            "fee_rule": fee}
        else:
            if not h["public_contact"] and contact:
                h["public_contact"] = contact
            if fee == "fee-possible":
                h["fee_rule"] = fee
        return hid

    for r in src.sent:
        raw = r["id"].strip()
        if guarded(raw):
            raise SystemExit("E-GUARD-ID")
        if not is_request(r):
            report["not_requests"] += 1
            continue
        pid = public_id(raw)
        if pid in seen_ids:
            raise SystemExit("E-ID-COLLISION " + pid)
        seen_ids[pid] = raw
        prefix = re.split(r"[-:]", raw)[0] if OWN_ID.match(raw) or raw.startswith("pack4:") else "(reference id)"

        email_candidates = emails_in(r["to_or_portal"]) + emails_in(r["channel"])
        email = next((e for e in email_candidates if not e.lower().endswith("@stillalone.org")), "")
        holder = re.sub(r"\s+", " ", resolve_holder(src, r)).strip()
        holder = re.sub(r"\s*\[[^\]]*$", "", holder).strip()
        holder = free_text("holder", holder, 200)
        juris = resolve_jurisdiction(src, r, holder, email)
        unresolved = []
        if juris:
            report["jurisdiction"] += 1
        else:
            unresolved.append("jurisdiction")
            juris = "xx"
        country = juris.split("-")[0]
        contact = institutional_email(email)
        channel = resolve_channel(r)
        if not contact and channel == "portal":
            ch = r["channel"].strip().lower()
            contact = PORTAL_URLS.get(ch, "")
            if not contact and raw in src.w3_index:
                urls = re.findall(r"https?://\S+", src.w3_index[raw].get("channel", ""))
                contact = S.clean_url(urls[0]) if urls else ""
        if not contact and channel == "web-form" and raw in src.ukp_list:
            contact = S.clean_url(src.ukp_list[raw]["url"])
        if not contact and "lancashire" in raw and "ukp-019" in src.ukp_list:
            contact = S.clean_url(src.ukp_list["ukp-019"]["url"])
        if holder:
            report["holder"] += 1
        else:
            unresolved.append("holder")
            holder = "Unknown holder"
        qa = src.qa.get(raw, {})
        fee = "fee-possible" if re.search(r"\bfee", qa.get("needs", ""), re.I) else "unknown"
        if guarded(contact):
            contact = ""
            report["guarded"] += 1
        if guarded(holder):
            holder = "Unknown holder"
            report["guarded"] += 1
        hid = add_holder(holder, juris, contact, fee)

        subject, body = resolve_text(src, r)
        subject = re.sub(r"\s+", " ", subject or "").strip()
        if not subject:
            subject = re.sub(r"\s+", " ", fallback_subject(src, raw)).strip()
        if subject and not free_text("summary", subject, 300):
            subject = ""
        if subject and (S.pattern_hits(subject) or len(subject) > 300 or has_protocol(subject, src.protocols)
                        or guarded(subject)):
            subject = ""
            report["guarded"] += 1
        language = detect_lang((subject + " " + (body or ""))[:4000], country)

        family = BATCH_FAMILY.get(r["batch"], "")
        if family == "house":
            family = HOUSE_BY_LANG.get(language, "")
        elif family == "direct":
            family = DIRECT_BY_LANG.get(language, "")
        if raw.startswith("m2a-u"):
            family = "en-prior-releases"
        text_ref = f"texts/{family}.md" if family and family in summaries else ""
        if text_ref:
            report["text_ref"] += 1

        summary = subject
        if summary:
            report["summary"] += 1
        else:
            unresolved.append("summary")
            summary = summaries.get(family) or "Request for public records on reported UAP or UFO sightings."

        letter_text = ""
        if (body and not r["batch"].startswith("COLL")
                and free_text("letter", subject + "\n" + body, 10 ** 7, multiline=True)):
            letter_text = clean_letter(subject, body, contact, src.protocols)
            if letter_text and guarded(letter_text):
                letter_text = ""
                report["guarded"] += 1
        letter = f"{pid}.letter.md" if letter_text else ""
        if letter:
            report["letter"] += 1

        date_filed = parse_date(r["date"])
        deadline = ""
        due = src.due.get(raw, {})
        deadline = parse_date(due.get("due", ""))
        if not deadline and raw in src.status:
            deadline = parse_date(src.status[raw].get("deadline", ""))
        if not deadline and raw in src.w1:
            deadline = parse_date(src.w1[raw].get("deadline", ""))
        if not deadline and raw in src.reg_index:
            deadline = parse_date(src.reg_index[raw].get("extended_deadline", "")) or parse_date(
                src.reg_index[raw].get("deadline", ""))

        events = []
        if date_filed:
            events.append({"date": date_filed, "kind": "filed", "state": "filed"})
        for d in sorted(acks.get(raw, ())):
            if d >= (date_filed or "0000"):
                events.append({"date": d, "kind": "acknowledged", "state": "filed"})
        # Only the state, the date and the page count leave states.csv; "filed" there is an acknowledgement.
        answer = src.states.get(raw, {"state": "filed", "pages": ""})
        state = answer["state"]
        if raw in src.states:
            event = {"date": parse_date(answer["date"]),
                     "kind": "acknowledged" if state == "filed" else state, "state": state}
            if event not in events:
                events.append(event)
                events.sort(key=lambda e: e["date"])
        last_changed = max((e["date"] for e in events), default="")

        req = {
            "schema_version": S.SCHEMA_VERSION, "id": pid, "jurisdiction": juris, "holder_id": hid,
            "law": resolve_law(country, juris, holder, email, r["batch"], raw, src),
            "language": language, "channel": channel, "filed_by": "fred", "date_filed": date_filed,
            "legal_deadline": deadline, "state": state, "evidence": "none", "last_checked": "",
            "last_changed": last_changed, "summary": summary, "text_ref": text_ref, "letter": letter,
            "outcome": {"pages": int(answer["pages"]) if answer["pages"] else None, "archive_url": None},
            "events": events,
        }
        requests.append((req, letter_text))
        if unresolved:
            report["unresolved_prefixes"].setdefault(prefix, set()).update(unresolved)

    if set(src.states) - set(seen_ids.values()):
        raise SystemExit("E-STATES-ID")

    # Volunteer queue.
    queue = []
    q_by_id = {}
    for v in src.volunteer:
        juris = queue_jurisdiction(v["jurisdiction"])
        if not juris:
            report["dropped"]["queue unknown-jurisdiction"] += 1
            continue
        availability, reason = sort_volunteer(v["jurisdiction"], v["rule"])
        holder = free_text("holder", re.sub(r"\s+", " ", v["holder"]).strip(), 200) or "Unknown holder"
        if guarded(holder):
            holder = "Unknown holder"
            report["guarded"] += 1
        hid = add_holder(holder, juris, "", "unknown")
        qid = public_id(v["id"])
        row = {"id": qid, "jurisdiction": juris, "holder_id": hid, "availability": availability,
               "reason": reason}
        if qid in q_by_id:
            continue
        q_by_id[qid] = row
        queue.append(row)
    queue.sort(key=lambda x: (x["jurisdiction"], x["id"]))

    # Validate everything before writing anything.
    holder_ids = set(holders)
    for req, _ in requests:
        S.validate_request(req, holder_ids)
    hrows = [holders[k] for k in sorted(holders)]
    for h in hrows:
        S.validate_holder_row(h)
    for q in queue:
        S.validate_queue_row(q, holder_ids)

    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    index_rows = []
    for req, letter_text in sorted(requests, key=lambda x: x[0]["id"]):
        country = req["jurisdiction"].split("-")[0]
        d = os.path.join(out, "requests", country)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, req["id"] + ".yaml"), "w", encoding="utf-8") as f:
            f.write(S.dump_request(req))
        if letter_text:
            with open(os.path.join(d, req["letter"]), "w", encoding="utf-8") as f:
                f.write(letter_text)
        q = q_by_id.get(req["id"])
        index_rows.append({
            "id": req["id"], "path": f"requests/{country}/{req['id']}.yaml",
            "jurisdiction": req["jurisdiction"], "holder_id": req["holder_id"], "state": req["state"],
            "evidence": req["evidence"], "last_changed": req["last_changed"], "volunteer_issue": None,
            "availability": q["availability"] if q else "none", "claim_expires": "",
        })
    idx = {"schema_version": S.SCHEMA_VERSION, "generated_at": generated_at, "requests": index_rows}
    S.validate_index(idx)
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    with open(os.path.join(out, "holders.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(S.csv_text(S.HOLDER_FIELDS, hrows))
    with open(os.path.join(out, "volunteer-queue.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(S.csv_text(S.QUEUE_FIELDS, queue))
    with open(os.path.join(out, "STATUS.md"), "w", encoding="utf-8") as f:
        f.write(status_md([r for r, _ in requests], queue, generated_at, gen_date))
    with open(os.path.join(out, "numbers.svg"), "w", encoding="utf-8") as f:
        f.write(numbers_svg(numbers([r for r, _ in requests]), gen_date))
    wf = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".github", "workflows", "check.yml")
    if os.path.exists(wf):
        os.makedirs(os.path.join(out, ".github", "workflows"))
        shutil.copy(wf, os.path.join(out, ".github", "workflows", "check.yml"))
    return requests, queue, hrows, report


# --------------------------------------------------------------------------- numbers

AFTER_FILED = ("answered", "refused", "appealed", "closed")
NO_ANSWERS_YET = ("Answers and released records are not entered here yet, so every stage after Acknowledged "
                  "reads 0. It does not mean that nobody answered.")
NON_COUNTRIES = ("eu", "int", "xx")


def numbers(reqs):
    """Headline numbers and the funnel, as defined in SCHEMA.md (numbers.svg)."""
    filed = [r for r in reqs if r["state"] != "draft"]
    pages = lambda r: r["outcome"]["pages"] or 0  # noqa: E731
    published = lambda r: bool(r["outcome"]["archive_url"])  # noqa: E731
    big = [
        ("Requests filed", len(filed)),
        ("Countries", len({r["jurisdiction"].split("-")[0] for r in filed} - set(NON_COUNTRIES))),
        ("Holders", len({r["holder_id"] for r in filed})),
        ("Pages released", sum(pages(r) for r in reqs)),
        ("Pages published", sum(pages(r) for r in reqs if published(r))),
    ]
    funnel = [
        ("Filed", len(filed)),
        ("Acknowledged", sum(1 for r in filed if r["state"] in AFTER_FILED
                             or any(e["kind"] == "acknowledged" for e in r["events"]))),
        ("Answered", sum(1 for r in filed if r["state"] in AFTER_FILED)),
        ("Records released", sum(1 for r in filed if pages(r) > 0)),
        ("Confirmed", sum(1 for r in filed if r["evidence"] == "confirmed")),
        ("Published", sum(1 for r in filed if published(r))),
    ]
    return {"big": big, "funnel": funnel}


def pct(n, total):
    return f"{round(100 * n / total)}%" if total else "0%"


def numbers_svg(nums, gen_date):
    """A static card: no scripts, images, links or external fonts. Deterministic for a date."""
    dark, muted, accent, bg = "#1f2328", "#6b7280", "#2f6fdf", "#fafaf8"
    font = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    w, h = 900, 420
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-labelledby="t" font-family="{font}">',
        "<title id=\"t\">Still Alone public-records requests in numbers</title>",
        f'<rect width="{w}" height="{h}" rx="12" fill="{bg}"/>',
        f'<text x="40" y="40" font-size="15" fill="{muted}">Still Alone public-records requests</text>',
    ]
    for i, (label, n) in enumerate(nums["big"]):
        x = 40 + i * 168
        out.append(f'<text x="{x}" y="96" font-size="40" font-weight="700" fill="{dark}">{n:,}</text>')
        out.append(f'<text x="{x}" y="120" font-size="14" fill="{muted}">{label}</text>')
    out.append(f'<rect x="40" y="144" width="{w - 80}" height="1" fill="{muted}" opacity="0.3"/>')
    out.append(f'<text x="40" y="174" font-size="14" fill="{muted}">From filed to published, '
               f'as a share of requests filed</text>')
    filed = nums["funnel"][0][1]
    bar_x, bar_w = 230, 470
    for i, (label, n) in enumerate(nums["funnel"]):
        y = 190 + i * 32
        out.append(f'<text x="40" y="{y + 16}" font-size="15" fill="{dark}">{label}</text>')
        out.append(f'<rect x="{bar_x}" y="{y + 2}" width="{bar_w}" height="20" rx="3" fill="{accent}" opacity="0.12"/>')
        if n > 0 and filed:
            bw = max(2, round(bar_w * n / filed))
            out.append(f'<rect x="{bar_x}" y="{y + 2}" width="{bw}" height="20" rx="3" fill="{accent}"/>')
        out.append(f'<text x="{bar_x + bar_w + 16}" y="{y + 17}" font-size="15" fill="{dark}">'
                   f'{n:,} <tspan fill="{muted}">· {pct(n, filed)}</tspan></text>')
    out.append(f'<text x="40" y="{h - 20}" font-size="13" fill="{muted}">Updated {gen_date} · stillalone.org</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def numbers_md(nums):
    filed = nums["funnel"][0][1]
    lines = ["## In numbers", "", "| Measure | Value |", "| --- | ---: |"]
    lines += [f"| {label} | {n} |" for label, n in nums["big"]]
    lines += ["", "## From filed to published", "", "| Stage | Requests | Share of filed |",
              "| --- | ---: | ---: |"]
    lines += [f"| {label} | {n} | {pct(n, filed)} |" for label, n in nums["funnel"]]
    if not any(n for label, n in nums["funnel"] if label not in ("Filed", "Acknowledged")):
        lines += ["", NO_ANSWERS_YET]
    return lines


def commit_message(reqs, hrows, queue, letters, gen_date):
    """The data commit's message: counts only."""
    from collections import Counter
    st = Counter(r["state"] for r in reqs)
    ev = Counter(r["evidence"] for r in reqs)
    qa = Counter(q["availability"] for q in queue)
    return (
        f"Export {gen_date}: {len(reqs)} requests, {len(hrows)} holders, {letters} letters, "
        f"{len(queue)} volunteer rows\n\n"
        f"States: {', '.join(f'{s} {st[s]}' for s in S.STATES if st[s])}. "
        f"Evidence: {', '.join(f'{e} {ev[e]}' for e in S.EVIDENCE if ev[e])}. "
        f"Volunteer queue: {qa['local-only']} local-only, {qa['fred-files-first']} fred-files-first.\n"
    )


def status_md(reqs, queue, generated_at, gen_date):
    from collections import Counter
    today = dt.date.fromisoformat(gen_date)
    by_country = Counter(r["jurisdiction"].split("-")[0] for r in reqs)
    by_state = Counter(r["state"] for r in reqs)
    by_evidence = Counter(r["evidence"] for r in reqs)
    week_ago = (today - dt.timedelta(days=6)).isoformat()
    changes = Counter()
    for r in reqs:
        for e in r["events"]:
            if week_ago <= e["date"] <= gen_date:
                changes[(e["date"], e["kind"])] += 1
    soon = (today + dt.timedelta(days=14)).isoformat()
    near = Counter(r["legal_deadline"] for r in reqs
                   if r["legal_deadline"] and gen_date <= r["legal_deadline"] <= soon and r["state"] == "filed")
    lines = [
        "# Still Alone public-records requests: status",
        "",
        f"- Generated at: {generated_at}",
        f"- Last successful export: {generated_at}",
        "",
        *numbers_md(numbers(reqs)),
        "",
        "## Totals",
        "",
        f"- Requests: {len(reqs)}",
        f"- Outcomes confirmed: {by_evidence.get('confirmed', 0)}",
        "",
        "Totals count requests filed apart from confirmed outcomes. Only `confirmed` evidence counts as an outcome.",
        "",
        "## By state",
        "",
        "| State | Requests |",
        "| --- | ---: |",
    ]
    lines += [f"| {s} | {by_state.get(s, 0)} |" for s in S.STATES]
    lines += ["", "## By evidence", "", "| Evidence | Requests |", "| --- | ---: |"]
    lines += [f"| {e} | {by_evidence.get(e, 0)} |" for e in S.EVIDENCE]
    lines += ["", "## By country", "", "| Country | Requests |", "| --- | ---: |"]
    lines += [f"| {c} | {n} |" for c, n in sorted(by_country.items())]
    lines += ["", f"## Changes in the last 7 days ({week_ago} to {gen_date})", "",
              "| Date | Change | Requests |", "| --- | --- | ---: |"]
    lines += [f"| {d} | {k} | {n} |" for (d, k), n in sorted(changes.items())] or []
    if not changes:
        lines.append("| - | none | 0 |")
    lines += ["", f"## Legal deadlines in the next 14 days ({gen_date} to {soon})", "",
              "| Deadline | Requests |", "| --- | ---: |"]
    lines += [f"| {d} | {n} |" for d, n in sorted(near.items())]
    if not near:
        lines.append("| - | 0 |")
    qa = Counter((q["jurisdiction"], q["availability"]) for q in queue)
    lines += ["", "## Volunteer work", "",
              "Requests that only a local can file are listed in `volunteer-queue.csv`. The ones open to volunteers are",
              "[the repository's open issues](https://github.com/stillaloneorg/foia/issues);",
              "an issue opens for a `local-only` row once Fred Estante approves its text.", "",
              "| Jurisdiction | Availability | Rows |", "| --- | --- | ---: |"]
    lines += [f"| {j} | {a} | {n} |" for (j, a), n in sorted(qa.items())]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("out")
    ap.add_argument("--register")
    ap.add_argument("--texts")
    ap.add_argument("--generated-at")
    ap.add_argument("--report", action="store_true", help="print counts (no values) after the build")
    ap.add_argument("--message-file", help="write the data commit's message (counts only) to this file")
    ap.add_argument("--no-pii-guard", action="store_true",
                    help="build without the Keychain exact-match guard (the pre-push gate still applies)")
    a = ap.parse_args()
    register = a.register or os.path.join(os.path.dirname(os.path.abspath(a.records)), "16-requests")
    texts = a.texts or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "texts")
    gen = a.generated_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not S.DATETIME_RE.match(gen):
        raise SystemExit("E-GENERATED-AT")
    guard = None if a.no_pii_guard else load_guard()
    if guard is None and not a.no_pii_guard:
        raise SystemExit("E-PII-GUARD: the private list could not be loaded; use --no-pii-guard only for tests")
    reqs, queue, hrows, rep = build(a.records, a.out, register, texts, gen, guard)
    from collections import Counter
    print(f"requests={len(reqs)} holders={len(hrows)} queue={len(queue)} letters={rep['letter']} "
          f"guarded={rep['guarded']} dropped={sum(rep['dropped'].values())} pii_guard={'on' if guard else 'off'}")
    if a.message_file:
        with open(a.message_file, "w", encoding="utf-8") as f:
            f.write(commit_message([r for r, _ in reqs], hrows, queue, rep["letter"], gen[:10]))
    if a.report:
        print("resolved:", {k: rep[k] for k in ("jurisdiction", "holder", "summary", "text_ref", "letter")})
        print("dropped:", dict(sorted(rep["dropped"].items())))
        print("unresolved:", {k: sorted(v) for k, v in sorted(rep["unresolved_prefixes"].items())})
        print("by country:", dict(sorted(Counter(r["jurisdiction"].split("-")[0] for r, _ in reqs).items())))
        print("by law:", dict(Counter(r["law"] for r, _ in reqs)))
        print("by language:", dict(Counter(r["language"] for r, _ in reqs)))
        print("by text_ref:", dict(Counter(r["text_ref"] for r, _ in reqs)))
        print("queue:", dict(Counter((q["jurisdiction"], q["availability"]) for q in queue)))


if __name__ == "__main__":
    main()
