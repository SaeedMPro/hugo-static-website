#!/usr/bin/env python3
"""Turn member profile form submissions into site content.

A submission is a bundle: a folder holding submission.json and the files the member uploaded. The Apps Script in
intake/apps-script/ makes one bundle per form response. It either commits it to a branch, where
.github/workflows/intake.yml runs this script (automatic), or puts it in a zip in Drive (manual). This script merges
each bundle into data/people/<id>.yaml, data/publications.yaml, static/people/ and static/cv/, then runs the content
check.

    python3 scripts/intake.py export.zip                  # manual: then review `git diff`, commit, open a PR
    python3 scripts/intake.py .intake --consume --report report.md --summary summary.json   # the workflow

Rules:
- A blank answer never deletes or overwrites anything. A filled answer replaces the field. Deleting is done by hand.
- Answers are matched to fields by their question title, through intake/form.json.
- An existing YAML file keeps every line the submission does not change, comments included.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_content  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FORM = REPO / "intake" / "form.json"

# The order of keys in a new person file (the README's order). Keys that are not listed go at the end.
PERSON_KEYS = [
    "name_fa", "name_en", "role", "status", "weight", "areas", "advisors", "title_fa", "title_en",
    "interests_fa", "interests_en", "email", "phone", "office_fa", "office_en", "scholar", "orcid", "github", "website",
    "photo", "cv_fa", "cv_en", "cv", "cv_updated_fa", "cv_updated_en", "start_year", "start_year_en", "end_year",
    "end_year_en", "position_fa", "position_en", "thesis_fa", "thesis_en", "bio_fa", "bio_en",
    "education", "positions", "skills", "books", "awards",
]
BLOCK_TEXT_KEYS = {"bio_fa", "bio_en"}  # always written as a | block, like the rest of the data
PLAIN_KEYS = {"role", "status"}        # choices, written without quotes like the rest of the data
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "0123456789" * 2)
ARABIC = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ە": "ه"})
BIDI_MARKS = re.compile("[‎‏‪-‮⁦-⁩﻿]")
PART_SEP = re.compile(r"\s*[|｜¦]\s*")
LIST_SEP = re.compile(r"\s*(?:[,،؛;]|\n)\s*")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
TITLES = re.compile(r"^(?:dr\.?|prof\.?|eng\.?|mr\.?|ms\.?|mrs\.?|دکتر|استاد|مهندس|پروفسور)\s+", re.I)
STOPWORDS = {"a", "an", "the", "on", "of", "for", "in", "to", "and", "with", "using", "towards", "toward", "via", "by"}
CSL_TYPES = {"article-journal": "journal", "paper-conference": "conference", "thesis": "thesis",
             "posted-content": "preprint", "article": "preprint", "report": "preprint"}
PHOTO_MAX = 1200          # pixels on the long side
LARGE_FILE = 10 * 2 ** 20  # bytes; larger files are flagged in the report


# ---------------------------------------------------------------------------------------------------------------------
# Text

def clean(text) -> str:
    """One line or paragraph of an answer: NFC, Persian letters, no stray direction marks, tidy spaces."""
    t = unicodedata.normalize("NFC", str(text or "")).translate(ARABIC)
    t = BIDI_MARKS.sub("", t).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in t.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", clean(title).replace("‌", " ")).strip()


def fold(text: str) -> str:
    """Latin letters only, lower case, accents removed: for comparing names."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    return re.sub(r"[^a-z]", "", t.encode("ascii", "ignore").decode().lower())


def name_words(name: str) -> list[str]:
    return TITLES.sub("", clean(name)).split()


def same_name(a: str, b: str) -> bool:
    na, nb = " ".join(name_words(a)).lower(), " ".join(name_words(b)).lower()
    return bool(na) and na == nb


def year_of(text, notes, what) -> str | None:
    t = clean(text).translate(DIGITS)
    if not t:
        return None
    if re.fullmatch(r"[0-9]{4}", t):
        return t
    notes.append(f"{what}: '{clean(text)}' is not a four-digit year, so it was left out")
    return None


def split_list(text) -> list[str]:
    return [x for x in (clean(p) for p in LIST_SEP.split(clean(text))) if x]


def lines_of(text) -> list[str]:
    return [line for line in clean(text).split("\n") if line.strip()]


# ---------------------------------------------------------------------------------------------------------------------
# YAML: write only what changes

def q(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # a JSON string is a valid YAML double-quoted scalar


def inline(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(inline(v) for v in value) + "]"
    return q(str(value))


def as_stored(key: str, value):
    """The value as it reads back from the file: text written as a | block ends with one newline."""
    if isinstance(value, str) and (key in BLOCK_TEXT_KEYS or "\n" in value.strip("\n")):
        return value.strip("\n") + "\n"
    return value


def emit(key: str, value) -> list[str]:
    """The lines of one top-level key, in the house style."""
    if isinstance(value, str) and (key in BLOCK_TEXT_KEYS or "\n" in value):
        body = value.strip("\n").split("\n")
        indicator = "|2" if body and body[0].startswith(" ") else "|"
        return [f"{key}: {indicator}"] + [("  " + line) if line else "" for line in body]
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        out = [f"{key}:"]
        for item in value:
            for i, (k, v) in enumerate(item.items()):
                out.append(("  - " if i == 0 else "    ") + f"{k}: {inline(v)}")
        return out
    if key in PLAIN_KEYS and isinstance(value, str) and re.fullmatch(r"[a-z]+", value) \
            and value not in ("true", "false", "null", "yes", "no", "on", "off"):
        return [f"{key}: {value}"]
    return [f"{key}: {inline(value)}"]


class YamlFile:
    """A data file edited key by key: every line outside the keys that change stays as it is."""

    def __init__(self, path: Path, order: list[str]):
        self.path, self.order = path, order
        self.text = path.read_text(encoding="utf-8-sig") if path.exists() else ""

    def _parse(self):
        findings = []
        data = check_content.load_yaml(self.text, self.path.name, findings) if self.text.strip() else None
        if findings:
            raise ValueError(f"{self.path.name} cannot be updated: {findings[0].message}")
        return data if isinstance(data, dict) else check_content._Map()

    def data(self) -> dict:
        return dict(self._parse())

    def set(self, key: str, value) -> None:
        data = self._parse()
        lines = self.text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        new = emit(key, value)
        starts = sorted(getattr(data, "key_lines", {}).values())
        if key in data:
            start = data.key_lines[key] - 1
            end = next((s - 1 for s in starts if s - 1 > start), len(lines))
            while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
                end -= 1  # comments and blank lines after a value belong to what follows
            old = lines[start:end]
            comment = re.search(r"\s+#[^\"']*$", old[0]) if len(old) == 1 and len(new) == 1 else None
            if comment and not new[0].endswith(":"):
                new[0] = new[0].ljust(len(old[0]) - len(comment.group(0))) + comment.group(0)
            lines[start:end] = new
        else:
            at = len(lines)
            position = self.order.index(key) if key in self.order else len(self.order)
            before = [k for k in self.order[:position] if k in data]
            after = [k for k in self.order[position + 1:] if k in data]
            if before:
                prev = data.key_lines[before[-1]] - 1
                end = next((s - 1 for s in starts if s - 1 > prev), len(lines))
                while end > prev + 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
                    end -= 1
                at = end
            elif after:
                at = data.key_lines[after[0]] - 1
            lines[at:at] = new
        self.text = "\n".join(lines) + "\n"
        got = self._parse().get(key)
        if got != value:  # never write a file that does not read back as intended
            raise ValueError(f"{self.path.name}: '{key}' would read back as {got!r}, not {value!r}")

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.text, encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------
# The form

def load_form(path: Path = FORM) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8"))
    return {norm_title(qn["title"]): qn for section in spec["sections"] for qn in section["questions"]}


@dataclass
class Result:
    bundle: str
    id: str = ""
    name: str = ""
    new: bool = False
    failed: str = ""
    changes: list = field(default_factory=list)  # (field, short value)
    files: list = field(default_factory=list)
    pubs_added: list = field(default_factory=list)
    pubs_known: list = field(default_factory=list)
    pubs_failed: list = field(default_factory=list)
    other_pubs: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    touched: set = field(default_factory=set)  # repo-relative paths written
    submitted: str = ""


def parts_of(line: str) -> list[str]:
    return [clean(p) for p in PART_SEP.split(line.strip())]


def paired(kind: str, fa_text: str, en_text: str, notes: list, what: str) -> list[dict]:
    """Entries from one paragraph per language, one entry per line, parts separated by |, paired by line order."""
    fa_lines, en_lines = lines_of(fa_text), lines_of(en_text)
    if fa_lines and en_lines and len(fa_lines) != len(en_lines):
        notes.append(f"{what}: {len(fa_lines)} Persian lines and {len(en_lines)} English lines; paired by order")
    entries = []
    for i in range(max(len(fa_lines), len(en_lines))):
        sides = {lang: parts_of(lines[i]) if i < len(lines) else [] for lang, lines in (("fa", fa_lines), ("en", en_lines))}
        entry = {}
        if kind == "entries":
            for lang, parts in sides.items():
                if len(parts) > 3:
                    notes.append(f"{what} line {i + 1} ({lang}): more than 3 parts; the rest went into the place")
                    parts = parts[:2] + [" | ".join(parts[2:])]
                names = {1: ["what"], 2: ["when", "what"], 3: ["when", "what", "where"]}.get(len(parts), [])
                for name, value in zip(names, parts):
                    if value:
                        entry[f"{name}_{lang}"] = value
            entry = {k: entry[k] for k in sorted(entry, key=lambda k: (["when", "what", "where"].index(k[:-3]), k[-2:] != "fa"))}
        elif kind == "books":
            year = None
            for lang, parts in sides.items():
                for name, value in zip(["title", "kind", "publisher"], parts[:3]):
                    if value:
                        entry[f"{name}_{lang}"] = value
                if len(parts) > 3 and not year:
                    year = year_of(parts[3], notes, f"{what} line {i + 1}")
            for lang, other in (("fa", "en"), ("en", "fa")):
                if f"title_{lang}" not in entry and f"title_{other}" in entry:
                    entry[f"title_{lang}"] = entry[f"title_{other}"]
                    notes.append(f"{what} line {i + 1}: no title in {'Persian' if lang == 'fa' else 'English'}, so "
                                 f"the other title is used on both pages")
            if "title_fa" not in entry:
                notes.append(f"{what} line {i + 1}: no title, so it was left out")
                continue
            entry = {k: entry[k] for k in ("title_fa", "title_en", "kind_fa", "kind_en", "publisher_fa", "publisher_en")
                     if k in entry}
            if year:
                entry["year"] = year
        elif kind == "awards":
            when = None
            for lang, parts in sides.items():
                if len(parts) >= 2:
                    when = when or year_of(parts[0], notes, f"{what} line {i + 1}")
                    text = " | ".join(parts[1:])
                elif parts:
                    text = parts[0]
                else:
                    continue
                if text:
                    entry[f"text_{lang}"] = text
            if when:
                entry = {"when": when, **entry}
        elif kind == "skills":
            for lang, parts in sides.items():
                line = " | ".join(parts)
                label, sep, items = line.partition(":") if ":" in line else line.partition("：")
                if not sep:
                    label, items = "", line
                if clean(label):
                    entry[f"label_{lang}"] = clean(label)
                if split_list(items):
                    entry[f"items_{lang}"] = split_list(items)
            entry = {k: entry[k] for k in ("label_fa", "label_en", "items_fa", "items_en") if k in entry}
        if entry:
            entries.append(entry)
    return entries


def people_matching(text: str, people: dict) -> tuple[list[str], list[str]]:
    """Person ids for a list of names or ids; and the names that matched no one."""
    ids, unknown = [], []
    for name in split_list(text):
        if name in people:
            ids.append(name)
            continue
        hits = [pid for pid, p in people.items()
                if same_name(name, p.get("name_fa") or "") or same_name(name, p.get("name_en") or "")]
        if not hits:  # the family name alone, if only one person has it
            last = name_words(name)[-1:] or [""]
            hits = [pid for pid, p in people.items()
                    if any(name_words(p.get(k) or "")[-1:] == last for k in ("name_fa", "name_en"))]
        (ids.append(hits[0]) if len(hits) == 1 else unknown.append(name))
    return list(dict.fromkeys(ids)), unknown


def answers_to_fields(sub: dict, form: dict, people: dict, res: Result) -> tuple[dict, dict, list, bool]:
    """(fields, uploads by field, DOIs, consent) from a submission."""
    fields, uploads, dois, consent = {}, {}, [], False
    pairs: dict[str, dict] = {}
    for title, value in (sub.get("answers") or {}).items():
        qn = form.get(norm_title(title))
        if qn is None:
            res.notes.append(f"unknown question '{title}': not in intake/form.json, so it was ignored")
            continue
        if isinstance(value, list):
            value = "\n".join(str(v) for v in value) if qn.get("kind") != "consent" else value
        kind, key = qn.get("kind") or qn["type"], qn["field"]
        if qn["type"] == "file":
            continue  # uploads arrive as files, never as text
        if kind == "consent":
            consent = bool(value) and value not in ([], "")
            continue
        if kind == "admin" or not clean(value):
            continue  # the Apps Script has already used the admin answer; a blank answer changes nothing
        if kind in ("entries", "books", "awards", "skills"):
            pairs.setdefault(key, {"kind": kind, "fa": "", "en": "", "title": title})[qn.get("lang", "fa")] = value
        elif kind == "choice":
            choice = next((c["value"] for c in qn["choices"] if norm_title(c["label"]) == norm_title(value)), None)
            if choice is None:
                res.notes.append(f"{key}: '{value}' is not one of the form's choices, so it was left out")
            else:
                fields[key] = choice
        elif kind == "year":
            if (y := year_of(value, res.notes, key)):
                fields[key] = y
        elif kind == "list":
            fields[key] = split_list(value)
        elif kind == "email":
            email = clean(value).lower()
            if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
                fields[key] = email
            else:
                res.notes.append(f"{key}: '{value}' is not an email address, so it was left out")
        elif kind == "url":
            url = clean(value)
            url = url if re.match(r"^https?://", url, re.I) else "https://" + url.lstrip("/")
            if re.fullmatch(r"https?://[^\s/]+\.[^\s]+", url, re.I):
                fields[key] = url
            else:
                res.notes.append(f"{key}: '{value}' is not a web address, so it was left out")
        elif kind == "orcid":
            m = re.search(r"[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]", clean(value).translate(DIGITS).upper())
            if m:
                fields[key] = "https://orcid.org/" + m.group(0)
            else:
                res.notes.append(f"{key}: '{value}' is not an ORCID iD, so it was left out")
        elif kind == "people":
            ids, unknown = people_matching(value, people)
            if ids:
                fields[key] = ids
            for name in unknown:
                res.notes.append(f"{key}: no one called '{name}' is on the site yet, so they were left out")
        elif kind == "dois":
            dois += [d.rstrip(".,;)]") for d in DOI_RE.findall(clean(value))]
        elif kind == "note":
            res.other_pubs += lines_of(value)
        else:  # text, paragraph
            fields[key] = clean(value)
    for key, p in pairs.items():
        entries = paired(p["kind"], p["fa"], p["en"], res.notes, key)
        if entries:
            fields[key] = entries
    for title, names in (sub.get("files") or {}).items():
        qn = form.get(norm_title(title))
        if qn is None or qn["type"] != "file":
            res.notes.append(f"unknown upload question '{title}': not in intake/form.json, so its files were ignored")
        elif names:
            uploads[qn["field"]] = list(names)
    return fields, uploads, list(dict.fromkeys(dois)), consent


def new_id(name_en: str, people: dict) -> str:
    words = [fold(w) for w in name_words(name_en)]
    words = [w for w in words if w] or ["member"]
    candidates = [words[-1]] + ([f"{words[-1]}-{words[0]}"] if len(words) > 1 else [])
    for c in candidates:
        if c not in people:
            return c
    n = 2
    while f"{candidates[-1]}-{n}" in people:
        n += 1
    return f"{candidates[-1]}-{n}"


def resolve_person(sub: dict, fields: dict, people: dict) -> tuple[str, bool]:
    person = clean(sub.get("person") or "").lower()
    if person and check_content.ID_RE.match(person):
        return person, person not in people
    name = fields.get("name_en", "")
    hits = [pid for pid, p in people.items() if name and same_name(name, p.get("name_en") or "")]
    if len(hits) == 1:
        return hits[0], False
    return new_id(name, people), True


# ---------------------------------------------------------------------------------------------------------------------
# Files

def save_image(src: Path, dest: Path, longest: int, res: Result, what: str) -> bool:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        if src.suffix.lower() in (".jpg", ".jpeg"):
            shutil.copyfile(src, dest)
            res.notes.append(f"{what}: copied without resizing (Pillow is not installed)")
            return True
        res.notes.append(f"{what}: only a JPEG can be used without Pillow, so it was left out")
        return False
    try:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            size = im.size
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                back = Image.new("RGB", im.size, "white")
                back.paste(im, mask=im.getchannel("A"))
                im = back
            im = im.convert("RGB")
            im.thumbnail((longest, longest))
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, "JPEG", quality=85, optimize=True, progressive=True)  # no EXIF: drops location data
            res.files.append(f"`{dest.parent.name}/{dest.name}`: {size[0]}×{size[1]} → {im.size[0]}×{im.size[1]}")
            return True
    except Exception as e:  # Pillow raises several kinds for files it cannot read
        res.notes.append(f"{what}: the file could not be read as an image ({type(e).__name__}); ask for a JPG or PNG")
        return False


def save_pdf(src: Path, dest: Path, res: Result, what: str) -> bool:
    data = src.read_bytes()
    if b"%PDF-" not in data[:1024]:
        res.notes.append(f"{what}: '{src.name}' is not a PDF, so it was left out")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    size = len(data) / 2 ** 20
    res.files.append(f"`cv/{dest.name}`: {size:.1f} MB")
    if len(data) > LARGE_FILE:
        res.notes.append(f"{what}: {size:.1f} MB is large for a web page; a smaller export may be better")
    return True


# ---------------------------------------------------------------------------------------------------------------------
# Publications

def fetch_csl(doi: str):
    """The DOI's metadata as CSL JSON, from doi.org (Crossref, DataCite and others), or None."""
    url = "https://doi.org/" + urllib.parse.quote(doi, safe="/:;()._-")
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.citationstyles.csl+json",
                                               "User-Agent": "site-intake/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def first(value) -> str:
    if isinstance(value, list):
        value = next((v for v in value if v), "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(value or "")))).strip()


def csl_year(csl: dict) -> int | None:
    for key in ("issued", "published-print", "published-online", "created"):
        try:
            year = int(csl[key]["date-parts"][0][0])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if 1900 <= year <= 2100:
            return year
    return None


def outside_name(author: dict) -> str:
    if author.get("literal"):
        name = clean(author["literal"])
    else:
        given, family = clean(author.get("given")), clean(author.get("family"))
        if given and re.search(r"[A-Za-z]", given):
            given = " ".join(f"{p[0]}." for p in re.split(r"[\s.]+", given) if p)
        name = f"{given} {family}".strip()
    return name[:1].upper() + name[1:] if check_content.ID_RE.match(name) else name  # never read as a person id


def authors_of(csl: dict, people: dict, submitter: str, res: Result) -> list[str]:
    index = []
    for pid, p in people.items():
        words = name_words(p.get("name_en") or "")
        if words:
            index.append((pid, fold(words[0])[:1], fold(words[-1])))
    out, matched = [], False
    for a in csl.get("author") or []:
        fam, init = fold(a.get("family")), fold(a.get("given"))[:1]
        hits = [pid for pid, i, f in index if fam and f == fam and (not init or i == init)]
        if len(hits) == 1:
            out.append(hits[0])
            matched = matched or hits[0] == submitter
        else:
            out.append(outside_name(a))
    if submitter and not matched and out:
        res.notes.append(f"{submitter} was not recognised among the authors of {first(csl.get('title'))[:60]!r}; "
                         f"check the authors list")
    return out


def pub_id(csl: dict, year: int, taken: set) -> str:
    authors = csl.get("author") or [{}]
    family = fold(authors[0].get("family") or authors[0].get("literal")) or "paper"
    word = next((fold(w) for w in re.findall(r"[A-Za-z0-9]+", first(csl.get("title"))) if w.lower() not in STOPWORDS
                 and fold(w)), "")
    base = f"{family}{year}{word}"
    pid, n = base, 0
    while pid in taken:
        n += 1
        pid = base + "bcdefghijklmnopqrstuvwxyz"[n - 1] if n < 26 else f"{base}-{n}"
    return pid


def add_publications(root: Path, dois: list, people: dict, submitter: str, fetch, res: Result) -> None:
    path = root / "data" / "publications.yaml"
    site = check_content.Site(root)
    known = {str(r.data.get("doi") or "").lower(): r.id for r in site.records["publications"] if r.data.get("doi")}
    taken = set(site.ids["publications"])
    entries = []
    for doi in dois:
        if doi.lower() in known:
            res.pubs_known.append(f"{doi} (`{known[doi.lower()]}`)")
            continue
        csl = fetch(doi)
        kind = CSL_TYPES.get((csl or {}).get("type"))
        year = csl_year(csl) if csl else None
        title = first(csl.get("title")) if csl else ""
        if not csl or not kind or not year or not title:
            why = "not found" if not csl else f"type '{csl.get('type')}' is not used on the site" if not kind \
                else "no year" if not year else "no title"
            res.pubs_failed.append(f"{doi}: {why}")
            continue
        authors = authors_of(csl, people, submitter, res)
        if not authors:
            res.pubs_failed.append(f"{doi}: no authors")
            continue
        pid = pub_id(csl, year, taken)
        taken.add(pid)
        venue = first(csl.get("container-title")) or (first(csl.get("publisher")) if kind != "journal" else "")
        lines = [f"- id: {pid}", f"  year: {year}", f"  type: {kind}", f"  title: {q(title)}",
                 "  authors: [" + ", ".join(a if check_content.ID_RE.match(a) else q(a) for a in authors) + "]"]
        if venue:
            lines.append(f"  {'school' if kind == 'thesis' else 'venue'}: {q(venue)}")
        lines.append(f"  doi: {q(doi)}")
        if re.search("[؀-ۿ]", title):
            lines.append("  lang: fa")
        entries.append("\n".join(lines))
        known[doi.lower()] = pid
        res.pubs_added.append(f"`{pid}`: {title} ({venue + ', ' if venue else ''}{year})")
    if entries:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        text = (text.rstrip("\n") + "\n" if text.strip() else "") + "\n".join(entries) + "\n"
        path.write_text(text, encoding="utf-8")
        res.touched.add("data/publications.yaml")


# ---------------------------------------------------------------------------------------------------------------------
# One bundle

def short(value) -> str:
    if isinstance(value, list):
        if value and isinstance(value[0], dict):
            return f"{len(value)} entr{'y' if len(value) == 1 else 'ies'}"
        value = ", ".join(map(str, value))
    value = str(value).replace("\n", " ")
    return value if len(value) <= 70 else value[:67] + "…"


def apply_bundle(bundle: Path, root: Path, form: dict, fetch=fetch_csl) -> Result:
    res = Result(bundle=bundle.name)
    try:
        sub = json.loads((bundle / "submission.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        res.failed = f"submission.json cannot be read: {e}"
        return res
    res.submitted = str(sub.get("submitted") or "")
    people = {r.id: r.data for r in check_content.Site(root).records["people"]}
    fields, uploads, dois, consent = answers_to_fields(sub, form, people, res)
    if not consent:
        res.failed = "no consent to publish, so nothing was changed"
        return res
    pid, res.new = resolve_person(sub, fields, people)
    res.id, res.name = pid, fields.get("name_en") or (people.get(pid) or {}).get("name_en") or pid
    if res.new and not (fields.get("name_fa") and fields.get("name_en") and fields.get("role")):
        res.failed = "a new member needs a Persian name, an English name and a role"
        return res

    folder = root / "data" / "people"
    path = next((p for p in (folder / f"{pid}.yaml", folder / f"{pid}.yml") if p.exists()), folder / f"{pid}.yaml")
    doc = YamlFile(path, PERSON_KEYS)
    current = doc.data()
    if res.new and "status" not in fields:
        fields["status"] = "current"

    # Files first: they set fields too.
    for key, lang in (("cv_fa", "fa"), ("cv_en", "en")):
        for name in uploads.get(key, [])[:1]:
            if save_pdf(bundle / name, root / "static" / "cv" / f"{pid}-{lang}.pdf", res, key):
                fields[key] = f"cv/{pid}-{lang}.pdf"
                res.touched.add(f"static/cv/{pid}-{lang}.pdf")
    for name in uploads.get("photo", [])[:1]:
        if save_image(bundle / name, root / "static" / "people" / f"{pid}.jpg", PHOTO_MAX, res, "photo"):
            fields["photo"] = f"people/{pid}.jpg"
            res.touched.add(f"static/people/{pid}.jpg")
    covers = uploads.get("covers", [])
    if covers:
        books = [dict(b) for b in (fields.get("books") or current.get("books") or []) if isinstance(b, dict)]
        if len(covers) > len(books):
            res.notes.append(f"covers: {len(covers)} images for {len(books)} books; the extra images were left out")
        for i, (book, name) in enumerate(zip(books, covers), start=1):
            rel = f"people/{pid}-book-{i}.jpg"
            if save_image(bundle / name, root / "static" / rel, 800, res, f"cover {i}"):
                book["cover"] = rel
                res.touched.add(f"static/{rel}")
        if books:
            fields["books"] = books

    for key in [k for k in PERSON_KEYS if k in fields] + [k for k in fields if k not in PERSON_KEYS]:
        value = as_stored(key, fields[key])
        if current.get(key) != value:
            doc.set(key, value)
            res.changes.append((key, short(fields[key])))
    if res.changes:
        doc.save()
        res.touched.add(path.relative_to(root).as_posix())
    if dois:
        people[pid] = doc.data()
        add_publications(root, dois, people, pid, fetch, res)
    return res


# ---------------------------------------------------------------------------------------------------------------------
# Bundles, report, command line

def find_bundles(paths: list[Path], scratch: Path) -> list[Path]:
    found = []
    for p in paths:
        if p.is_file() and zipfile.is_zipfile(p):
            dest = scratch / p.stem
            with zipfile.ZipFile(p) as z:
                for member in z.namelist():
                    if not (dest / member).resolve().is_relative_to(dest.resolve()):
                        raise SystemExit(f"{p}: unsafe path in the zip: {member}")
                z.extractall(dest)
            p = dest
        if (p / "submission.json").is_file():
            found.append(p)
        elif p.is_dir():
            found += sorted(s.parent for s in p.rglob("submission.json"))
        else:
            raise SystemExit(f"{p}: not a bundle folder or zip")
    return found


def when(iso: str) -> str:
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    try:
        from zoneinfo import ZoneInfo
        return t.astimezone(ZoneInfo("Asia/Tehran")).strftime("%d/%m/%Y %H:%M") + " (Tehran)"
    except Exception:
        return t.strftime("%d/%m/%Y %H:%M UTC")


def report(results: list[Result], findings: list) -> str:
    out = []
    for r in results:
        head = f"## {r.name or r.bundle}" + (f" (`{r.id}`)" if r.id else "") + (" · new member" if r.new else "")
        out += [head, ""]
        if r.submitted:
            out += [f"Submitted {when(r.submitted)} through the profile form.", ""]
        if r.failed:
            out += [f"**Not applied:** {r.failed}.", ""]
            continue
        if r.changes:
            out += ["| Field | New value |", "|---|---|"]
            out += [f"| `{k}` | {v.replace('|', chr(92) + '|')} |" for k, v in r.changes]
            out.append("")
        elif not (r.pubs_added or r.files):
            out += ["No changes: every answer matches the site already.", ""]
        if r.files:
            out += ["**Files:** " + "; ".join(r.files), ""]
        if r.pubs_added or r.pubs_known or r.pubs_failed:
            out.append("**Publications**")
            out += [f"- Added {p}" for p in r.pubs_added]
            out += [f"- Already listed: {p}" for p in r.pubs_known]
            out += [f"- Could not add {p}" for p in r.pubs_failed]
            if r.pubs_added:
                out.append("- Check the authors, and add `areas` if you like.")
            out.append("")
        if r.other_pubs:
            out += ["**Publications without a DOI** (add them by hand):"] + [f"- {p}" for p in r.other_pubs] + [""]
        if r.notes:
            out += ["**Check:**"] + [f"- {n}" for n in r.notes] + [""]
    touched = {t for r in results for t in r.touched}
    errors = [f for f in findings if f.level == check_content.ERROR]
    mine = [f for f in findings if f.level == check_content.WARNING and f.file in touched]
    def count(n, word):
        return f"{n} {word}{'' if n == 1 else 's'}"
    out.append(f"**Content check:** {count(len(errors), 'error')}, {count(len(mine), 'warning')} in the changed files.")
    out += [f"- {f.level}: `{f.file}:{f.line}` {f.message}" for f in errors + mine]
    return "\n".join(out).rstrip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bundles", nargs="+", type=Path, help="bundle folders, folders of bundles, or export zips")
    ap.add_argument("--root", type=Path, default=REPO, help="repository root")
    ap.add_argument("--form", type=Path, default=FORM, help="the form definition")
    ap.add_argument("--report", type=Path, help="write the Markdown report here (the PR body) instead of printing it")
    ap.add_argument("--summary", type=Path, help="write a JSON summary here (for the workflow)")
    ap.add_argument("--consume", action="store_true", help="delete the bundle folders afterwards (the workflow)")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    form = load_form(args.form)
    with tempfile.TemporaryDirectory() as tmp:
        bundles = find_bundles([b.resolve() for b in args.bundles], Path(tmp))
        if not bundles:
            print("No bundles (folders with submission.json) found.", file=sys.stderr)
            return 1
        results = []
        for b in bundles:
            try:
                results.append(apply_bundle(b, root, form))
            except ValueError as e:  # a data file that cannot be updated safely
                results.append(Result(bundle=b.name, failed=str(e)))
    findings = check_content.run_checks(root)
    text = report(results, findings)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    else:
        print(text)
    ok = [r for r in results if not r.failed]
    if args.summary:
        names = [r.name for r in ok]
        title = (f"Profile: {names[0]} ({ok[0].id})" if len(ok) == 1 else f"Profiles: {', '.join(names)}") if ok \
            else "Profile form submission (not applied)"
        args.summary.write_text(json.dumps({
            "title": title,
            "people": [{"id": r.id, "name": r.name, "new": r.new} for r in ok],
            "new_member": any(r.new for r in ok),
            "failed": [r.bundle for r in results if r.failed],
            "changed": len({t for r in ok for t in r.touched}),
            "errors": sum(f.level == check_content.ERROR for f in findings),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.consume:
        for b in args.bundles:
            if b.is_dir():
                shutil.rmtree(b)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
