# Contributing

Still Alone files public-records requests about UAP/UFO records itself: Fred Estante files
everything the law lets him file, including informal or discretionary requests from abroad.
Volunteers help only where that is not enough.

## Who can help

You can help with a request when:

- the law reserves the request to residents or citizens and you are one (`local-only`), or
- a local has a clear advantage: Fred's discretionary request was ignored or refused and you have
  an enforceable right, a fee is avoided, an in-person inspection is needed, or your route is faster.

These requests are listed in `volunteer-queue.csv` on the `data` branch, and each one that needs a
volunteer gets an issue.

## How to claim

1. Issues are locked, so please do not comment. Email fred@stillalone.org with the issue number
   in the subject.
2. Fred Estante confirms your claim by email. One claim per issue; it expires after 14 days.
3. A pseudonym is fine. We post a neutral update on the issue ("claimed", "filed, reported",
   "confirmed") under your pseudonym only if you ask for that.

## How to file

- File in your own name, with the approved text exactly as written. Any change needs Fred's word.
- Never pay a fee. If one is asked, narrow or withdraw the request and tell us.
- Never file in Still Alone's name.
- After filing, email fred@stillalone.org the filing date and the holder. Nothing else is needed:
  do not send receipts, reference numbers or your own personal details.
- If records are released to you, tell us, and send them as described below.

## When records are released to you

We publish a file only when we can show that it came from the holder.

1. Keep the holder's email exactly as it arrived. Forward it **as an attachment** (an `.eml` file) to
   fred@stillalone.org. A normal forward removes the holder's digital signature. If the files came
   by a public link or portal, send us the link and the holder's cover letter instead.
2. We check the digital signature of the email (DKIM), which shows that the holder's server sent it
   and that the attachments were not changed, and we record the SHA-256 of each file as it arrived.
3. If the signature is missing or does not check out, we write to the holder's public address and
   ask it to confirm the reference number and the number of pages.
4. We compare the holder's letter with the approved text and note what was answered, partly answered
   or refused.
5. Your own details in the email and the letter stay private: we remove them before anything is
   published. The records then go through the same personal-data check as every other record.

A file that cannot be proved this way is not published as a released record. Tell us anyway: it may
show us what to ask for.

## Removal requests

To ask for anything to be removed from this repository, email fred@stillalone.org with the file
path or request id. We answer every request.

## Takedown

If personal data is ever found here after publication, the repository is made private at once,
Fred is told, and the repository is deleted and recreated from a clean export. A later commit does
not erase Git history, so we never rely on one.

## Changes to docs, texts or tools

Open a pull request on `main`. Fred Estante reviews and merges every change. Every commit carries a
`Signed-off-by:` line.
