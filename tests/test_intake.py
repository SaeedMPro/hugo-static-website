"""Tests for scripts/intake.py. Each test turns a made-up form submission into content in a copy of the kitchen-sink
site, then checks the files it wrote and that the content check still passes.

    python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import difflib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from support import REPO, check_content as cc, fixture_site

import intake

try:
    from PIL import Image
except ImportError:  # the photo tests are skipped without Pillow
    Image = None

SPEC = json.loads((REPO / "intake" / "form.json").read_text(encoding="utf-8"))
# field (with _fa/_en for the paired paragraph questions) → the question's title in the form
TITLE = {q["field"] + (f"_{q['lang']}" if "lang" in q else ""): q["title"]
         for section in SPEC["sections"] for q in section["questions"]}
LABEL = {(q["field"], c["value"]): c["label"]
         for section in SPEC["sections"] for q in section["questions"] for c in q.get("choices", [])}
PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
CONSENT = [LABEL[("consent", "yes")]]


def jpeg(width: int, height: int, exif: bool = False) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), (40, 90, 120))
    extra = {}
    if exif:
        e = Image.Exif()
        e[0x010F] = "Fixture camera"  # Make
        extra["exif"] = e
    img.save(buf, "JPEG", **extra)
    return buf.getvalue()


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = fixture_site(self.tmp / "site")
        self.form = intake.load_form()
        self.csl = {}  # doi → CSL JSON returned by the fake doi.org
        self.n = 0

    def tearDown(self):
        self._tmp.cleanup()

    def bundle(self, answers: dict, files: dict | None = None, person: str | None = None, consent=CONSENT) -> Path:
        """A bundle as the Apps Script writes it. answers and files are keyed by field (see TITLE)."""
        self.n += 1
        b = self.tmp / f"bundle-{self.n}"
        b.mkdir()
        sub = {"version": 1, "submitted": "2026-12-06T09:30:00Z", "person": person,
               "answers": {TITLE[k]: v for k, v in answers.items()}, "files": {}}
        sub["answers"][TITLE["consent"]] = consent
        for key, items in (files or {}).items():
            sub["files"][TITLE[key]] = []
            for name, data in items:
                (b / name).write_bytes(data)
                sub["files"][TITLE[key]].append(name)
        (b / "submission.json").write_text(json.dumps(sub, ensure_ascii=False), encoding="utf-8")
        return b

    def apply(self, *args, **kw) -> intake.Result:
        res = intake.apply_bundle(self.bundle(*args, **kw), self.root, self.form, fetch=self.csl.get)
        self.assertFalse(res.failed, res.failed)
        return res

    def person(self, pid: str) -> dict:
        return dict(intake.YamlFile(self.root / "data" / "people" / f"{pid}.yaml", intake.PERSON_KEYS).data())

    def errors(self) -> list:
        return [f for f in cc.run_checks(self.root) if f.level == cc.ERROR]

    # --- people ---------------------------------------------------------------------------------------------------

    def test_a_new_member(self):
        res = self.apply({"name_fa": "سارا رحیمی", "name_en": "Sara Rahimi", "role": LABEL[("role", "msc")],
                          "status": LABEL[("status", "current")], "advisors": "دکتر نمونهٔ کامل",
                          "start_year": "۱۴۰۳", "interests_fa": "شبکه، امنیت", "interests_en": "Networks\nSecurity",
                          "email": " S.Rahimi@Mctn.TEST ", "bio_en": "First paragraph.\n\nSecond paragraph.",
                          "orcid": "orcid.org/0000-0002-1825-0097", "github": "github.com/srahimi"})
        self.assertEqual((res.id, res.new), ("rahimi", True))
        p = self.person("rahimi")
        self.assertEqual(p["role"], "msc")
        self.assertEqual(p["advisors"], ["zz-sample-faculty"])
        self.assertEqual(p["start_year"], "1403")
        self.assertEqual(p["interests_fa"], ["شبکه", "امنیت"])
        self.assertEqual(p["interests_en"], ["Networks", "Security"])
        self.assertEqual(p["email"], "s.rahimi@mctn.test")
        self.assertEqual(p["bio_en"], "First paragraph.\n\nSecond paragraph.\n")
        self.assertEqual(p["orcid"], "https://orcid.org/0000-0002-1825-0097")
        self.assertEqual(p["github"], "https://github.com/srahimi")
        self.assertEqual(list(p)[:4], ["name_fa", "name_en", "role", "status"])
        self.assertEqual(self.errors(), [])

    def test_an_update_changes_only_its_own_lines(self):
        path = self.root / "data/people/zz-sample-phd.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("status: current", "status: current  # or alumni"),
                        encoding="utf-8")
        before = path.read_text(encoding="utf-8").splitlines()
        res = self.apply({"name_fa": "دانشجوی دکتری نمونه", "name_en": "Sample PhD Student",
                          "role": LABEL[("role", "phd")], "status": LABEL[("status", "alumni")],
                          "thesis_en": "A better title", "bio_fa": ""}, person="zz-sample-phd")
        self.assertEqual(res.changes, [("status", "alumni"), ("thesis_en", "A better title")])
        after = path.read_text(encoding="utf-8").splitlines()
        diff = [line for line in difflib.ndiff(before, after) if line[:1] in "+-"]
        self.assertEqual(diff, ["- status: current  # or alumni", "+ status: alumni   # or alumni",
                                '- thesis_en: "A fixture PhD thesis"', '+ thesis_en: "A better title"'])
        self.assertEqual(self.errors(), [])

    def test_blank_answers_change_nothing(self):
        path = self.root / "data/people/zz-sample-faculty.yaml"
        before = path.read_text(encoding="utf-8")
        res = self.apply({"name_fa": "دکتر نمونهٔ کامل", "name_en": "Dr. Full Sample",
                          "role": LABEL[("role", "faculty")], "email": "", "bio_fa": "  ", "education_fa": ""},
                         person="zz-sample-faculty")
        self.assertEqual(res.changes, [])
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_cv_sections_from_one_line_per_entry(self):
        res = self.apply({
            "name_fa": "دکتر نمونهٔ کامل", "name_en": "Dr. Full Sample", "role": LABEL[("role", "faculty")],
            "education_fa": "۱۳۸۸ تا ۱۳۹۳ | دکتری مهندسی کامپیوتر | دانشگاه نمونه\nکارشناسی ارشد | دانشگاه دیگر",
            "education_en": "2009–2014 | PhD, Computer Engineering | Example University",
            "positions_fa": "۱۴۰۰ تاکنون | دانشیار | دانشکده | بوعلی سینا",
            "books_fa": "مبانی شبکه | تألیف | نشر نمونه",
            "books_en": "Network Basics | Author | Example Press | ۲۰۲۲",
            "awards_fa": "۱۴۰۲ | پژوهشگر برتر", "awards_en": "2023 | Outstanding researcher",
            "skills_fa": "ابزارها: Python، Mininet", "skills_en": "Tools: Python, Mininet",
        }, person="zz-sample-faculty")
        p = self.person("zz-sample-faculty")
        self.assertEqual(p["education"], [
            {"when_fa": "۱۳۸۸ تا ۱۳۹۳", "when_en": "2009–2014", "what_fa": "دکتری مهندسی کامپیوتر",
             "what_en": "PhD, Computer Engineering", "where_fa": "دانشگاه نمونه", "where_en": "Example University"},
            {"when_fa": "کارشناسی ارشد", "what_fa": "دانشگاه دیگر"},
        ])
        self.assertEqual(p["positions"], [{"when_fa": "۱۴۰۰ تاکنون", "what_fa": "دانشیار",
                                           "where_fa": "دانشکده | بوعلی سینا"}])
        self.assertEqual(p["books"], [{"title_fa": "مبانی شبکه", "title_en": "Network Basics", "kind_fa": "تألیف",
                                       "kind_en": "Author", "publisher_fa": "نشر نمونه",
                                       "publisher_en": "Example Press", "year": "2022"}])
        self.assertEqual(p["awards"], [{"when": "1402", "text_fa": "پژوهشگر برتر", "text_en": "Outstanding researcher"}])
        self.assertEqual(p["skills"], [{"label_fa": "ابزارها", "label_en": "Tools", "items_fa": ["Python", "Mininet"],
                                        "items_en": ["Python", "Mininet"]}])
        notes = "\n".join(res.notes)
        self.assertIn("education: 2 Persian lines and 1 English lines", notes)
        self.assertIn("more than 3 parts", notes)
        self.assertEqual(self.errors(), [])

    def test_ids_from_the_mapping_the_name_or_a_new_one(self):
        base = {"name_fa": "x", "role": LABEL[("role", "bsc")]}
        self.assertEqual(self.apply({**base, "name_en": "Someone Else"}, person="zz-sample-minimal").id,
                         "zz-sample-minimal")
        self.assertEqual(self.apply({**base, "name_en": "Full Sample"}).id, "zz-sample-faculty")  # "Dr." aside
        first = self.apply({**base, "name_en": "Reza Rahimi"})
        second = self.apply({**base, "name_en": "Sara Rahimi"})
        third = self.apply({**base, "name_en": "Sara Rahimi"})
        self.assertEqual([first.id, second.id, third.id], ["rahimi", "rahimi-sara", "rahimi-sara"])
        self.assertEqual([first.new, second.new, third.new], [True, True, False])

    def test_unknown_questions_advisors_and_values_are_reported(self):
        b = self.bundle({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "phd")],
                         "advisors": "Prof. Nobody", "start_year": "1403/7", "email": "not-an-email"})
        sub = json.loads((b / "submission.json").read_text(encoding="utf-8"))
        sub["answers"]["سؤال قدیمی"] = "x"
        (b / "submission.json").write_text(json.dumps(sub, ensure_ascii=False), encoding="utf-8")
        res = intake.apply_bundle(b, self.root, self.form, fetch=self.csl.get)
        notes = "\n".join(res.notes)
        for needle in ("unknown question 'سؤال قدیمی'", "no one called 'Prof. Nobody'",
                       "'1403/7' is not a four-digit year", "'not-an-email' is not an email address"):
            self.assertIn(needle, notes)

    def test_no_consent_changes_nothing(self):
        res = intake.apply_bundle(self.bundle({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "phd")]},
                                              consent=[]), self.root, self.form, fetch=self.csl.get)
        self.assertIn("no consent", res.failed)
        self.assertFalse((self.root / "data/people/test.yaml").exists())

    # --- files ----------------------------------------------------------------------------------------------------

    @unittest.skipIf(Image is None, "Pillow is not installed")
    def test_photo_is_resized_without_its_metadata(self):
        res = self.apply({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "bsc")]},
                         {"photo": [("me.jpg", jpeg(2000, 3000, exif=True))]})
        self.assertEqual(self.person(res.id)["photo"], "people/test.jpg")
        with Image.open(self.root / "static/people/test.jpg") as im:
            self.assertEqual(im.size, (800, 1200))
            self.assertNotIn("exif", im.info)
        self.assertEqual(self.errors(), [])

    @unittest.skipIf(Image is None, "Pillow is not installed")
    def test_a_transparent_png_and_a_cover_per_book(self):
        buf = io.BytesIO()
        Image.new("RGBA", (300, 400), (0, 0, 0, 0)).save(buf, "PNG")
        res = self.apply({"name_fa": "دکتر نمونهٔ کامل", "name_en": "Dr. Full Sample",
                          "role": LABEL[("role", "faculty")]},
                         {"covers": [(f"{n}.png", buf.getvalue()) for n in "abc"]}, person="zz-sample-faculty")
        books = self.person("zz-sample-faculty")["books"]
        self.assertEqual(books[0]["cover"], "people/zz-sample-faculty-book-1.jpg")
        with Image.open(self.root / "static/people/zz-sample-faculty-book-1.jpg") as im:
            self.assertEqual(im.mode, "RGB")
            self.assertGreaterEqual(min(im.getpixel((5, 5))), 250)  # transparency became white, not black
        self.assertEqual(books[1]["cover"], "people/zz-sample-faculty-book-2.jpg")  # the fixture has two books
        self.assertIn("3 images for 2 books", "\n".join(res.notes))

    def test_cv_files_must_be_pdfs(self):
        res = self.apply({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "bsc")]},
                         {"cv_fa": [("cv.pdf", PDF)], "cv_en": [("cv-en.pdf", b"<html>not a pdf</html>")]})
        p = self.person(res.id)
        self.assertEqual(p["cv_fa"], "cv/test-fa.pdf")
        self.assertNotIn("cv_en", p)
        self.assertEqual((self.root / "static/cv/test-fa.pdf").read_bytes(), PDF)
        self.assertIn("'cv-en.pdf' is not a PDF", "\n".join(res.notes))
        self.assertEqual(self.errors(), [])

    # --- publications ---------------------------------------------------------------------------------------------

    def test_publications_from_dois(self):
        self.csl["10.5555/new.1"] = {
            "type": "article-journal", "title": "Fast <i>P4</i> Telemetry", "container-title": ["Journal of Tests"],
            "issued": {"date-parts": [[2026, 3]]},
            "author": [{"given": "Full", "family": "Sample"}, {"given": "Jane Ann", "family": "Outsider"}]}
        self.csl["10.5555/book.1"] = {"type": "book", "title": "A Book", "issued": {"date-parts": [[2025]]}}
        res = self.apply({"name_fa": "دکتر نمونهٔ کامل", "name_en": "Dr. Full Sample",
                          "role": LABEL[("role", "faculty")],
                          "dois": "https://doi.org/10.5555/new.1\n10.1000/ZZ-SAMPLE.2030.1\n10.5555/missing\n"
                                  "10.5555/book.1"}, person="zz-sample-faculty")
        self.assertEqual(res.pubs_added, ["`sample2026fast`: Fast P4 Telemetry (Journal of Tests, 2026)"])
        self.assertEqual(res.pubs_known, ["10.1000/ZZ-SAMPLE.2030.1 (`zz-sample-journal`)"])
        self.assertEqual(res.pubs_failed, ["10.5555/missing: not found", "10.5555/book.1: type 'book' is not used on "
                                                                         "the site"])
        pub = next(r.data for r in cc.Site(self.root).records["publications"] if r.id == "sample2026fast")
        self.assertEqual(pub["authors"], ["zz-sample-faculty", "J. A. Outsider"])
        self.assertEqual((pub["year"], pub["type"], pub["venue"], pub["doi"]),
                         (2026, "journal", "Journal of Tests", "10.5555/new.1"))
        self.assertEqual(self.errors(), [])

    # --- bundles and the command line -----------------------------------------------------------------------------

    def test_export_zip_report_summary_and_consume(self):
        zpath = self.tmp / "export.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            for n, name in enumerate(("Reza Rahimi", "Sara Karimi")):
                b = self.bundle({"name_fa": "x", "name_en": name, "role": LABEL[("role", "msc")]})
                for f in b.iterdir():
                    z.write(f, f"r{n}/{f.name}")
        report, summary = self.tmp / "report.md", self.tmp / "summary.json"
        with contextlib.redirect_stdout(io.StringIO()):
            code = intake.main([str(zpath), "--root", str(self.root), "--report", str(report),
                                "--summary", str(summary)])
        self.assertEqual(code, 0)
        data = json.loads(summary.read_text(encoding="utf-8"))
        self.assertEqual([p["id"] for p in data["people"]], ["rahimi", "karimi"])
        self.assertTrue(data["new_member"])
        self.assertEqual(data["errors"], 0)
        text = report.read_text(encoding="utf-8")
        self.assertIn("## Reza Rahimi (`rahimi`) · new member", text)
        self.assertIn("Submitted 06/12/2026 13:00 (Tehran)", text)

        intake_dir = self.root / ".intake"
        b = self.bundle({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "msc")]})
        b.rename(intake_dir)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(intake.main([str(intake_dir), "--root", str(self.root), "--consume"]), 0)
        self.assertFalse(intake_dir.exists())

    def test_nothing_to_apply_fails(self):
        b = self.bundle({"name_fa": "x", "name_en": "Ali Test", "role": LABEL[("role", "msc")]}, consent=[])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(intake.main([str(b), "--root", str(self.root)]), 1)


class YamlFileTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "p.yaml"

    def tearDown(self):
        self._tmp.cleanup()

    def doc(self, text: str) -> intake.YamlFile:
        self.path.write_text(text, encoding="utf-8")
        return intake.YamlFile(self.path, intake.PERSON_KEYS)

    def test_replace_a_block_before_a_comment(self):
        d = self.doc('name_fa: "x"\nbio_fa: |\n  old\n\n# CV entries\neducation: []\n')
        d.set("bio_fa", "new\n")
        d.set("education", [{"what_fa": "دکتری", "what_en": "PhD"}])
        self.assertEqual(d.text, 'name_fa: "x"\nbio_fa: |\n  new\n\n# CV entries\neducation:\n'
                                 '  - what_fa: "دکتری"\n    what_en: "PhD"\n')

    def test_a_new_key_goes_in_the_usual_order(self):
        d = self.doc('name_fa: "x"\nname_en: "X"\nrole: msc\nemail: "a@b.test"\n')
        d.set("status", "current")
        d.set("bio_en", "Hello.\n")
        d.set("interests_en", ["A", "B"])
        self.assertEqual(d.text, 'name_fa: "x"\nname_en: "X"\nrole: msc\nstatus: current\n'
                                 'interests_en: ["A", "B"]\nemail: "a@b.test"\nbio_en: |\n  Hello.\n')

    def test_text_that_needs_quoting(self):
        d = self.doc("")
        for value in ('He said "hi": #1', "tab\there", "yes", "14:00", "- dash", "1403"):
            d.set("title_en", value)
            self.assertEqual(d.data()["title_en"], value)


if __name__ == "__main__":
    unittest.main()
