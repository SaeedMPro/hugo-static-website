"""Build the whole site with the kitchen-sink records added (tests/kitchen-sink): every optional field is set at least
once, so a template that breaks on a rarely used field (a DOI, a book cover, a photo) fails here instead of on the
first real profile. Needs `hugo` on the PATH; skipped otherwise.

    python3 -m unittest discover -s tests
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import check_content as cc, edit, full_site

HUGO = shutil.which("hugo")
BASE = "http://localhost:1313/"


def build(site: Path, public: Path, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run([HUGO, "--minify", *flags, "--baseURL", BASE, "-s", str(site), "-d", str(public)],
                          capture_output=True, text=True, timeout=300)


@unittest.skipUnless(HUGO, "hugo is not installed")
class KitchenSinkBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.site = full_site(Path(cls._tmp.name) / "site")
        cls.public = Path(cls._tmp.name) / "public"
        cls.result = build(cls.site, cls.public, "--panicOnWarning")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def page(self, rel: str) -> str:
        return (self.public / rel).read_text(encoding="utf-8")

    def test_builds_without_errors_or_warnings(self):
        self.assertEqual(self.result.returncode, 0, self.result.stdout + self.result.stderr)

    def test_content_and_links_are_clean(self):
        self.assertEqual(self.result.returncode, 0)
        problems = [f for f in cc.run_checks(self.site, built=self.public, base_url=BASE) if f.level == cc.ERROR]
        self.assertEqual(problems, [])

    def test_publication_links_and_bibtex(self):
        html = self.page("en/publications/index.html")
        for needle in ("https://doi.org/10.1000/zz-sample.2030.1", "papers/zz-sample.pdf", "zz-sample.test/slides",
                       "github.com/zz-sample/paper", "id=zz-sample-preprint", "علی بیرونی"):
            self.assertIn(needle, html)
        bib = self.page("en/publications/publications.bib")
        self.assertIn("doi     = {10.1000/zz-sample.2030.1}", bib)
        self.assertIn("@mastersthesis{zz-sample-thesis", bib)
        self.assertNotIn("= {}", bib, "an empty field must be left out of the BibTeX entry")

    def test_faculty_profile_shows_every_field(self):
        html = self.page("en/people/zz-sample-faculty/index.html")
        for needle in ("/people/zz-sample.jpg", "orcid.org/0000-0002-1825-0097", "zz-sample-book.jpg",
                       "zz-sample.test/book", "Fixture award", "cv/zz-sample-fa.pdf", "cv/zz-sample-en.pdf",
                       "+98 81 0000 0000", "Room 101", "Fixture Course", "Fixture University", "December 2026"):
            self.assertIn(needle, html)

    def test_student_and_alumni_profiles(self):
        phd = self.page("en/people/zz-sample-phd/index.html")
        for needle in ("/people/zz-sample.jpg", "Tools", "A fixture PhD thesis", "2022",
                       "/people/zz-sample-faculty/"):
            self.assertIn(needle, phd)
        alumni = self.page("en/people/zz-sample-alumni/index.html")
        self.assertIn("Network engineer", alumni)
        self.assertIn("2024", alumni)

    def test_every_role_is_listed_on_the_people_page(self):
        for lang in ("", "en/"):
            html = self.page(f"{lang}people/index.html")
            for pid in ("zz-sample-faculty", "zz-sample-phd", "zz-sample-postdoc", "zz-sample-staff",
                        "zz-sample-minimal", "zz-sample-alumni"):
                self.assertIn(f"/people/{pid}/", html, f"{pid} missing from /{lang}people/")

    def test_project_and_area_pages(self):
        self.assertIn("Fixture funder", self.page("en/projects/zz-sample-project/index.html"))
        area = self.page("en/research/zz-sample-area/index.html")
        self.assertIn("Unlinked tool", area)
        self.assertIn("zz-sample.test/tool", area)


@unittest.skipUnless(HUGO, "hugo is not installed")
class MissingPhoto(unittest.TestCase):
    def test_a_missing_photo_file_shows_the_silhouette_and_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = full_site(Path(tmp) / "site")
            edit(site / "data/people/zz-sample-faculty.yaml", 'photo: "people/zz-sample.jpg"',
                 'photo: "people/not-there.jpg"')
            edit(site / "data/people/zz-sample-phd.yaml", 'photo: "people/zz-sample.jpg"', 'photo: "people/"')
            result = build(site, Path(tmp) / "public")
            self.assertEqual(result.returncode, 0, result.stderr)
            log = result.stdout + result.stderr
            self.assertIn("photo: file not found: static/people/not-there.jpg", log)
            self.assertIn("photo: file not found: static/people/ ", log)  # a folder is not a photo
            html = (Path(tmp) / "public/en/people/zz-sample-faculty/index.html").read_text(encoding="utf-8")
            self.assertNotIn("not-there.jpg", html)
            self.assertIn("silhouette", html)
            html = (Path(tmp) / "public/en/people/zz-sample-phd/index.html").read_text(encoding="utf-8")
            self.assertNotRegex(html, r'src="?/people/["\s>]')


if __name__ == "__main__":
    unittest.main()
