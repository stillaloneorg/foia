# Privacy guard

No check can prove that nothing ever leaks. The real guard is to publish only typed, allowlisted
fields and never holders' letters. The rest catches mistakes before they leave the Mac. Every step
fails closed: if in doubt, nothing is published.

The project's founder appears here only as "Fred Estante" or "Frederico Estante" and
fred@stillalone.org. His full legal name, tax number, postal address, phone and any other
identifier or account number never appear in any file, file name, commit or message.

Threat model: the guard catches every accidental form of that data, meaning anything that can come
from a pasted reply, a portal echo, OCR, a form, a spreadsheet, line wrapping, formatting or masking.

Accepted risk (Fred F82a, 20/12): a deliberate disguise of the founder's data (layered encodings, per-character escapes, numbers spelled out) is out of scope; only FOIA's agents write to this repository.

1. **Allowlist export with a closed schema.** `tools/export.py` writes only the fields in
   [SCHEMA.md](SCHEMA.md). Kinds and states are closed lists, dates are typed, and unknown keys,
   YAML tags and multi-line values are rejected. No holders' letters, receipts, attachments or
   protocol numbers. Summaries are our own subject lines or the template summaries in `texts/`.
   Our own request letters (`requests/<country>/<id>.letter.md`) are published only when the
   exact text was found and holds nothing beyond our words; a letter with a protocol number, a
   personal-data shape, a personal qualification line (birth date, passport, marital status,
   residence, parentage, identity card) or a match on the private list is left out. URLs are scheme, host and path from a host allowlist. File names are
   built only from country codes and request ids.
   Published free text (letters, summaries, holder names) also fails closed on anything that
   hides or encodes content: invisible format characters (zero-width, soft hyphen, bidi
   controls), a word mixing Latin with Cyrillic, Greek or Armenian letters (H and one Greek letter,
   as in Hα, passes), digits other than 0-9, HTML entities (a plain `&amp;` passes), `%XX`
   escapes, quoted-printable (two `=XX` in a row or a soft line break), base64-like runs of 16 or more characters, and
   spelled-out email addresses (`[at]`, `at ... dot ...`). The letter or field is left out: a
   summary falls back to the template summary, a holder name to "Unknown holder". A holder name
   or contact that matches the private list is replaced the same way and counted; an id that
   matches it stops the export. A missing or unreadable input stops the export too.
2. **Pre-push gate on the Mac, on every push to every branch** (`tools/gate.py`, installed by
   `tools/install-hooks.sh`, which refuses to install while `core.hooksPath` is set). It reads
   every entry of the tree of every commit being pushed (merges included) with `git ls-tree` and
   `git cat-file`, so `export-ignore` hides nothing, and refuses any entry that is not a regular
   file (symlinks, submodules). It reads every commit and annotated tag object whole, every header
   included, and applies the free-text rules of item 1 to them, and checks the branch and tag
   names. It does an exact match
   against a private list kept in the Keychain (`cred get stillalone/foia-pii/prod/<key>`): the tax
   number in every format, the phone with and without +55 and the leading 9, the street alone and
   with its number, the street's proper name near its number, the postcode with and without its
   leading zero, the tax number's first nine digits and masked forms that show six of its digits
   in place, each part of the name alone and in pairs, any run of its parts written together (with or
   without its particles), the initials with the surname (all
   initials, or the first name in full, surname first or last, or run together), and other
   identifiers, their digits with any separator, and an email's local part alone (Gmail aliases
   folded, inside GitHub noreply addresses too).
   Text is read in several ways before matching: Unicode NFKC, format characters removed,
   Cyrillic and Greek look-alikes mapped to Latin, any decimal digits read as 0-9, HTML entities
   and percent escapes decoded until nothing changes, words rejoined across a hyphenated line
   break (bare, or after a hyphen of any kind), Cyrillic read for sound, base64-like and
   quoted-printable tokens decoded and read too, no accents, stroke letters (ø, ł, đ) to their
   base letters and lower case. Letters lost in a bad decode (mojibake, U+FFFD, a JSON escape)
   match any short run. It also matches a compact view of the whole text (letters and digits
   only, across line breaks) for the multi-word and numeric values, digits spelled as Portuguese
   or English words, and common OCR swaps (O and 0, l and 1, S and 5, B and 8, rn and m). The fixed bot address and GitHub's noreply addresses pass
   the email pattern in commit and tag metadata; the exact match still reads them. If the list
   cannot be loaded (each Keychain read has 20 seconds), the push is refused. It prints only codes
   and Git blob ids, never a path, a value or the text it matched. The daily export job
   (`tools/daily.sh`, always run as it is on `origin/main`) runs the gate itself before
   `git push` and again through the hook, and fails closed: a refusal, a Keychain that cannot be
   read, a failed check, or a request count that falls by more than 2% or a letter count by more
   than 5% against the data branch stops the run before anything leaves the Mac. Its log holds
   time, outcome and counts only.
3. **Pattern check in CI, with no secrets** (`tools/check.py`): anything shaped like a CPF or CNPJ,
   a phone, a postcode or a street, or an email not on the allowlist (holders' public contacts and
   the project's mailboxes). `holders.csv` is exempt only from the street and postcode patterns.
   CI runs on every branch and pull request and prints only codes and paths. The private values
   never go to GitHub. It also applies the
   free-text rules of item 1 to letters, `texts/`, summaries and holder names, so the gate
   refuses them too.
4. **Leak simulation.** `tools/leaksim.py` injects known values, disguised in many ways, at each
   place data enters the pipeline (records CSVs, letters, templates, Git metadata) and reports
   whether the export, the check or the gate stops them. It prints the outcome and the length of
   each payload, never the payload. It needs the private records folder, so it runs on the Mac,
   not in CI: with a fake persona in the tests, and with `--keychain` against the real list. The
   cases are in `tools/leakcases/` (`base.jsonl` and two red-team rounds, `fable.jsonl`,
   `astra.jsonl`, `fable-r2.jsonl` and `astra-r2.jsonl`). None may end `LEAKED`,
   `false-positive` or `invalid`, except the cases marked `"scope": "deliberate"`, which are
   scored in their own section (the accepted risk above). An expected pass counts only when its
   text is published and the export lost nothing else, every letter included. A holder or letter
   that holds a word equal to an entry of the private list (a place spelled like a part of the
   name) is left out and counted as a needle hit, and the case is scored `dropped`. A case on a
   column the export never publishes (a reply's sender, a protocol) is marked
   `"unpublished": true` and passes when nothing is refused or lost.
5. **Bot identity.** Commits are made as `Still Alone export <fred@stillalone.org>`, never with the
   machine's own Git identity.
6. **No public comments.** Issues are locked. Volunteers claim and report by email to
   fred@stillalone.org with the issue number, and a neutral update is posted under their
   pseudonym only if they ask.
7. **The public repository is new,** built from a clean export, never the private one switched to
   public, so old issues, Actions logs and orphan commits do not come with it.
8. **Fred Estante reads the whole first export** before the public date. Any later change to the
   fields or the schema goes through a pull request to `main` that he merges.
9. **Takedown.** On any hit after publication, the repository is made private at once, Fred is
   told, and it is deleted and recreated from a clean export. A later commit does not erase Git
   history.

Holder answers will be published only after OCR, the same exact-match check on every page,
redaction and a rights check per jurisdiction. That step is not built yet.

## What the guard does not cover

The gate and the check see only what is pushed from a Mac with the hook installed. They do not
see:

- GitHub issues, comments, pull request titles and bodies, reviews, Discussions or the wiki;
- edits, merges and squash merges made on github.com, which take the account's profile name and
  email (keep the profile name to "Fred Estante" and the email private);
- a push from a clone without the hook, with `--no-verify`, or with a stale hook copy (CI then
  runs only the pattern check, after the push is public);
- commits already known to another remote, which the gate does not re-read;
- email to holders and anything sent outside Git;
- Actions logs, if a future step prints what it checked;
- the archive repository and the documents it publishes, including PDF metadata and form fields.

An id that is not one of ours is published as `ref-` and 8 hex characters of its SHA-1; a
low-entropy value pasted as an id could be guessed from it, so the export stops when a raw id
matches the private list.
