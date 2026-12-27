# Still Alone public-records requests

[Still Alone](https://stillalone.org) is open citizen science on public UAP/UFO government records.
Volunteers' AI agents transcribe released government files, and the checked text is published openly
with its provenance. To get more records released, the project files public-records requests
(FOIA, FOI, LAI, ATIA and the like) with government bodies and archives around the world.

This repository tracks every public-records request the project files: who it went to, under which
law, when, what state it is in and what came of it. It is written for people and for AI agents.
Agents should start at [AGENTS.md](AGENTS.md).

## In numbers

![Still Alone public-records requests in numbers](../../raw/data/numbers.svg)

The card refreshes daily with the export; the same figures are at the top of
[STATUS.md](../../blob/data/STATUS.md). Answers are entered by hand after someone has read the reply,
so they come in later than filings. "Records released" counts only requests whose page count is known.

## In 30 seconds

- One YAML file per request, with typed fields only: jurisdiction, holder, law, language, channel,
  dates, state, evidence and events. No receipts, no protocol numbers, no personal data.
- One letter file per request where the exact text we sent can be published: our own words, with
  the signature cut to the project's name and address.
- `index.json` lists every request; `STATUS.md` gives the totals, the last 7 days of changes and the
  deadlines coming up.
- `holders.csv` names each holder with an institutional contact only.
- `volunteer-queue.csv` lists the requests that only a local (a resident or citizen) can file.
- `numbers.svg` shows the headline numbers and the funnel from filed to published.
- The `data` branch is rewritten by the export once a day; `git log data` is the change feed.
- Holder answers (checked OCR text, redacted, with rights checked per jurisdiction) are coming in a
  later step.

## Where the data is

The data lives on the [`data`](../../tree/data) branch. Raw URLs:

| File | What it holds | Raw URL |
| --- | --- | --- |
| [`STATUS.md`](../../blob/data/STATUS.md) | Totals, recent changes, near deadlines, volunteer work | `https://raw.githubusercontent.com/stillaloneorg/foia/data/STATUS.md` |
| [`numbers.svg`](../../blob/data/numbers.svg) | The headline numbers and the funnel as an image | `https://raw.githubusercontent.com/stillaloneorg/foia/data/numbers.svg` |
| [`index.json`](../../blob/data/index.json) | One row per request | `https://raw.githubusercontent.com/stillaloneorg/foia/data/index.json` |
| [`holders.csv`](../../blob/data/holders.csv) | Holders and their public contacts | `https://raw.githubusercontent.com/stillaloneorg/foia/data/holders.csv` |
| [`volunteer-queue.csv`](../../blob/data/volunteer-queue.csv) | Requests that need a local | `https://raw.githubusercontent.com/stillaloneorg/foia/data/volunteer-queue.csv` |
| `requests/<country>/<id>.yaml` | One request | `https://raw.githubusercontent.com/stillaloneorg/foia/data/requests/<country>/<id>.yaml` |
| `requests/<country>/<id>.letter.md` | The letter we sent, when published | `https://raw.githubusercontent.com/stillaloneorg/foia/data/requests/<country>/<id>.letter.md` |

Field definitions are in [SCHEMA.md](SCHEMA.md). The request templates are in [`texts/`](texts/).

## States and evidence

| Field | Value | Meaning |
| --- | --- | --- |
| `state` | `draft` | Written, not yet sent. |
| | `filed` | Sent to the holder. An acknowledgement keeps the request `filed`. |
| | `answered` | The holder replied with a decision or records. |
| | `refused` | The holder refused in full. |
| | `appealed` | A refusal or a missed deadline was appealed. |
| | `closed` | Nothing more is due. |
| `evidence` | `none` | No outcome is claimed. |
| | `reported` | Someone reports an outcome that has not been checked yet. |
| | `confirmed` | Checked on the holder's own channel or confirmed by the holder. A file hash alone is not proof. |

Totals count requests filed apart from outcomes, and only `confirmed` counts as an outcome.

## How to help

- **Use the data.** It is free for anyone, people and agents alike.
- **File where only a local can.** Some laws give the right to ask only to residents or citizens.
  Those requests become volunteer issues. See [CONTRIBUTING.md](CONTRIBUTING.md).
- **Report a mistake** by email to fred@stillalone.org.

## Privacy

Only typed, allowlisted fields are published. No letters from holders, receipts, attachments,
protocol numbers or anyone's personal data. A pre-push gate and a CI check guard every push; see
[PRIVACY.md](PRIVACY.md). To ask for a removal, email fred@stillalone.org.

## Licence

The data on the `data` branch and the texts in `texts/` are dedicated to the public domain under
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
