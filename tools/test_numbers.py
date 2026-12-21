"""numbers.svg: the definitions and the check's rule for the one image allowed.

Run: python3 -m unittest discover tools
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check as C  # noqa: E402
import export as E  # noqa: E402


def req(state="filed", evidence="none", pages=None, url=None, juris="gb", holder="gb-a", acked=False):
    events = [{"date": "2026-12-01", "kind": "filed", "state": "filed"}]
    if acked:
        events.append({"date": "2026-12-02", "kind": "acknowledged", "state": "filed"})
    return {"state": state, "evidence": evidence, "jurisdiction": juris, "holder_id": holder,
            "outcome": {"pages": pages, "archive_url": url}, "events": events}


class NumbersTest(unittest.TestCase):
    def test_definitions(self):
        reqs = [
            req("draft"),
            req(acked=True),
            req("answered", "confirmed", 10, "https://www.stillalone.org/archive/x", "us-tx", "us-b"),
            req("refused", juris="int", holder="int-c"),
        ]
        n = E.numbers(reqs)
        self.assertEqual(n["big"], [("Requests filed", 3), ("Countries", 2), ("Holders", 3),
                                    ("Pages released", 10), ("Pages published", 10)])
        self.assertEqual([v for _, v in n["funnel"]], [3, 3, 2, 1, 1, 1])
        svg = E.numbers_svg(n, "2026-12-20")
        self.assertEqual(svg, E.numbers_svg(n, "2026-12-20"))
        self.assertIn("Updated 2026-12-20", svg)
        self.assertFalse(any(x in svg.lower() for x in C.SVG_FORBIDDEN))

    def test_check_allows_only_a_clean_numbers_svg(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "index.json"), "w").close()
            with open(os.path.join(d, "numbers.svg"), "w", encoding="utf-8") as f:
                f.write(E.numbers_svg(E.numbers([req()]), "2026-12-20"))
            os.makedirs(os.path.join(d, "requests"))
            with open(os.path.join(d, "requests", "other.svg"), "w", encoding="utf-8") as f:
                f.write("<svg ></svg>\n")
            codes = {(c, p) for c, p in C.run(d)}
            self.assertNotIn(("S-SVG", "numbers.svg"), codes)
            self.assertNotIn(("F-EXTENSION", "numbers.svg"), codes)
            self.assertIn(("F-EXTENSION", "requests/other.svg"), codes)
            with open(os.path.join(d, "numbers.svg"), "a", encoding="utf-8") as f:
                f.write('<a href="x"/>\n')
            self.assertIn(("S-SVG", "numbers.svg"), set(C.run(d)))


if __name__ == "__main__":
    unittest.main()
