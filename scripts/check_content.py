#!/usr/bin/env python3
"""Check the site's content before it is built and published.

Reads data/ and the content front matter, validates every record against the JSON Schemas in schemas/, then checks
what a schema cannot: that ids and files exist, that both languages are filled in, and a few consistency rules.
With --built it also checks every internal link and #anchor in the built site.

    python3 scripts/check_content.py                 # data and content
    python3 scripts/check_content.py --built public  # also the built site (run hugo first)
    python3 scripts/check_content.py --built public --links-only
    python3 scripts/check_content.py --gaps          # what each person and paper is still missing

Levels:
    error    something is broken or invalid; the pull request check fails
    warning  probably a mistake; shown on the pull request, does not fail it (--strict makes it fail)
    demo     sample data that must be replaced before `demo = false` in hugo.toml; an error once demo is false

Requires PyYAML and jsonschema (scripts/requirements.txt).
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ERROR, WARNING, DEMO = "error", "warning", "demo"
LEVEL_ORDER = {ERROR: 0, WARNING: 1, DEMO: 2}
LANGS = ("fa", "en")
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
# Links to these sites with no path are placeholders ("https://github.com/"), not real profiles or repositories.
PROFILE_HOSTS = {"github.com", "gitlab.com", "scholar.google.com", "orcid.org", "linkedin.com", "www.linkedin.com",
                 "researchgate.net", "www.researchgate.net", "doi.org"}
DEMO_EMAIL_RE = re.compile(r"@example\.(com|org|net)$", re.I)
DEMO_TEXT_RE = re.compile(r"\((?:demo|demo venue|نمایشی)\)")  # the markers the sample data uses


@dataclass(frozen=True, order=True)
class Finding:
    level: str
    file: str
    line: int
    rule: str
    message: str

    def sort_key(self):
        return (LEVEL_ORDER[self.level], self.file, self.line, self.message)


# ---------------------------------------------------------------------------------------------------------------------
# YAML loading: keep line numbers, keep dates as text, catch duplicate keys.

class _Map(dict):
    """A YAML mapping that remembers where it and each of its keys start (1-based lines)."""
    line = 0
    key_lines: dict


class _Seq(list):
    """A YAML list that remembers where it and each of its items start (1-based lines)."""
    line = 0
    item_lines: list


class _Loader(yaml.SafeLoader):
    pass


# Plain values are read the way Hugo reads them (YAML 1.2), not the YAML 1.1 way PyYAML defaults to: 14:00, yes, No
# and on stay text, only true/false are booleans, and dates stay text, so "2026-11-11" is checked the same way quoted
# or not. Checked against Hugo 0.154.5.
_YAML11_ONLY = {"tag:yaml.org,2002:bool", "tag:yaml.org,2002:int", "tag:yaml.org,2002:float",
                "tag:yaml.org,2002:timestamp", "tag:yaml.org,2002:value"}
_Loader.yaml_implicit_resolvers = {
    ch: [(tag, rx) for tag, rx in resolvers if tag not in _YAML11_ONLY]
    for ch, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
                              list("tTfF"))
_Loader.add_implicit_resolver("tag:yaml.org,2002:int",
                              re.compile(r"^[-+]?(?:0b[01_]+|0o?[0-7_]+|0x[0-9a-fA-F_]+|[1-9][0-9_]*|0)$"),
                              list("-+0123456789"))
_Loader.add_implicit_resolver("tag:yaml.org,2002:float",
                              re.compile(r"^[-+]?(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9][0-9_]*)$"
                                         r"|^[-+]?\.(?:inf|Inf|INF)$|^\.(?:nan|NaN|NAN)$"),
                              list("-+0123456789."))


def _construct_map(loader: _Loader, node: yaml.MappingNode) -> _Map:
    # Duplicates are looked for among the mapping's own keys, before a merge (<<: *anchor) adds the anchor's keys,
    # which the mapping's own keys are allowed to override.
    seen = set()
    for key_node, _ in node.value:
        if key_node.tag == "tag:yaml.org,2002:merge":
            continue
        key = loader.construct_object(key_node, deep=True)
        try:
            if key in seen:
                loader.duplicates.append((key, key_node.start_mark.line + 1))
            seen.add(key)
        except TypeError:
            raise yaml.constructor.ConstructorError(None, None, "a key must be a single value, not a list or "
                                                    "a set of fields", key_node.start_mark) from None
    loader.flatten_mapping(node)
    m = _Map()
    m.line = node.start_mark.line + 1
    m.key_lines = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        m.key_lines[key] = key_node.start_mark.line + 1
        m[key] = loader.construct_object(value_node, deep=True)
    return m


def _construct_seq(loader: _Loader, node: yaml.SequenceNode) -> _Seq:
    s = _Seq(loader.construct_object(child, deep=True) for child in node.value)
    s.line = node.start_mark.line + 1
    s.item_lines = [child.start_mark.line + 1 for child in node.value]
    return s


_Loader.add_constructor("tag:yaml.org,2002:map", _construct_map)
_Loader.add_constructor("tag:yaml.org,2002:seq", _construct_seq)


def load_yaml(text: str, file: str, findings: list[Finding], line_offset: int = 0):
    loader = _Loader(text)
    loader.duplicates = []
    try:
        return loader.get_single_data()
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        line = (mark.line + 1 + line_offset) if mark else 0
        findings.append(Finding(ERROR, file, line, "yaml", f"YAML syntax error: {getattr(e, 'problem', e)}"))
        return None
    finally:
        for key, line in loader.duplicates:
            findings.append(Finding(ERROR, file, line + line_offset, "duplicate-key",
                                    f"'{key}' appears twice; only the last one is used"))
        loader.dispose()


def line_of(doc, path) -> int:
    """The line of the deepest mapping key or list item on `path` inside a loaded document."""
    line, node = getattr(doc, "line", 0), doc
    for step in path:
        if isinstance(node, _Map) and step in node:
            line = node.key_lines.get(step, line)
            node = node[step]
        elif isinstance(node, list) and isinstance(step, int) and step < len(node):
            lines = getattr(node, "item_lines", None)
            node = node[step]
            line = lines[step] if lines else getattr(node, "line", line)
        else:
            break
    return line


def blank(v) -> bool:
    return v is None or v == [] or v == {} or (isinstance(v, str) and not v.strip())


def fmt_path(path) -> str:
    out = ""
    for step in path:
        out += f"[{step}]" if isinstance(step, int) else (f".{step}" if out else str(step))
    return out


def suggest(value: str, choices) -> str:
    match = difflib.get_close_matches(str(value), sorted(choices), n=1, cutoff=0.6)
    return f" (did you mean '{match[0]}'?)" if match else ""


# ---------------------------------------------------------------------------------------------------------------------
# The content model.

@dataclass
class Record:
    collection: str
    id: str
    data: dict
    file: str      # repo-relative path
    doc: object    # the loaded document the record sits in, for line numbers
    path: tuple    # where the record sits inside doc
    line_offset: int = 0

    def line(self, *sub) -> int:
        return line_of(self.doc, self.path + tuple(sub)) + self.line_offset


@dataclass
class Collection:
    name: str
    schema: str
    patterns: tuple         # globs under the repo root
    kind: str               # "file": one record per file, id = file name; "list": one file holding a list; "page"
    id_key: str | None = None


def _yaml(stem: str) -> tuple:
    return (stem + ".yaml", stem + ".yml")  # Hugo reads both


COLLECTIONS = [
    Collection("people", "person.schema.json", _yaml("data/people/*"), "file"),
    Collection("projects", "project.schema.json", _yaml("data/projects/*"), "file"),
    Collection("areas", "area.schema.json", _yaml("data/areas/*"), "file"),
    Collection("events", "event.schema.json", _yaml("data/events/*"), "file"),
    Collection("publications", "publications.schema.json", _yaml("data/publications"), "list", "id"),
    Collection("courses", "courses.schema.json", _yaml("data/courses"), "list", "id"),
    Collection("resources", "resources.schema.json", _yaml("data/resources"), "list", "id"),
    Collection("news", "news.schema.json", ("content/*/news/*.md", "content/*/news/*/index.md"), "page",
               "translationKey"),
    Collection("join", "page-join.schema.json", ("content/*/join.md",), "page"),
    Collection("about", "page-about.schema.json", ("content/*/about.md",), "page"),
    Collection("contact", "page-contact.schema.json", ("content/*/contact.md",), "page"),
    Collection("home", "page-home.schema.json", ("content/*/_index.md",), "page"),
    Collection("site", "site.schema.json", _yaml("data/site"), "file"),
]


def _plain(value):
    """TOML dates and times as text, the way the YAML loader keeps them."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value.isoformat() if hasattr(value, "isoformat") else value


def split_front_matter(text: str):
    """(front matter text, line where it starts, "yaml" or "toml") of a Markdown file, or (None, 0, None)."""
    for fence, fmt in (("---", "yaml"), (r"\+\+\+", "toml")):
        m = re.match(rf"^{fence}[ \t]*\r?\n(.*?)^{fence}[ \t]*$", text, re.S | re.M)
        if m:
            return m.group(1), 1, fmt
    return None, 0, None


class Site:
    """Everything loaded from the repository, plus the findings made while loading it."""

    def __init__(self, root: Path):
        self.root = root
        self.findings: list[Finding] = []
        self.records: dict[str, list[Record]] = {c.name: [] for c in COLLECTIONS}
        self.docs: list[tuple[Collection, str, object, int]] = []
        self.registry = Registry()
        self.schemas = {}
        for p in sorted((root / "schemas").glob("*.json")):
            contents = json.loads(p.read_text(encoding="utf-8"))
            self.schemas[p.name] = contents
            self.registry = self.registry.with_resource(p.name, Resource.from_contents(contents))
        self.config = self._load_config()
        self.demo = bool(self.config.get("params", {}).get("demo", False))
        for c in COLLECTIONS:
            self._load(c)
        self.ids = {name: {r.id for r in recs} for name, recs in self.records.items()}

    def _load_config(self) -> dict:
        p = self.root / "hugo.toml"
        if not p.exists():
            return {}
        try:
            return tomllib.loads(p.read_text(encoding="utf-8-sig"))
        except UnicodeDecodeError:
            self.findings.append(Finding(ERROR, "hugo.toml", 0, "encoding", "the file is not UTF-8 text"))
            return {}
        except tomllib.TOMLDecodeError as e:
            self.findings.append(Finding(ERROR, "hugo.toml", 0, "toml", f"TOML syntax error: {e}"))
            return {}

    def _load(self, c: Collection):
        files = sorted({p for pattern in c.patterns for p in self.root.glob(pattern)})
        stems = {}
        named = any(pattern.endswith("/_index.md") for pattern in c.patterns)
        for p in files:
            if p.name == "_index.md" and not named:  # section intros, unless the collection asks for them by name
                continue
            rel = p.relative_to(self.root).as_posix()
            try:
                text = p.read_text(encoding="utf-8-sig")  # a byte order mark is allowed, as in Hugo
            except UnicodeDecodeError:
                self.findings.append(Finding(ERROR, rel, 0, "encoding", "the file is not UTF-8 text; save it as UTF-8"))
                continue
            offset, fmt = 0, "yaml"
            if c.kind == "page":
                text, offset, fmt = split_front_matter(text)
                if text is None:
                    self.findings.append(Finding(ERROR, rel, 1, "front-matter", "no front matter (--- … ---)"))
                    continue
            if fmt == "toml":
                try:
                    doc = _plain(tomllib.loads(text))
                except tomllib.TOMLDecodeError as e:
                    self.findings.append(Finding(ERROR, rel, 1, "toml", f"TOML syntax error: {e}"))
                    continue
            else:
                doc = load_yaml(text, rel, self.findings, offset)
                if doc is None and text.strip():
                    continue  # syntax error, already reported
            self.docs.append((c, rel, doc, offset))
            if c.kind == "file":
                rid = p.stem
                if not ID_RE.match(rid):
                    self.findings.append(Finding(ERROR, rel, 1, "file-name",
                                                 "file name must be lower-case letters, digits and hyphens: it is the "
                                                 "record's id and URL"))
                if rid in stems:
                    self.findings.append(Finding(ERROR, rel, 1, "duplicate-id",
                                                 f"{stems[rid]} has the same id; keep one of the two files"))
                stems.setdefault(rid, rel)
                self.records[c.name].append(Record(c.name, rid, doc if isinstance(doc, dict) else {}, rel, doc, ()))
            elif c.kind == "list":
                seen = {}
                for i, item in enumerate(doc if isinstance(doc, list) else []):
                    if not isinstance(item, dict):
                        continue
                    rid = str(item.get(c.id_key) or "")
                    rec = Record(c.name, rid, item, rel, doc, (i,))
                    if rid and rid in seen:
                        self.findings.append(Finding(ERROR, rel, rec.line(c.id_key), "duplicate-id",
                                                     f"id '{rid}' is used twice (also on line {seen[rid]})"))
                    seen.setdefault(rid, rec.line(c.id_key))
                    self.records[c.name].append(rec)
            else:  # page
                data = doc if isinstance(doc, dict) else {}
                stem = p.parent.name if p.name == "index.md" else p.stem  # a page bundle is named by its folder
                rid = str(data.get(c.id_key) or stem) if c.id_key else rel
                self.records[c.name].append(Record(c.name, rid, data, rel, doc, (), offset))


# ---------------------------------------------------------------------------------------------------------------------
# Checks.

TYPE_NAMES = {"string": "text", "array": "a list", "object": "a set of fields", "integer": "a whole number",
              "number": "a number", "boolean": "true or false", "null": "empty"}


def _type_name(v) -> str:
    for kind, name in ((bool, "true or false"), (str, "text"), (list, "a list"), (dict, "a set of fields"),
                       ((int, float), "a number"), (type(None), "empty")):
        if isinstance(v, kind):  # bool before int: True is an int in Python
            return name
    return type(v).__name__


def _named(doc, path) -> list:
    """Replace a list index at the start of a path by that entry's id: [4, "doi"] → ["nouri2025iot", "doi"]."""
    if path and isinstance(path[0], int) and isinstance(doc, list) and path[0] < len(doc):
        item = doc[path[0]]
        if isinstance(item, dict) and not blank(item.get("id")):
            return [str(item["id"])] + list(path[1:])
    return list(path)


def schema_errors(site: Site) -> None:
    for c, rel, doc, offset in site.docs:
        validator = Draft202012Validator(site.schemas[c.schema], registry=site.registry)
        seen = set()
        for e in sorted(validator.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path))):
            path = list(e.absolute_path)
            line = line_of(doc, path) + offset
            field = fmt_path(_named(doc, path)) or "file"
            schema = e.schema if isinstance(e.schema, dict) else {}
            hint = f" {schema['description']}" if schema.get("description") else ""
            if e.validator == "additionalProperties":
                props = set(schema.get("properties", {}))
                for key in sorted(set(e.instance) - props, key=str):
                    kline = line_of(doc, path + [key]) + offset
                    where = f" in {field}" if path else ""
                    msg = f"unknown field '{key}'{where}{suggest(key, props)}; it is ignored by the site"
                    site.findings.append(Finding(ERROR, rel, kline, "unknown-field", msg))
                continue
            if e.validator == "required":
                key = re.search(r"'([^']+)' is a required property", e.message)
                msg = f"missing required field '{key.group(1) if key else e.message}'" + (f" in {field}" if path else "")
            elif e.validator == "enum":
                allowed = ", ".join(str(x) for x in e.validator_value if x is not None)
                value = "is empty" if blank(e.instance) else f"'{e.instance}' is not allowed"
                msg = f"{field}: {value}; use one of: {allowed}{suggest(e.instance, [x for x in e.validator_value if x])}"
            elif e.validator == "type":
                want = e.validator_value if isinstance(e.validator_value, list) else [e.validator_value]
                want = " or ".join(TYPE_NAMES.get(t, t) for t in want if t != "null")
                msg = f"{field}: expected {want}, found {_type_name(e.instance)}"
            elif e.validator in ("minLength", "pattern") and schema.get("pattern") == "\\S" or (
                    e.validator == "minLength" and e.validator_value == 1):
                msg = f"{field} is empty"
            elif e.validator == "minItems":
                msg = f"{field}: needs at least {e.validator_value} entry"
            elif e.validator == "const":
                msg = f"{field} must be '{e.validator_value}'"
            elif e.validator in ("pattern", "anyOf", "minimum", "maximum"):
                msg = f"{field}: '{e.instance}' is not valid.{hint}"
            else:
                msg = f"{field}: {e.message}"
            if (line, msg) not in seen:
                seen.add((line, msg))
                site.findings.append(Finding(ERROR, rel, line, "schema", msg))


class _Walker:
    """Walks a record alongside its schema, resolving $ref, to apply the custom x-ref, x-file and x-author keywords
    and the bilingual _fa/_en rule."""

    def __init__(self, site: Site, rec: Record):
        self.site, self.rec = site, rec

    def resolve(self, schema, resolver):
        while isinstance(schema, dict) and "$ref" in schema:
            resolved = resolver.lookup(schema["$ref"])
            extra = {k: v for k, v in schema.items() if k != "$ref"}
            schema, resolver = {**resolved.contents, **extra}, resolved.resolver
        return schema, resolver

    def walk(self, schema, value, path, resolver):
        schema, resolver = self.resolve(schema, resolver)
        if not isinstance(schema, dict):
            return
        for branch in schema.get("anyOf", []):
            self.walk(branch, value, path, resolver)
        if "x-ref" in schema and isinstance(value, str):
            self.check_ref(schema["x-ref"], value, path)
        if schema.get("x-file") and isinstance(value, str):
            self.check_file(value, path)
        if schema.get("x-author") and isinstance(value, str):
            self.check_author(value, path)
        if isinstance(value, dict) and "properties" in schema:
            props = schema["properties"]
            self.check_pairs(props, set(schema.get("required", [])), value, path, resolver)
            for key, sub in props.items():
                if key in value:
                    self.walk(sub, value[key], path + (key,), resolver)
        if isinstance(value, list) and "items" in schema:
            for i, item in enumerate(value):
                self.walk(schema["items"], item, path + (i,), resolver)

    def add(self, level, rule, path, message):
        if self.rec.path and self.rec.id:  # an entry of a list file: say which one
            message = f"{self.rec.id}.{message}"
        self.site.findings.append(Finding(level, self.rec.file, self.rec.line(*path), rule, message))

    def check_ref(self, collection, value, path):
        if blank(value):
            return
        known = self.site.ids.get(collection, set())
        if value not in known:
            noun = {"people": "person", "areas": "research area", "projects": "project",
                    "publications": "publication", "news": "news story (translationKey)"}.get(collection, collection)
            self.add(ERROR, "unknown-id", path, f"{fmt_path(path)}: no {noun} with id '{value}'{suggest(value, known)}")

    def check_file(self, value, path):
        if blank(value) or re.match(r"^(https?:|mailto:|tel:|//|#)", value):
            return
        rel = value.lstrip("/")
        if not (self.site.root / "static" / rel).is_file():
            self.add(ERROR, "missing-file", path, f"{fmt_path(path)}: file not found: static/{rel}")

    def check_author(self, value, path):
        if ID_RE.match(value) and value not in self.site.ids["people"]:
            self.add(ERROR, "unknown-id", path,
                     f"{fmt_path(path)}: no person with id '{value}'{suggest(value, self.site.ids['people'])}. "
                     f"Write an outside author as a name, such as \"A. External\"")

    def check_pairs(self, props, required, value, path, resolver):
        for key in props:
            if not key.endswith("_fa") or key[:-3] + "_en" not in props:
                continue
            base = key[:-3]
            if {base + "_fa", base + "_en"} & required:
                continue  # an empty required field is already a schema error
            sub, _ = self.resolve(props[key], resolver)
            if isinstance(sub, dict) and sub.get("x-file"):
                continue  # one CV file is shown on both language versions
            fa, en = value.get(base + "_fa"), value.get(base + "_en")
            if blank(fa) != blank(en):
                have, missing = ("fa", "en") if blank(en) else ("en", "fa")
                lang = {"fa": "Persian", "en": "English"}[missing]
                at = base + "_" + (missing if base + "_" + missing in value else have)  # the line to fill in
                self.add(WARNING, "one-language", path + (at,),
                         f"{fmt_path(path + (base,))}: has {base}_{have} but no {base}_{missing}, so the {lang} "
                         f"page leaves it out")


def reference_checks(site: Site) -> None:
    for c in COLLECTIONS:
        schema = site.schemas[c.schema]
        root_resolver = site.registry.resolver(base_uri=c.schema)
        for rec in site.records[c.name]:
            walker = _Walker(site, rec)
            if c.kind == "list":
                walker.walk(schema.get("items", {}), rec.data, (), root_resolver)
            else:
                walker.walk(schema, rec.data, (), root_resolver)


def translation_checks(site: Site) -> None:
    pages = {lang: {p.relative_to(site.root / "content" / lang).as_posix()
                    for p in (site.root / "content" / lang).rglob("*.md")} for lang in LANGS}
    for lang, other in (("fa", "en"), ("en", "fa")):
        for rel in sorted(pages[lang] - pages[other]):
            site.findings.append(Finding(WARNING, f"content/{lang}/{rel}", 1, "translation",
                                         f"no content/{other}/{rel}: the page exists in one language only"))
    by_file = {r.file: r for r in site.records["news"]}
    for r in site.records["news"]:
        if not r.file.startswith("content/fa/"):
            continue
        twin = by_file.get(r.file.replace("content/fa/", "content/en/", 1))
        if twin and r.data.get("translationKey") != twin.data.get("translationKey"):
            site.findings.append(Finding(ERROR, r.file, r.line("translationKey"), "translation",
                                         f"translationKey '{r.data.get('translationKey')}' differs from "
                                         f"'{twin.data.get('translationKey')}' in {twin.file}"))


def ids_in(value) -> list[str]:
    """The ids in a list field. A field of the wrong shape is already a schema error and gives no ids here."""
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def consistency_checks(site: Site) -> None:
    people = {r.id: r for r in site.records["people"]}
    pubs = {r.id: r for r in site.records["publications"]}

    def warn(rec, rule, msg, *path):
        site.findings.append(Finding(WARNING, rec.file, rec.line(*path), rule, msg))

    for r in site.records["publications"]:
        p = r.data
        if p.get("type") in ("journal", "conference", "thesis") and blank(p.get("venue")) and blank(p.get("school")):
            warn(r, "pub-venue", f"{r.id}: no venue (the journal, conference or university)", "id")
        authors = ids_in(p.get("authors"))
        if authors and not any(a in people for a in authors):
            warn(r, "pub-member", f"{r.id}: no author is a group member, so the paper is on no one's profile",
                 "authors")

    for r in people.values():
        p = r.data
        if (p.get("status") == "alumni" and p.get("role") in ("phd", "msc")
                and not (blank(p.get("thesis_fa")) and blank(p.get("thesis_en")))
                and not any(q.data.get("type") == "thesis" and r.id in ids_in(q.data.get("authors"))
                            for q in site.records["publications"])):
            warn(r, "alumni-thesis", f"{r.id} has graduated with a thesis title, but data/publications.yaml has no "
                                     f"thesis entry with them as author", "thesis_en" if "thesis_en" in p else "thesis_fa")

    for r in people.values():
        for i, book in enumerate(r.data.get("books") or []):
            if isinstance(book, dict) and re.match(r"^(https?:)?//", str(book.get("cover") or "")):
                warn(r, "remote-image", f"books[{i}].cover links to another site; save the image in static/people/ "
                                        f"so it cannot break or be blocked", "books", i, "cover")
        if re.match(r"^(https?:)?//", str(r.data.get("photo") or "")):
            warn(r, "remote-image", "photo links to another site; save it as static/people/<id>.jpg so it cannot "
                                    "break or be blocked for visitors who cannot reach that site", "photo")

    for r in site.records["projects"]:
        members = set(ids_in(r.data.get("members")))
        for i, pid in enumerate(r.data.get("publications") or []):
            q = pubs.get(pid) if isinstance(pid, str) else None
            if q and members and not members & set(ids_in(q.data.get("authors"))):
                warn(r, "project-pub", f"publication '{pid}' has none of the project's members among its authors",
                     "publications", i)


def demo_checks(site: Site) -> None:
    level = DEMO if site.demo else ERROR

    def scan(value, file, line_fn, path=()):
        if isinstance(value, dict):
            for k, v in value.items():
                scan(v, file, line_fn, path + (k,))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                scan(v, file, line_fn, path + (i,))
        elif isinstance(value, str) and value.strip():
            what = None
            u = urlparse(value.strip())
            if u.scheme in ("http", "https") and u.netloc.lower() in PROFILE_HOSTS and u.path in ("", "/"):
                what = f"placeholder link {value}"
            elif DEMO_EMAIL_RE.search(value):
                what = f"placeholder email {value}"
            elif DEMO_TEXT_RE.search(value):
                what = "sample text marked (demo)"
            if what:
                site.findings.append(Finding(level, file, line_fn(path), "demo", f"{fmt_path(path)}: {what}"))

    for c, rel, doc, offset in site.docs:
        scan(doc, rel, lambda path, doc=doc, offset=offset: line_of(doc, list(path)) + offset)
    if site.config:
        text = (site.root / "hugo.toml").read_text(encoding="utf-8-sig").splitlines()

        def toml_line(path):
            """The line of the key at the end of path, looked for inside its own [table]."""
            keys = [k for k in path if isinstance(k, str)]
            if not keys:
                return 0
            header = re.compile(r"^\s*\[\s*" + r"\s*\.\s*".join(map(re.escape, keys[:-1])) + r"\s*\]")
            key = re.compile(rf"^\s*{re.escape(keys[-1])}\s*=")
            start = next((i + 1 for i, l in enumerate(text) if header.match(l)), 0)
            for i in range(start, len(text)):
                if re.match(r"^\s*\[", text[i]):  # the next table
                    break
                if key.match(text[i]):
                    return i + 1
            return 0

        tables = [(("params",), site.config.get("params", {}))]
        for lang, conf in (site.config.get("languages") or {}).items():
            if isinstance(conf, dict):
                tables.append((("languages", lang, "params"), conf.get("params", {})))
        for path, table in tables:
            scan(table, "hugo.toml", toml_line, path)


# ---------------------------------------------------------------------------------------------------------------------
# The built site: internal links and #anchors.

class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.links = set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        for key in ("href", "src"):
            if a.get(key) and not (tag == "link" and a.get("rel") in ("preconnect", "dns-prefetch")):
                self.links.append(a[key])


def built_checks(site: Site, public: Path, base_url: str) -> None:
    pages = {}
    for f in sorted(public.rglob("*.html")):
        page = _Page()
        page.feed(f.read_text(encoding="utf-8", errors="replace"))
        pages[f.resolve()] = page
    base_url = base_url if base_url.endswith("/") else base_url + "/"
    base_path = urlparse(base_url).path or "/"
    broken: dict[tuple[str, str], list[str]] = {}
    for f, page in pages.items():
        for link in page.links:
            original = link
            if link == base_url[:-1] or link.startswith(base_url):
                link = base_path + link[len(base_url):]
            u = urlparse(link)
            if u.scheme or u.netloc or link.startswith(("//", "data:")):
                continue
            path = unquote(u.path)
            if path.startswith("/"):
                if path == base_path[:-1]:
                    path = base_path
                if not path.startswith(base_path):
                    key = (original, f"outside the site, which is served under {base_path}")
                    broken.setdefault(key, []).append(f.relative_to(public.resolve()).as_posix())
                    continue
                target = (public / path[len(base_path):]).resolve()
            elif path:
                target = (f.parent / path).resolve()
            else:
                target = f
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                key = (link, "page or file not found")
            elif u.fragment and target.suffix == ".html" and unquote(u.fragment) not in pages.get(target, _Page()).ids:
                key = (link, "#anchor not found on that page")
            else:
                continue
            broken.setdefault(key, []).append(f.relative_to(public.resolve()).as_posix())
    for (link, why), sources in sorted(broken.items()):
        more = f" and {len(sources) - 1} other pages" if len(sources) > 1 else ""
        site.findings.append(Finding(ERROR, f"{public.name}/{sources[0]}", 0, "broken-link",
                                     f"broken link {link}: {why} (on {sources[0]}{more})"))


# ---------------------------------------------------------------------------------------------------------------------
# Gaps: optional material that each person, paper and project is still missing.

def gaps(site: Site) -> list[tuple[str, str, list[str]]]:
    out = []
    for r in sorted(site.records["people"],
                    key=lambda r: (r.data.get("status") == "alumni", str(r.data.get("role") or ""), r.id)):
        p, miss = r.data, []
        student = p.get("role") in ("phd", "msc", "bsc")
        alumni = p.get("status") == "alumni"
        if blank(p.get("photo")):
            miss.append("photo")
        for lang, name in (("fa", "Persian"), ("en", "English")):
            if blank(p.get(f"bio_{lang}")):
                miss.append(f"{name} bio")
        if not alumni and blank(p.get("email")):
            miss.append("email")
        if all(blank(p.get(k)) for k in ("cv", "cv_fa", "cv_en")) and not alumni:
            miss.append("CV")
        if blank(p.get("interests_fa")) and blank(p.get("interests_en")):
            miss.append("research interests")
        if student and blank(p.get("advisors")):
            miss.append("supervisor")
        if student and p.get("role") != "bsc" and blank(p.get("thesis_fa")) and blank(p.get("thesis_en")):
            miss.append("thesis title")
        if student and blank(p.get("start_year")):
            miss.append("start year")
        if alumni and blank(p.get("end_year")):
            miss.append("graduation year")
        if alumni and blank(p.get("position_fa")) and blank(p.get("position_en")):
            miss.append("current position")
        if miss:
            out.append(("people", f"{r.id} ({p.get('name_en') or p.get('name_fa') or '?'})", miss))
    for r in site.records["publications"]:
        p, miss = r.data, []
        if blank(p.get("venue")) and blank(p.get("school")):
            miss.append("venue")
        if all(blank(p.get(k)) for k in ("doi", "pdf", "url")):
            miss.append("DOI, PDF or link")
        if miss:
            out.append(("publications", r.id, miss))
    for r in site.records["projects"]:
        p, miss = r.data, []
        if blank(p.get("summary_fa")) or blank(p.get("summary_en")):
            miss.append("summary")
        if blank(p.get("members")):
            miss.append("members")
        if miss:
            out.append(("projects", r.id, miss))
    return out


def gaps_markdown(site: Site) -> str:
    rows = gaps(site)
    if not rows:
        return "Nothing is missing.\n"
    lines = []
    for section in ("people", "publications", "projects"):
        part = [r for r in rows if r[0] == section]
        if part:
            lines += [f"**{section.capitalize()}**", "", "| Record | Still missing |", "|---|---|"]
            lines += [f"| {name} | {', '.join(miss)} |" for _, name, miss in part]
            lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------

def run_checks(root: Path, built: Path | None = None, base_url: str = "http://localhost:1313/",
               links_only: bool = False) -> list[Finding]:
    site = Site(root)
    if links_only:
        site.findings = []
    else:
        schema_errors(site)
        reference_checks(site)
        translation_checks(site)
        consistency_checks(site)
        demo_checks(site)
    if built:
        built_checks(site, built, base_url)
    return sorted(set(site.findings), key=Finding.sort_key)


def _gh_escape(s: str, prop: bool = False) -> str:
    s = s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return s.replace(":", "%3A").replace(",", "%2C") if prop else s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent, help="repository root")
    ap.add_argument("--built", type=Path, help="also check links in this built site (the hugo output folder)")
    ap.add_argument("--base-url", default="http://localhost:1313/", help="the --baseURL the site was built with")
    ap.add_argument("--links-only", action="store_true", help="with --built: check only the built site's links")
    ap.add_argument("--gaps", action="store_true", help="print what each person, paper and project is missing")
    ap.add_argument("--demo", action="store_true", help="list every demo placeholder, not just the count")
    ap.add_argument("--strict", action="store_true", help="fail on warnings too")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    if args.links_only and not args.built:
        ap.error("--links-only needs --built")
    findings = run_checks(root, args.built.resolve() if args.built else None, args.base_url, args.links_only)
    counts = {lvl: sum(f.level == lvl for f in findings) for lvl in LEVEL_ORDER}
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"

    for f in findings:
        if f.level == DEMO and not args.demo:
            continue
        where = f"{f.file}:{f.line}" if f.line else f.file
        print(f"{where}: {f.level}: {f.message}")
        if in_actions and f.level != DEMO:
            kind = "error" if f.level == ERROR else "warning"
            loc = f"file={_gh_escape(f.file, True)}" + (f",line={f.line}" if f.line else "")
            print(f"::{kind} {loc},title={_gh_escape('Content check: ' + f.rule, True)}::{_gh_escape(f.message)}")

    site = Site(root)
    summary = f"{counts[ERROR]} errors, {counts[WARNING]} warnings"
    if counts[DEMO]:
        summary += f", {counts[DEMO]} demo placeholders (to replace before demo = false; list them with --demo)"
    print(("\n" if any(f.level != DEMO or args.demo for f in findings) else "") + summary)
    if args.gaps:
        print("\n" + gaps_markdown(site))

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(f"## Content check{' (built site)' if args.built else ''}\n\n{summary}\n\n")
            shown = [f for f in findings if f.level != DEMO]
            if shown:
                out.write("| Level | Where | Problem |\n|---|---|---|\n")
                for f in shown:
                    message = re.sub(r"\s*[\r\n]+\s*", " ", f.message).replace("|", "\\|")  # one table row
                    out.write(f"| {f.level} | `{f.file}:{f.line}` | {message} |\n")
                out.write("\n")
            if not args.built:
                out.write("### Still missing\n\n" + gaps_markdown(site) + "\n")

    failed = counts[ERROR] or (args.strict and counts[WARNING])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
