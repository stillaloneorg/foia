# Schema

`schema_version: 1`. The schema is built into `tools/schema.py`; `tools/check.py` enforces it in CI
and `tools/export.py` before writing. A change to any field goes through a pull request to `main`.

General rules:

- Dates are `YYYY-MM-DD` strings. An unknown or empty date is `""`.
- Enumerations are closed: any other value is rejected. Unknown keys are rejected.
- Ids are lower case `[a-z0-9-]`. An id that was a holder's reference internally is published as
  `ref-` plus 8 hex characters of a hash.
- `jurisdiction` is a lower-case ISO 3166-1 alpha-2 code, optionally followed by `-` and a
  subdivision code (`us-tx`, `br-sp`). `eu` is the European Union, `int` an intergovernmental body.
  The first part is the folder under `requests/`.
- URLs are scheme, host and path only, from a host allowlist (government, parliament, military,
  academic and intergovernmental hosts): no query, fragment, account, session or protocol ids.

## Request: `requests/<country>/<id>.yaml`

Every value is written as JSON on its own line (valid YAML). Fields appear in this order.

| Field | Type | Allowed values | Example |
| --- | --- | --- | --- |
| `schema_version` | integer | `1` | `1` |
| `id` | string | `[a-z0-9-]`, at most 64 characters, equal to the file name | `"ukp-003"` |
| `jurisdiction` | string | see above | `"gb"` |
| `holder_id` | string | a `holder_id` in `holders.csv` | `"gb-cambridgeshire-constabulary"` |
| `law` | enum | see below | `"gb-foia"` |
| `language` | enum | ISO 639-1 code of the letter, or `und` | `"en"` |
| `channel` | enum | `email`, `portal`, `web-form`, `post`, `other` | `"web-form"` |
| `filed_by` | enum | `fred`, `volunteer` | `"fred"` |
| `date_filed` | date | | `"2026-12-19"` |
| `legal_deadline` | date | the reply date the law gives, when known | `"2027-01-11"` |
| `state` | enum | `draft`, `filed`, `answered`, `refused`, `appealed`, `closed` | `"filed"` |
| `evidence` | enum | `none`, `reported`, `confirmed` | `"none"` |
| `last_checked` | date | when the holder's channel was last checked | `""` |
| `last_changed` | date | date of the latest event | `"2026-12-19"` |
| `summary` | string | one line, at most 300 characters: our subject line, or the template summary | `"Request for UFO and UAP incident records and retention schedule"` |
| `text_ref` | string | `texts/<name>.md` on `main`, or `""` | `"texts/gb-police-incident-log.md"` |
| `letter` | string | `"<id>.letter.md"` (same folder) or `""` | `"ukp-003.letter.md"` |
| `outcome.pages` | integer or null | pages the holder released, when the count is known | `null` |
| `outcome.archive_url` | string or null | an allowlisted URL of the published record | `null` |
| `events[]` | list | each `{"date", "kind", "state"}` | see below |

`events[].kind`: `filed`, `acknowledged`, `answered`, `refused`, `appealed`, `closed`, `reported`,
`confirmed`. `events[].state` is the request's state after the event (an acknowledgement keeps
`filed`).

```yaml
outcome:
  pages: null
  archive_url: null
events:
  - {"date": "2026-12-19", "kind": "filed", "state": "filed"}
```

`law` values:

| Value | Law |
| --- | --- |
| `br-lai` | Brazil, Lei 12.527/2011 (Lei de Acesso à Informação) |
| `us-foia` | United States, Freedom of Information Act (5 U.S.C. 552) |
| `us-state-records` | A US state's public-records law |
| `gb-foia` | United Kingdom, Freedom of Information Act 2000 or Freedom of Information (Scotland) Act 2002 |
| `ie-foi` | Ireland, Freedom of Information Act 2014 |
| `ca-atia` | Canada, Access to Information Act |
| `au-foi` | Australia, Freedom of Information Act 1982 |
| `nz-oia` | New Zealand, Official Information Act 1982 |
| `eu-1049` | European Union, Regulation (EC) No 1049/2001 |
| `ar-27275` | Argentina, Ley 27.275 |
| `mx-lgtaip` | Mexico, Ley General de Transparencia y Acceso a la Información Pública |
| `cl-20285` | Chile, Ley 20.285 |
| `pe-27806` | Peru, Ley 27806 |
| `co-1712` | Colombia, Ley 1712 de 2014 |
| `uy-18381` | Uruguay, Ley 18.381 |
| `es-19-2013` | Spain, Ley 19/2013 |
| `in-rti` | India, Right to Information Act 2005 |
| `access-law` | Another national access-to-information or archives law |
| `voluntary` | No enforceable right: a reference, permission or informal request |
| `unknown` | Not determined |

## Letter: `requests/<country>/<id>.letter.md`

The exact body we sent, our own text only. The first line is the subject, then a blank line, then the
body. Any signature is cut to:

```text
Fred Estante
Still Alone — stillalone.org
fred@stillalone.org
```

A letter is left out when the body cannot be found or holds anything beyond our text (form echoes,
receipts, protocol numbers, personal data). Portal texts that were sent without a signature are
published without one.

## Index: `index.json`

```json
{"schema_version": 1, "generated_at": "2026-12-20T21:00:00Z", "requests": [ ... ]}
```

| Field | Type | Allowed values | Example |
| --- | --- | --- | --- |
| `schema_version` | integer | `1` | `1` |
| `generated_at` | string | `YYYY-MM-DDTHH:MM:SSZ` (UTC) | `"2026-12-20T21:00:00Z"` |
| `requests[].id` | string | as in the request | `"ukp-003"` |
| `requests[].path` | string | `requests/<country>/<id>.yaml` | `"requests/gb/ukp-003.yaml"` |
| `requests[].jurisdiction` | string | as in the request | `"gb"` |
| `requests[].holder_id` | string | as in the request | `"gb-cambridgeshire-constabulary"` |
| `requests[].state` | enum | as in the request | `"filed"` |
| `requests[].evidence` | enum | as in the request | `"none"` |
| `requests[].last_changed` | date | as in the request | `"2026-12-19"` |
| `requests[].volunteer_issue` | integer or null | the GitHub issue number, when one is open | `null` |
| `requests[].availability` | enum | `none`, `fred-files-first`, `local-only` | `"none"` |
| `requests[].claim_expires` | date | 14 days after a confirmed claim, or `""` | `""` |

## Holders: `holders.csv`

| Column | Type | Allowed values | Example |
| --- | --- | --- | --- |
| `holder_id` | string | `<country>-<slug of the name>` | `gb-cambridgeshire-constabulary` |
| `name` | string | the holder's name, one line | `Cambridgeshire Constabulary` |
| `jurisdiction` | string | see above | `gb` |
| `public_contact` | string | an institutional email or an allowlisted portal or form URL, or empty | `https://www.cambs.police.uk/rqo/request/ri/request-information/foi/forms/v1/foi-request-form/` |
| `source_url` | string | the official page where the contact was checked, or empty | |
| `checked_at` | date | when it was checked, or empty | |
| `fee_rule` | enum | `unknown`, `fee-possible` | `unknown` |

Personal mailboxes of staff are never published; such a holder has an empty `public_contact`.

## Volunteer queue: `volunteer-queue.csv`

| Column | Type | Allowed values | Example |
| --- | --- | --- | --- |
| `id` | string | the request or lead id | `an-015` |
| `jurisdiction` | string | see above | `ca` |
| `holder_id` | string | a `holder_id` in `holders.csv` | `ca-library-and-archives-canada` |
| `availability` | enum | `fred-files-first`, `local-only` | `fred-files-first` |
| `reason` | string | one neutral sentence | `Fred Estante can ask informally from abroad; ...` |

`fred-files-first`: the law lets Fred ask only informally or at the holder's discretion, so he files
first. `local-only`: the law reserves the request to residents or citizens.

## Numbers: `numbers.svg` and the top of `STATUS.md`

`numbers.svg` is a static image at the root of the `data` branch (no scripts, images, links or
external fonts; `tools/check.py` refuses any other `.svg`). `STATUS.md` opens with the same figures
as two tables. All counts come from the published requests:

| Figure | Definition |
| --- | --- |
| Requests filed | requests whose `state` is not `draft` |
| Countries | distinct first parts of `jurisdiction` among filed requests, `eu` and `int` left out |
| Holders | distinct `holder_id` among filed requests |
| Pages released | sum of `outcome.pages` |
| Pages published | sum of `outcome.pages` where `outcome.archive_url` is set |

The funnel counts filed requests, each stage as a share of requests filed:

| Stage | Definition |
| --- | --- |
| Filed | `state` is not `draft` |
| Acknowledged | an `acknowledged` event, or `state` is `answered`, `refused`, `appealed` or `closed` |
| Answered | `state` is `answered`, `refused`, `appealed` or `closed` |
| Records released | `outcome.pages` > 0 |
| Confirmed | `evidence` is `confirmed` |
| Published | `outcome.archive_url` is set |

The footer gives the export date: `Updated YYYY-MM-DD · stillalone.org`.

## Texts: `texts/<name>.md` (main)

Front matter `id` (equal to the file name), `language` (as above) and `summary` (one neutral
sentence, quoted), then the template body with bracketed placeholders and the signature above.
