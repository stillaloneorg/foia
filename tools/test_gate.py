"""Minimal tests of the pre-push gate with fake values.

Run: python3 -m unittest tools/test_gate.py   (from the repository root)

The fake values are built at run time so this file never holds a personal-data shape itself.
FOIA_TEST_EXPORT may name an export folder to check as the clean case (default: texts/).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate as G  # noqa: E402


def fake_cpf():
    base = [5, 2, 9, 9, 8, 2, 2, 4, 7]
    for n in (9, 10):
        s = sum(d * (n + 1 - i) for i, d in enumerate(base))
        base.append(s * 10 % 11 % 10)
    d = "".join(map(str, base))
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


FAKE = {
    "cpf": fake_cpf(),
    "phone": "+" + "55 " + "(48) " + "9" + "8765" + "-" + "4321",
    "street": "R" + "ua Quixabeira Florida" + ", " + "77",
    "postcode": "8" + "8010" + "-" + "123",
    "fullname": "Fred " + "Zanzibarino " + "Quixotesco " + "Estante",
    "other": "fake-account-" + "99887766" + ";" + "zzfakeid",
}


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(cls.tmp.name, "fake.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(FAKE, f)
        os.environ["FOIA_PII_TEST_FILE"] = path
        cls.needles = G.build_needles(G.load_values())

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("FOIA_PII_TEST_FILE", None)
        cls.tmp.cleanup()

    def hits(self, text):
        return G.exact_hits(text, self.needles)

    def test_name_with_particle_run_together(self):
        """A short particle leaves the pairs around it under 10 letters; the run still matches."""
        values = dict(FAKE, fullname="Fred " + "Zanzib de Quixo" + " Estante")
        needles = G.build_needles(values)
        for text in ("fix/receipt-zanzibdequixo", "docs/zanzibquixo.md"):
            self.assertIn("G-FULLNAME", G.exact_hits(text, needles))

    def test_blocks_values_in_text(self):
        digits = FAKE["cpf"].replace(".", "").replace("-", "")
        self.assertIn("G-CPF", self.hits("id " + digits))
        self.assertIn("G-CPF", self.hits("id " + FAKE["cpf"]))
        self.assertIn("G-PHONE", self.hits("call 48 8765 4321"))
        self.assertIn("G-PHONE", self.hits("tel 4898765%2D4321"))
        self.assertIn("G-STREET", self.hits("lives on R" + "UA QUIXABEIRA FLÓRIDA"))
        self.assertIn("G-FULLNAME", self.hits("signed zanzibarino"))
        self.assertIn("G-FULLNAME", self.hits("Fred Zanzibarino Quixotesco"))
        self.assertEqual(self.hits("Fred Estante, fred@stillalone.org"), [])

    def test_blocks_disguised_forms(self):
        import base64
        name = "Zanzibarino Quixotesco"
        zw = chr(0x200B).join(name)
        cyr = name.replace("o", chr(0x43E)).replace("a", chr(0x430))
        b64 = base64.b64encode(name.encode()).decode()
        ent = "".join(f"&#{ord(c)};" for c in name)
        for text in (zw, cyr, b64, ent, "zanzibarinoquixotesco", "F. Z. Q. Estante",
                     "Quixo-\ntesco", "Quixo\ntesco", "Quixo\u2010\ntesco", "Zanz1bar1no", "Quix\u00f8tesco",
                     "Fred Z. Q. Estante", "Estante, Fred Z. Q.", "fzqestante"):
            self.assertIn("G-FULLNAME", self.hits("x " + text + " y"))
        words = " ".join("quatro oito nove oito sete seis cinco quatro tres dois um".split())
        self.assertIn("G-PHONE", self.hits("tel " + words))
        self.assertEqual(self.hits("Montenegro, Quito and Zanzibar"), [])
        cpf = FAKE["cpf"]
        self.assertIn("G-CPF", self.hits("cadastro " + cpf[:11]))
        self.assertIn("G-CPF", self.hits("cadastro ***" + cpf[3:11] + "-**"))
        self.assertIn("G-OTHER", self.hits("login zzfakeid"))
        self.assertIn("G-OTHER", self.hits("ref 99:88:77:66"))
        self.assertIn("G-POSTCODE", self.hits("cep " + FAKE["postcode"].replace("-", "")[0:]))

    def test_blocks_file_and_file_name(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "ok.md"), "w", encoding="utf-8") as f:
                f.write("postcode " + FAKE["postcode"] + "\n")
            with open(os.path.join(d, "quixotesco.md"), "w", encoding="utf-8") as f:
                f.write("clean\n")
            codes = {(c, w) for c, w in G.check_dir(d, self.needles)}
        # Places are Git blob ids, never paths.
        blob = G.label(("postcode " + FAKE["postcode"] + "\n").encode())
        self.assertIn(("G-POSTCODE", blob), codes)
        self.assertIn(("G-FULLNAME", G.label(b"clean\n") + " path"), codes)
        self.assertFalse(any("quixotesco" in w or "ok.md" in w for _, w in codes))

    def test_blocks_commit_message(self):
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, text=True)  # noqa: E731
            run("init", "-q", "-b", "main")
            run("config", "user.name", "Still Alone export")
            run("config", "user.email", "fred@stillalone.org")
            with open(os.path.join(d, "a.md"), "w", encoding="utf-8") as f:
                f.write("clean\n")
            run("add", "a.md")
            run("commit", "-q", "-m", "note from zanzibarino")
            sha = run("rev-parse", "HEAD").stdout.strip()
            cwd = os.getcwd()
            os.chdir(d)
            try:
                findings = G.check_push([f"refs/heads/main {sha} refs/heads/main {G.ZERO}"], self.needles)
            finally:
                os.chdir(cwd)
        self.assertTrue(any(c == "G-FULLNAME" and w.startswith("commit ") for c, w in findings))

    def test_tree_scan_sees_hidden_entries(self):
        """export-ignore hides nothing, and a symlink is refused."""
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True, text=True)  # noqa: E731
            run("init", "-q", "-b", "main")
            run("config", "user.name", "Still Alone export")
            run("config", "user.email", "fred@stillalone.org")
            with open(os.path.join(d, "notes.md"), "w", encoding="utf-8") as f:
                f.write("Quixotesco\n")
            with open(os.path.join(d, ".gitattributes"), "w", encoding="utf-8") as f:
                f.write("notes.md export-ignore\n.gitattributes export-ignore\n")
            os.symlink("elsewhere", os.path.join(d, "link.md"))
            run("add", "-A")
            run("commit", "-q", "-m", "add notes")
            sha = run("rev-parse", "HEAD").stdout.strip()
            cwd = os.getcwd()
            os.chdir(d)
            try:
                codes = {c for c, _ in G.check_push([f"refs/heads/main {sha} refs/heads/main {G.ZERO}"], self.needles)}
            finally:
                os.chdir(cwd)
        self.assertIn("G-FULLNAME", codes)
        self.assertIn("G-MODE", codes)

    def test_clean_export_passes(self):
        root = os.environ.get("FOIA_TEST_EXPORT") or os.path.join(os.path.dirname(HERE), "texts")
        self.assertEqual(G.check_dir(root, self.needles), [])

    def test_missing_value_refuses(self):
        path = os.path.join(self.tmp.name, "partial.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in FAKE.items() if k != "street"}, f)
        old = os.environ["FOIA_PII_TEST_FILE"]
        os.environ["FOIA_PII_TEST_FILE"] = path
        try:
            with self.assertRaises(G.GateError) as e:
                G.load_values()
            self.assertEqual(str(e.exception), "G-LOAD street")
        finally:
            os.environ["FOIA_PII_TEST_FILE"] = old


if __name__ == "__main__":
    unittest.main()
