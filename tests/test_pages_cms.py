"""Tests for .pages.yml, the admin editor's config (Pages CMS). The editor must offer exactly the fields the schemas in
schemas/ allow, mark the same fields required and offer the same choices, so that whatever the admin saves passes the
content check, and a field added to a schema is not forgotten in the editor.

    python3 -m unittest discover -s tests
"""
from __future__ import annotations

import json
import re
import unittest

import yaml

from support import REPO, check_content as cc

# Entries with no schema on purpose: section intros have only a title and a lead.
NO_SCHEMA = ("content/*/*/_index.md",)
# Schema fields the editor leaves out on purpose (kept on save, since settings.content.merge is true).
NOT_IN_EDITOR: dict[str, set] = {}


def load_config() -> dict:
    return yaml.safe_load((REPO / ".pages.yml").read_text(encoding="utf-8"))


def schemas() -> dict:
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "schemas").glob("*.json")}


def resolve(node: dict, doc: dict, all_: dict) -> tuple[dict, dict]:
    """Follows $ref (local or into another schema file) until a node without one; returns it and its document."""
    while isinstance(node, dict) and "$ref" in node:
        file, _, pointer = node["$ref"].partition("#")
        if file:
            doc = all_[file]
        node = doc
        for part in filter(None, pointer.split("/")):
            node = node[part]
    return node, doc


def object_of(node: dict, doc: dict, all_: dict) -> tuple[dict, dict]:
    """The object schema of a value: itself, or its items when it is a list."""
    node, doc = resolve(node, doc, all_)
    if "items" in node and "properties" not in node:
        node, doc = resolve(node["items"], doc, all_)
    return node, doc


def enum_of(node: dict, doc: dict, all_: dict) -> list:
    node, _ = resolve(node, doc, all_)
    return [v for v in node.get("enum", []) if v is not None]


def glob_match(path: str, pattern: str) -> bool:
    """Path.glob's rule: * matches within one folder, never across a /."""
    return re.fullmatch("[^/]*".join(map(re.escape, pattern.split("*"))), path) is not None


def schema_for(path: str) -> str | None:
    """The schema check_content.py validates this path with."""
    for c in cc.COLLECTIONS:
        if any(glob_match(path, pattern) for pattern in c.patterns):
            return c.schema
    return None


class PagesConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.components = cls.config.get("components") or {}
        cls.schemas = schemas()

    def expand(self, field: dict) -> dict:
        if "component" in field:
            return {**self.components[field["component"]], **{k: v for k, v in field.items() if k != "component"}}
        return field

    def entries(self, items=None):
        for item in items if items is not None else self.config["content"]:
            if item.get("type") == "group":
                yield from self.entries(item["items"])
            else:
                yield item

    def sample_path(self, entry: dict) -> str:
        """A file path the entry edits, to find its schema: a collection's folder gets a made-up file name."""
        return entry["path"] + "/sample.yaml" if entry["type"] == "collection" else entry["path"]

    def compare(self, where: str, fields: list, node: dict, doc: dict) -> None:
        props = node.get("properties", {})
        names = set()
        for raw in fields:
            field = self.expand(raw)
            name = field["name"]
            names.add(name)
            if name == "body":
                continue  # the Markdown below the front matter, not a front matter key
            self.assertIn(name, props, f"{where}: the editor has a field '{name}' that the schema does not allow")
            required = name in node.get("required", [])
            self.assertEqual(bool(field.get("required")), required,
                             f"{where}.{name}: required in the {'schema' if required else 'editor'} only")
            if field.get("type") == "select":
                values = [v["value"] if isinstance(v, dict) else v for v in field["options"]["values"]]
                self.assertEqual(sorted(values), sorted(enum_of(props[name], doc, self.schemas)),
                                 f"{where}.{name}: the choices differ from the schema's")
            if field.get("type") == "object":
                obj, obj_doc = object_of(props[name], doc, self.schemas)
                self.compare(f"{where}.{name}", field["fields"], obj, obj_doc)
            if field.get("type") == "reference":
                self.check_reference(f"{where}.{name}", field, props[name], doc)
        missing = set(props) - names - NOT_IN_EDITOR.get(where, set())
        self.assertFalse(missing, f"{where}: schema fields missing from the editor: {sorted(missing)}")

    def check_reference(self, where: str, field: dict, prop: dict, doc: dict) -> None:
        """A pick-from-list field must list the collection the schema's x-ref names, store a bare id, and be a list
        exactly when the schema expects a list."""
        node, node_doc = resolve(prop, doc, self.schemas)
        many = "items" in node
        if many:
            node, _ = resolve(node["items"], node_doc, self.schemas)
        opts = field["options"]
        self.assertEqual(opts["collection"], node.get("x-ref"), f"{where}: lists another collection than the schema")
        self.assertEqual(bool(opts.get("multiple")), many, f"{where}: one value versus a list differs from the schema")
        self.assertEqual(opts.get("value"), "{basename}", f"{where}: must save the id (the file name)")
        target = next((e for e in self.entries() if e["name"] == opts["collection"]), None)
        self.assertIsNotNone(target, f"{where}: no editor entry named {opts['collection']}")
        self.assertEqual(target["type"], "collection", f"{where}: {opts['collection']} is not a collection")
        target_schema = self.schemas[schema_for(self.sample_path(target))]
        for token in re.findall(r"\{fields\.(\w+)\}", opts.get("label", "")):
            self.assertIn(token, resolve(target_schema, target_schema, self.schemas)[0]["properties"], where)

    def test_every_entry_matches_its_schema(self):
        for entry in self.entries():
            path = self.sample_path(entry)
            with self.subTest(entry=entry["name"]):
                self.assertTrue((REPO / entry["path"]).exists(), f"{entry['path']} does not exist")
                schema = schema_for(path)
                if schema is None:
                    self.assertTrue(any(glob_match(path, p) for p in NO_SCHEMA),
                                    f"{entry['name']}: {path} is not checked by any schema in check_content.py")
                    continue
                doc = self.schemas[schema]
                node, node_doc = object_of(doc, doc, self.schemas) if entry.get("list") else resolve(doc, doc, self.schemas)
                self.compare(entry["name"], entry["fields"], node, node_doc)

    def test_names_are_unique(self):
        names = [e["name"] for e in self.entries()]
        self.assertEqual(len(names), len(set(names)))

    def test_media_and_components(self):
        for media in self.config["media"]:
            self.assertTrue(media["input"].startswith("static/"), media["name"])
            self.assertEqual(media["output"], "/" + media["input"].removeprefix("static/"), media["name"])
        used = {f.get("component") for e in self.entries() for f in self._all_fields(e["fields"])}
        self.assertLessEqual(used - {None}, set(self.components), "a field uses an unknown component")

    def test_list_summaries_name_real_fields(self):
        """A collapsed list item shows "{index}. {field}"; a misspelt field would show an empty summary."""
        for e in self.entries():
            for f in self._all_fields(e["fields"]):
                f = self.expand(f)
                summary = ((f.get("list") or {}) if isinstance(f.get("list"), dict) else {}).get(
                    "collapsible", {}).get("summary", "")
                names = {sub["name"] for sub in f.get("fields", [])} | {"index"}
                for token in re.findall(r"\{(\w+)\}", summary):
                    self.assertIn(token, names, f"{e['name']}.{f['name']}: summary uses unknown field {token}")

    def _all_fields(self, fields):
        for f in fields:
            yield f
            f = self.expand(f)
            if f.get("type") == "object":
                yield from self._all_fields(f["fields"])


if __name__ == "__main__":
    unittest.main()
