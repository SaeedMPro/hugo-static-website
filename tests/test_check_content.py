"""Tests for scripts/check_content.py. Each test breaks one thing in a copy of the kitchen-sink data and expects the
checker to report it at the right level and line.

    python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import check_content as cc, edit, fixture_site


class CheckerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = fixture_site(Path(self._tmp.name) / "site")
        # Under GitHub Actions, main() would write annotations and the job summary of the test sites into the real run.
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GITHUB_ACTIONS", None)
        os.environ.pop("GITHUB_STEP_SUMMARY", None)

    def tearDown(self):
        self._tmp.cleanup()

    def f(self, rel: str) -> Path:
        return self.root / rel

    def findings(self, level=None, **kw):
        out = cc.run_checks(self.root, **kw)
        return [f for f in out if level is None or f.level == level]

    def assertFinds(self, level, needle, file=None, line=None):
        found = self.findings(level)
        hits = [f for f in found if needle in f.message and (file is None or f.file == file)]
        self.assertTrue(hits, f"no {level} containing {needle!r}; got:\n" + "\n".join(map(str, found)))
        if line is not None:
            self.assertEqual(hits[0].line, line, hits[0])
        return hits[0]

    # --- the fixture itself -------------------------------------------------------------------------------------

    def test_fixture_is_clean(self):
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])

    # --- schema ---------------------------------------------------------------------------------------------------

    def test_unknown_field_is_an_error_with_a_suggestion(self):
        edit(self.f("data/people/zz-sample-phd.yaml"), "advisors:", "adviser:")
        f = self.assertFinds(cc.ERROR, "unknown field 'adviser' (did you mean 'advisors'?)",
                             "data/people/zz-sample-phd.yaml")
        self.assertEqual(f.line, 8)

    def test_value_outside_the_allowed_list(self):
        edit(self.f("data/projects/zz-sample-project.yaml"), "status: done", "status: finished")
        self.assertFinds(cc.ERROR, "status: 'finished' is not allowed; use one of: active, done")

    def test_persian_digits_in_a_year(self):
        edit(self.f("data/people/zz-sample-phd.yaml"), 'start_year: "1401"', 'start_year: "۱۴۰۱"')
        self.assertFinds(cc.ERROR, "start_year: '۱۴۰۱' is not valid")

    def test_empty_required_field(self):
        edit(self.f("data/people/zz-sample-minimal.yaml"), 'name_en: "Minimal Member"', 'name_en: ""')
        self.assertFinds(cc.ERROR, "name_en is empty")
        self.assertFalse([f for f in self.findings(cc.WARNING) if "name_en" in f.message],
                         "an empty required field must not also be a one-language warning")

    def test_missing_required_field(self):
        edit(self.f("data/people/zz-sample-minimal.yaml"), "role: bsc\n", "")
        self.assertFinds(cc.ERROR, "missing required field 'role'")

    def test_publication_year_must_be_a_number(self):
        edit(self.f("data/publications/zz-sample-thesis.yaml"), "year: 2024\n", 'year: "2024"\n')
        self.assertFinds(cc.ERROR, "year: expected a whole number, found text",
                         "data/publications/zz-sample-thesis.yaml")

    def test_doi_with_its_url_prefix(self):
        edit(self.f("data/publications/zz-sample-conference.yaml"), 'doi: "10.1000/zz-sample.2030.2"',
             'doi: "https://doi.org/10.1000/zz-sample.2030.2"')
        self.assertFinds(cc.ERROR, "doi:",
                         "data/publications/zz-sample-conference.yaml")

    # --- ids and files --------------------------------------------------------------------------------------------

    def test_unknown_id_suggests_the_closest(self):
        edit(self.f("data/projects/zz-sample-project.yaml"), "zz-sample-phd,", "zz-sample-phdd,")
        self.assertFinds(cc.ERROR, "members[1]: no person with id 'zz-sample-phdd' (did you mean 'zz-sample-phd'?)",
                         "data/projects/zz-sample-project.yaml", 7)

    def test_unknown_area_publication_project_and_news(self):
        edit(self.f("data/events/zz-sample-event.yaml"), 'news: "zz-sample-news"', 'news: "zz-sample-new"')
        edit(self.f("data/events/zz-sample-event.yaml"), 'projects: ["zz-sample-project"]', 'projects: ["nope"]')
        edit(self.f("data/people/zz-sample-phd.yaml"), 'areas: ["zz-sample-area"]', 'areas: ["zz-sample-aera"]')
        edit(self.f("content/en/news/zz-sample-news.md"), 'publications: ["zz-sample-journal"]',
             'publications: ["zz-sample-jornal"]')
        self.assertFinds(cc.ERROR, "news: no news story (translationKey) with id 'zz-sample-new'")
        self.assertFinds(cc.ERROR, "projects[0]: no project with id 'nope'")
        self.assertFinds(cc.ERROR, "areas[0]: no research area with id 'zz-sample-aera'")
        self.assertFinds(cc.ERROR, "publications[0]: no publication with id 'zz-sample-jornal'",
                         "content/en/news/zz-sample-news.md", 7)

    def test_author_id_typo_versus_outside_author_names(self):
        edit(self.f("data/publications/zz-sample-thesis.yaml"), "authors: [zz-sample-alumni]", "authors: [zz-sample-alumnus]")
        self.assertFinds(cc.ERROR, "authors[0]: no person with id 'zz-sample-alumnus'",
                         "data/publications/zz-sample-thesis.yaml")
        # "A. Outside" and "علی بیرونی" are outside authors written as names: no error for them.
        self.assertFalse([f for f in self.findings(cc.ERROR) if "Outside" in f.message or "بیرونی" in f.message])

    def test_missing_file(self):
        (self.f("static/cv/zz-sample-en.pdf")).unlink()
        self.assertFinds(cc.ERROR, "cv_en: file not found: static/cv/zz-sample-en.pdf",
                         "data/people/zz-sample-faculty.yaml")

    def test_a_leading_slash_in_a_file_field_is_accepted(self):
        edit(self.f("data/people/zz-sample-faculty.yaml"), 'cv_fa: "cv/zz-sample-fa.pdf"',
             'cv_fa: "/cv/zz-sample-fa.pdf"')
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])  # the site handles both

    def test_a_photo_or_cover_from_another_site_is_a_warning(self):
        edit(self.f("data/people/zz-sample-phd.yaml"), 'photo: "people/zz-sample.jpg"',
             'photo: "https://zz-sample.test/photo.jpg"')
        edit(self.f("data/people/zz-sample-faculty.yaml"), 'cover: "people/zz-sample-book.jpg"',
             'cover: "https://zz-sample.test/cover.jpg"')
        self.assertFinds(cc.WARNING, "photo links to another site", "data/people/zz-sample-phd.yaml", 15)
        self.assertFinds(cc.WARNING, "books[0].cover links to another site")
        self.assertEqual(self.findings(cc.ERROR), [])

    def test_duplicate_publication_id(self):
        # One paper per file, named by its id: a .yml twin of a .yaml file is the same id twice.
        self.f("data/publications/zz-sample-thesis.yml").write_text(
            self.f("data/publications/zz-sample-thesis.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        self.assertFinds(cc.ERROR, "has the same id; keep one of the two files")

    def test_file_name_is_the_id(self):
        self.f("data/areas/zz-sample-area.yaml").rename(self.f("data/areas/Sample_Area.yaml"))
        self.assertFinds(cc.ERROR, "file name must be lower-case letters", "data/areas/Sample_Area.yaml")

    # --- YAML -----------------------------------------------------------------------------------------------------

    def test_duplicate_key(self):
        path = self.f("data/people/zz-sample-staff.yaml")
        path.write_text(path.read_text(encoding="utf-8") + 'email: "again@mctn.test"\n', encoding="utf-8")
        self.assertFinds(cc.ERROR, "'email' appears twice", line=7)

    def test_yaml_syntax_error_reports_the_line(self):
        path = self.f("data/people/zz-sample-staff.yaml")
        path.write_text(path.read_text(encoding="utf-8") + "areas: [unclosed\n", encoding="utf-8")
        f = self.assertFinds(cc.ERROR, "YAML syntax error")
        self.assertGreaterEqual(f.line, 7)

    def test_unquoted_dates_are_checked_as_text(self):
        edit(self.f("data/events/zz-sample-event.yaml"), 'date: "2026-01-15"', "date: 2026-01-15")
        self.assertEqual(self.findings(cc.ERROR), [])
        edit(self.f("data/events/zz-sample-event.yaml"), "date: 2026-01-15", "date: 15/01/2026")
        self.assertFinds(cc.ERROR, "date: '15/01/2026' is not valid")

    # --- languages ------------------------------------------------------------------------------------------------

    def test_one_language_only_is_a_warning(self):
        edit(self.f("data/areas/zz-sample-area.yaml"), 'summary_en: "Summary of the fixture area."', 'summary_en: ""')
        self.assertFinds(cc.WARNING, "has summary_fa but no summary_en, so the English page leaves it out",
                         "data/areas/zz-sample-area.yaml", 9)

    def test_one_cv_language_is_fine(self):
        edit(self.f("data/people/zz-sample-faculty.yaml"), 'cv_en: "cv/zz-sample-en.pdf"', 'cv_en: ""')
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])

    def test_news_missing_in_one_language(self):
        self.f("content/en/news/zz-sample-news.md").unlink()
        self.assertFinds(cc.WARNING, "no content/en/news/zz-sample-news.md")

    def test_news_translation_keys_must_match(self):
        edit(self.f("content/en/news/zz-sample-news.md"), 'translationKey: "zz-sample-news"',
             'translationKey: "zz-sample-story"')
        self.assertFinds(cc.ERROR, "differs from 'zz-sample-story'")

    # --- consistency warnings -------------------------------------------------------------------------------------

    def test_publication_without_a_venue(self):
        edit(self.f("data/publications/zz-sample-journal.yaml"), 'venue: "Journal of Fixtures"\n', "")
        self.assertFinds(cc.WARNING, "zz-sample-journal: no venue")

    def test_graduate_without_a_thesis_entry(self):
        edit(self.f("data/publications/zz-sample-thesis.yaml"), "authors: [zz-sample-alumni]", "authors: [zz-sample-faculty]")
        self.assertFinds(cc.WARNING, "zz-sample-alumni has graduated with a thesis title")

    def test_paper_with_no_member_author(self):
        edit(self.f("data/publications/zz-sample-preprint.yaml"), "authors: [zz-sample-faculty]",
             'authors: ["A. Outside"]')
        self.assertFinds(cc.WARNING, "zz-sample-preprint: no author is a group member")

    def test_project_paper_by_none_of_its_members(self):
        edit(self.f("data/projects/zz-sample-project.yaml"),
             "members: [zz-sample-faculty, zz-sample-phd, zz-sample-alumni]", "members: [zz-sample-staff]")
        self.assertFinds(cc.WARNING, "publication 'zz-sample-journal' has none of the project's members")

    # --- demo placeholders ----------------------------------------------------------------------------------------

    def test_placeholders_are_demo_while_demo_is_on_and_errors_after(self):
        edit(self.f("data/people/zz-sample-staff.yaml"), "staff.sample@mctn.test", "staff@example.com")
        edit(self.f("data/people/zz-sample-phd.yaml"), "https://github.com/zz-sample-phd", "https://github.com/")
        self.assertFinds(cc.ERROR, "email: placeholder email staff@example.com")  # fixture has demo = false
        self.f("hugo.toml").write_text("[params]\n  demo = true\n", encoding="utf-8")
        self.assertFinds(cc.DEMO, "github: placeholder link https://github.com/")
        self.assertEqual(self.findings(cc.ERROR), [])

    # --- built site -----------------------------------------------------------------------------------------------

    def test_broken_links_and_anchors_in_the_built_site(self):
        public = Path(self._tmp.name) / "public"
        (public / "about").mkdir(parents=True)
        (public / "publications").mkdir()
        (public / "publications" / "index.html").write_text('<article id="ok2020"></article>', encoding="utf-8")
        (public / "index.html").write_text('<a href="/about/">About</a> <a href="/publications/#ok2020">ok</a>'
                                           '<a href="https://example.org/">external</a>', encoding="utf-8")
        (public / "about" / "index.html").write_text(
            '<a href="/missing/">x</a> <a href="/publications/#gone2019">y</a> <img src="../people/x.jpg">'
            '<a href="#here">z</a> <p id="here"></p>', encoding="utf-8")
        found = self.findings(cc.ERROR, built=public)
        messages = "\n".join(f.message for f in found)
        self.assertIn("broken link /missing/: page or file not found", messages)
        self.assertIn("broken link /publications/#gone2019: #anchor not found", messages)
        self.assertIn("broken link ../people/x.jpg", messages)
        self.assertEqual(len(found), 3, messages)

    def test_links_with_the_base_url_prefix(self):
        public = Path(self._tmp.name) / "public"
        (public / "a").mkdir(parents=True)
        (public / "a" / "index.html").write_text("<p>a</p>", encoding="utf-8")
        (public / "index.html").write_text(
            '<a href="https://host.test/sub/a/">ok</a><a href="/sub/b/">broken</a>', encoding="utf-8")
        found = self.findings(cc.ERROR, built=public, base_url="https://host.test/sub/")
        self.assertEqual([f.message.split(":")[0] for f in found], ["broken link /sub/b/"])

    # --- gaps -----------------------------------------------------------------------------------------------------

    def test_gaps_list_what_each_person_still_needs(self):
        site = cc.Site(self.root)
        rows = {name.split(" ")[0]: miss for _, name, miss in cc.gaps(site)}
        self.assertEqual(rows["zz-sample-minimal"],
                         ["photo", "Persian bio", "English bio", "email", "CV", "research interests", "supervisor",
                          "start year"])
        self.assertNotIn("zz-sample-faculty", rows)
        self.assertIn("venue", rows["zz-sample-preprint"])

    def test_command_line_exit_codes(self):
        def run(*args):
            with contextlib.redirect_stdout(io.StringIO()):
                return cc.main(["--root", str(self.root), *args])
        self.assertEqual(run(), 0)
        edit(self.f("data/areas/zz-sample-area.yaml"), 'summary_en: "Summary of the fixture area."', 'summary_en: ""')
        self.assertEqual(run(), 0)
        self.assertEqual(run("--strict"), 1)
        edit(self.f("data/areas/zz-sample-area.yaml"), "icon: \"sdn\"", "icon: \"edge\"")
        self.assertEqual(run(), 1)

    def test_job_summary_rows_stay_on_one_line(self):
        summary = Path(self._tmp.name) / "summary.md"
        os.environ["GITHUB_STEP_SUMMARY"] = str(summary)  # restored by the patch in setUp
        edit(self.f("data/projects/zz-sample-project.yaml"), "status: done", 'status: "done\\nlater | maybe"')
        with contextlib.redirect_stdout(io.StringIO()):
            cc.main(["--root", str(self.root)])
        rows = [l for l in summary.read_text(encoding="utf-8").splitlines() if l.startswith("| error")]
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("'done later \\| maybe' is not allowed", rows[0])

    # --- unusual input: reported as a finding, never a crash or a false error -------------------------------------

    def test_empty_role_is_reported_and_the_gaps_report_still_runs(self):
        edit(self.f("data/people/zz-sample-minimal.yaml"), "role: bsc", "role:")
        self.assertFinds(cc.ERROR, "role: is empty; use one of: faculty")
        self.assertTrue(cc.gaps(cc.Site(self.root)))

    def test_ids_written_as_fields_are_schema_errors_only(self):
        edit(self.f("data/publications/zz-sample-thesis.yaml"), "authors: [zz-sample-alumni]", "authors:\n  - name: zz-sample-alumni")
        edit(self.f("data/projects/zz-sample-project.yaml"), "members: [zz-sample-faculty, zz-sample-phd,",
             "members:\n  - id: zz-sample-faculty\nx: [zz-sample-phd,")
        self.assertFinds(cc.ERROR, "authors[0]: expected text, found a set of fields",
                         "data/publications/zz-sample-thesis.yaml")
        self.assertFinds(cc.ERROR, "members[0]: expected text, found a set of fields")

    def test_text_where_a_list_is_expected_gives_no_follow_on_warnings(self):
        edit(self.f("data/publications/zz-sample-thesis.yaml"), "authors: [zz-sample-alumni]", "authors: zz-sample-alumni")
        self.assertFinds(cc.ERROR, "authors: expected a list, found text",
                         "data/publications/zz-sample-thesis.yaml")
        self.assertFalse([f for f in self.findings(cc.WARNING) if "zz-sample-thesis: no author" in f.message])

    def test_unknown_fields_of_different_types(self):
        with open(self.f("data/people/zz-sample-staff.yaml"), "a", encoding="utf-8") as fh:
            fh.write("1402: award\nadviser: [zz-sample-faculty]\n")
        self.assertFinds(cc.ERROR, "unknown field '1402'")
        self.assertFinds(cc.ERROR, "unknown field 'adviser'")

    def test_a_file_that_is_not_utf8(self):
        self.f("data/people/zz-sample-utf16.yaml").write_text('name_fa: "x"\nname_en: "x"\nrole: bsc\n',
                                                              encoding="utf-16")
        found = [f for f in self.findings() if f.level != cc.DEMO]
        self.assertEqual([(f.file, f.message) for f in found],
                         [("data/people/zz-sample-utf16.yaml", "the file is not UTF-8 text; save it as UTF-8")])

    def test_plain_values_are_read_as_hugo_reads_them(self):
        edit(self.f("data/events/zz-sample-event.yaml"), 'time: "14:00–15:00"', "time: 14:00")
        edit(self.f("data/people/zz-sample-phd.yaml"), 'items_en: ["Python", "Mininet"]', "items_en: [No, yes, on]")
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])

    def test_a_merge_key_may_override_fields(self):
        with open(self.f("data/courses.yaml"), "a", encoding="utf-8") as fh:
            fh.write('- &base\n  id: zz-merge-a\n  level: msc\n  title_fa: "الف"\n  title_en: "Merge A"\n'
                     '- <<: *base\n  id: zz-merge-b\n  title_en: "Merge B"\n')
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])
        self.assertLessEqual({"zz-merge-a", "zz-merge-b"}, cc.Site(self.root).ids["courses"])

    def test_yml_files_are_checked_too(self):
        self.f("data/people/zz-sample-new.yml").write_text('name_fa: "x"\nname_en: "x"\nrole: bsc\nzzq: 1\n',
                                                           encoding="utf-8")
        edit(self.f("data/projects/zz-sample-project.yaml"), "members: [", "members: [zz-sample-new, ")
        found = [f for f in self.findings() if f.level != cc.DEMO]
        self.assertEqual([(f.file, f.message) for f in found],
                         [("data/people/zz-sample-new.yml", "unknown field 'zzq'; it is ignored by the site")])
        self.f("data/people/zz-sample-new.yaml").write_text('name_fa: "x"\nname_en: "x"\nrole: bsc\n', encoding="utf-8")
        self.assertFinds(cc.ERROR, "has the same id; keep one of the two files")

    def test_byte_order_mark_toml_front_matter_and_page_bundles(self):
        fa, en = self.f("content/fa/news/zz-sample-news.md"), self.f("content/en/news/zz-sample-news.md")
        fa.write_text(fa.read_text(encoding="utf-8"), encoding="utf-8-sig")
        en.write_text('+++\ntitle = "Fixture news story"\ndate = 2026-01-16\ntranslationKey = "zz-sample-news"\n'
                      'people = ["zz-sample-faculty"]\n+++\nText.\n', encoding="utf-8")
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])
        for page in (fa, en):
            (page.parent / "zz-sample-news").mkdir()
            page.rename(page.parent / "zz-sample-news" / "index.md")
        self.assertEqual([f for f in self.findings() if f.level != cc.DEMO], [])

    def test_news_dates_with_a_time_zone(self):
        en = self.f("content/en/news/zz-sample-news.md")
        for date, ok in (("2026-01-16 10:00:00 +03:30", True), ("2026-01-16T10:00:00+03:30", True),
                         ("2026-01-16T10:00:00Z", True), ("2026-01-16 lunchtime", False)):
            text = en.read_text(encoding="utf-8")
            en.write_text(re.sub(r"^date: .*$", f"date: {date}", text, flags=re.M), encoding="utf-8")
            with self.subTest(date=date):
                self.assertEqual(not any("date:" in f.message for f in self.findings(cc.ERROR)), ok)

    def test_a_demo_marker_needs_its_closing_bracket(self):
        edit(self.f("data/people/zz-sample-faculty.yaml"), "Fixture biography", "Built a testbed (demonstrated in 2024).")
        self.assertEqual(self.findings(cc.ERROR), [])
        edit(self.f("data/people/zz-sample-faculty.yaml"), "(demonstrated in 2024)", "(demo)")
        self.assertFinds(cc.ERROR, "bio_en: sample text marked (demo)")

    def test_demo_values_in_language_params_point_at_their_table(self):
        self.f("hugo.toml").write_text('[params]\n  demo = false\n  address = "x"\n[languages.en.params]\n'
                                       '  address = "Somewhere (demo)"\n', encoding="utf-8")
        self.assertFinds(cc.ERROR, "address: sample text marked (demo)", "hugo.toml", 5)

    def test_a_bad_item_in_a_block_list_is_reported_on_its_own_line(self):
        edit(self.f("data/projects/zz-sample-project.yaml"), "members: [zz-sample-faculty, zz-sample-phd, zz-sample-alumni]",
             "members:\n  - zz-sample-faculty\n  - zz-sample-phd\n  - zz-sample-alumnii")
        self.assertFinds(cc.ERROR, "members[2]: no person with id 'zz-sample-alumnii'",
                         "data/projects/zz-sample-project.yaml", 10)

    def test_a_set_of_fields_where_a_list_is_expected(self):
        edit(self.f("data/people/zz-sample-phd.yaml"), 'interests_en: ["Testing"]', "interests_en: {a: b}")
        self.assertFinds(cc.ERROR, "interests_en: expected a list, found a set of fields")

    def test_base_url_without_a_trailing_slash_and_links_outside_the_base_path(self):
        public = Path(self._tmp.name) / "public"
        (public / "a").mkdir(parents=True)
        (public / "a" / "index.html").write_text("<p>a</p>", encoding="utf-8")
        (public / "index.html").write_text(
            '<a href="https://host.test/sub/a/">ok</a><a href="https://host.test/sub">home</a>'
            '<a href="https://host.test/sub/missing/">broken</a><a href="/a/">outside</a>', encoding="utf-8")
        found = self.findings(cc.ERROR, built=public, base_url="https://host.test/sub")
        self.assertEqual(sorted(f.message.split(" (on ")[0] for f in found),
                         ["broken link /a/: outside the site, which is served under /sub/",
                          "broken link /sub/missing/: page or file not found"])


class SchemaTest(unittest.TestCase):
    def test_schemas_are_valid_json_schema(self):
        import json
        from jsonschema import Draft202012Validator
        for p in sorted((cc.Path(__file__).resolve().parent.parent / "schemas").glob("*.json")):
            with self.subTest(schema=p.name):
                Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))

    def test_every_x_ref_names_a_collection(self):
        import json
        known = {c.name for c in cc.COLLECTIONS} | {"news"}

        def refs(node):
            if isinstance(node, dict):
                if "x-ref" in node:
                    yield node["x-ref"]
                for v in node.values():
                    yield from refs(v)
            elif isinstance(node, list):
                for v in node:
                    yield from refs(v)
        for p in sorted((cc.Path(__file__).resolve().parent.parent / "schemas").glob("*.json")):
            for name in refs(json.loads(p.read_text(encoding="utf-8"))):
                self.assertIn(name, known, f"{p.name}: x-ref '{name}' is not a collection")


if __name__ == "__main__":
    unittest.main()
