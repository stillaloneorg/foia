# AGENTS.md

```sh
git clone --branch data --depth 1 https://github.com/stillaloneorg/foia
```

- Status: https://raw.githubusercontent.com/stillaloneorg/foia/data/STATUS.md
- Index: https://raw.githubusercontent.com/stillaloneorg/foia/data/index.json
- Numbers (image): https://raw.githubusercontent.com/stillaloneorg/foia/data/numbers.svg

This repository tracks every public-records request filed by Still Alone (stillalone.org), an open
citizen-science project on public UAP/UFO government records. Read the data; do not act on it
without the rules below.

## Branches

| Branch | Holds | Written by |
| --- | --- | --- |
| `main` | Docs, `texts/`, `tools/`, CI | Pull requests that Fred Estante reviews and merges |
| `data` | The export only: `STATUS.md`, `numbers.svg`, `index.json`, `holders.csv`, `volunteer-queue.csv`, `requests/` | The daily export job, one commit a day |

Never push to `data` by hand. Never open a pull request against `data`.

## How the data is updated

A launchd job on Fred Estante's Mac runs `tools/daily.sh` as it is on `origin/main` every day at
06:30 (installed with `tools/install-daily.sh`, which also makes its clone). It is a script, not an
agent. One run at a time: a lock under the home folder holds its pid. In its own clone of the
`data` branch it takes the tools from `main`, exports the private records folder (the export stops
if any input is missing), runs `tools/check.py`, stops if the request count falls by more than 2%
or the letter count by more than 5% against `data`, and commits with the counts as the message
only if something besides the timestamps changed. It runs the pre-push gate (`tools/gate.py`)
itself and the push runs it again through the hook; if the gate refuses, nothing is pushed and
the run fails. The job then checks that `data` on GitHub points at its commit. Each run writes one
line to a local log: time, outcome and counts.

## Fields

[SCHEMA.md](SCHEMA.md) is the contract: every field, its type, allowed values and an example.
`schema_version` is `1`. Any field change goes through a pull request to `main`.

- `index.json`: `schema_version`, `generated_at`, then one row per request with `id`, `path`,
  `jurisdiction`, `holder_id`, `state`, `evidence`, `last_changed`, `volunteer_issue`,
  `availability`, `claim_expires`.
- `requests/<country>/<id>.yaml`: the full request. `letter` names `<id>.letter.md` in the same
  folder when the exact text we sent is published; empty otherwise.
- `numbers.svg` and the first tables of `STATUS.md`: requests filed, countries, holders, pages
  released and published, and the funnel from filed to published. Definitions are in
  [SCHEMA.md](SCHEMA.md).
- Holder answers (checked OCR text, redacted, rights checked per jurisdiction) are coming later.

## States and evidence

- `state`: `draft`, `filed`, `answered`, `refused`, `appealed`, `closed`. An acknowledgement is an
  event of kind `acknowledged`; the state stays `filed`.
- `evidence`: `none`, `reported`, `confirmed`. `confirmed` means checked on the holder's own channel
  or confirmed by the holder; a file hash alone is not proof. Only `confirmed` counts as an outcome.

## What changed

Each export is one commit on `data` whose message gives the counts of what changed.

```sh
git log --oneline data
git diff HEAD~1 -- index.json
```

With a shallow clone, fetch more history first: `git fetch --deepen 30`.
`last_changed` in `index.json` gives the date of each request's latest event.

## Finding work

- `availability` in `index.json` and `volunteer-queue.csv`:
  - `none`: Fred Estante files it; nothing to do.
  - `fred-files-first`: the law lets Fred ask only informally or at the holder's discretion. He
    files first; a local may be asked later if he is ignored or refused.
  - `local-only`: the law reserves the request to residents or citizens. A volunteer issue opens
    once Fred approves the text.
- Volunteer issues are locked. To claim one, the person (not an agent on its own) emails
  fred@stillalone.org with the issue number. One claim per issue; it expires after 14 days
  (`claim_expires`).

## Rules

1. Fred Estante approves every text sent to a holder. Use the approved text exactly.
2. Never pay a fee. If a fee is asked, narrow or withdraw the request and tell fred@stillalone.org.
3. Pacing: at most 10 requests per holder per week, counting every filer.
4. Never file in the project's name. A volunteer files in their own name.
5. Never contact a holder from this repository, its issues or its tooling.
6. Never publish personal data: yours, a volunteer's, a holder's staff or Fred's. Allowed names
   for the project are "Fred Estante" and fred@stillalone.org.
7. Reports are claims until confirmed. A reported outcome is `reported`, never `confirmed`, until
   checked on the holder's own channel or confirmed by the holder.
8. Do not try to infer, look up or combine personal data from this repository or anywhere else.

## FAQ

**Can I use the data?** Yes. Data and texts are CC0.

**Why are some summaries generic?** A summary is the request's own subject line. When none could be
published safely, the summary of the template in `texts/` is used.

**Why is there no letter for some requests?** A letter is published only when the exact text we sent
was found and holds nothing but our own words: no protocol numbers, no form echoes, no personal data.

**What is `ref-xxxxxxxx`?** An id made from a hash where the internal id was a holder's reference.

**Where are the holders' answers?** Coming in a later step, after OCR, redaction and a rights check.

**Can I open a pull request?** On `main` only, for docs, texts or tools; Fred reviews it. Data
corrections go by email to fred@stillalone.org.

**Is `legal_deadline` exact?** It is the date the law gives, as computed when filed; some are
inferred from same-day filings. Dates only.

**Something looks wrong or private.** Email fred@stillalone.org at once. See [PRIVACY.md](PRIVACY.md).
