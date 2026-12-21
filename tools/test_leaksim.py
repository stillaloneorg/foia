"""The leak simulation runs on the fake persona and classifies the `expect: pass` cases.

Run: python3 -m unittest discover tools   (needs the records folder on this Mac; skipped without it)

Every case not marked deliberate must end blocked or dropped (expect block), ok-pass or a counted
needle-hit drop of a record or letter (expect pass), not covered or n/a.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import leaksim as L  # noqa: E402

CASE_FILES = [os.path.join(HERE, "leakcases", f) for f in ("base.jsonl", "fable.jsonl", "astra.jsonl", "fable-r2.jsonl", "astra-r2.jsonl")]
VALUES = os.path.join(HERE, "leakcases", "fake-values.json")
RECORDS = os.environ.get("FOIA_RECORDS", L.DEFAULT_RECORDS)


class TransformTest(unittest.TestCase):
    def test_tokens_and_transforms(self):
        with open(VALUES, encoding="utf-8") as f:
            toks = L.tokens(json.load(f))
        self.assertEqual(toks["middle"], "Augusto Montenegro")
        self.assertEqual(toks["street_number"], "742")
        self.assertEqual(L.render("{phone|no55|no9}", toks), "11" + "87654321")
        self.assertEqual(L.render("{phone|local}", toks), "9" + "87654321")
        self.assertEqual(L.render("{fullname|initials}", toks), "F. A. M. Estante")
        self.assertEqual(L.render("{other1|digits}", toks), "703158426")
        self.assertEqual(L.render("{other1|lower|dashed}", toks), "safakemb@gmail-com")
        self.assertEqual(L.render("{cpf|first9}", toks), "123.456.789")
        with self.assertRaises(L.Invalid):
            L.render("{fullname|rot13}", toks)
        with self.assertRaises(L.NotApplicable):
            L.render("{street|dotted}", toks)


@unittest.skipUnless(os.path.isdir(RECORDS), "records folder not on this machine")
class LeaksimTest(unittest.TestCase):
    def test_no_case_leaks(self):
        for path in CASE_FILES:
            with self.subTest(cases=os.path.basename(path)):
                results = L.simulate(path, values_path=VALUES, records=RECORDS, jobs=6)
                with open(path, encoding="utf-8") as f:
                    cases = [json.loads(line) for line in f if line.strip()]
                self.assertEqual([r[0] for r in results], [c["id"] for c in cases])
                by_id = {r[0]: r for r in results}
                self.assertEqual(L.failed(results), [])
                for c in cases:
                    outcome = by_id[c["id"]][3]
                    if c.get("scope") == "deliberate":
                        continue
                    if c["channel"].startswith("out-of-scope:"):
                        self.assertEqual(outcome, "not-covered", c["id"])
                    elif c["expect"] == "pass":
                        # A record or letter that names a needle word is left out and counted.
                        self.assertIn(outcome, ("ok-pass", "dropped") if c["channel"].startswith(("csv:", "letter:"))
                                      else ("ok-pass",), c["id"])
                    else:
                        self.assertIn(outcome, ("blocked", "dropped", "n/a"), c["id"])


if __name__ == "__main__":
    unittest.main()
