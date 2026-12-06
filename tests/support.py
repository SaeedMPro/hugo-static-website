"""Helpers shared by the tests: temporary copies of the site built from the kitchen-sink fixture."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KITCHEN = REPO / "tests" / "kitchen-sink"
sys.path.insert(0, str(REPO / "scripts"))

import check_content  # noqa: E402  (needs the path above)

IGNORE = shutil.ignore_patterns(".git", "public", "resources", "tests", "node_modules", ".hugo_build.lock")


def _overlay(dest: Path, append: bool) -> None:
    """Copy the kitchen-sink files into dest. A file named x.append.yaml is added to the end of x.yaml (or becomes it)."""
    for src in sorted(p for p in KITCHEN.rglob("*") if p.is_file()):
        rel = src.relative_to(KITCHEN)
        if src.name.endswith(".append.yaml"):
            target = dest / rel.with_name(src.name.replace(".append.yaml", ".yaml"))
            target.parent.mkdir(parents=True, exist_ok=True)
            existing = target.read_text(encoding="utf-8") if (append and target.exists()) else ""
            if existing and not existing.endswith("\n"):
                existing += "\n"
            target.write_text(existing + src.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)


def fixture_site(dest: Path, demo: bool = False) -> Path:
    """Only the kitchen-sink records and the schemas: a small, complete data set the checker tests can change freely,
    independent of the demo content that real data will replace."""
    shutil.copytree(REPO / "schemas", dest / "schemas")
    (dest / "hugo.toml").write_text(f"[params]\n  demo = {'true' if demo else 'false'}\n", encoding="utf-8")
    _overlay(dest, append=False)
    return dest


def full_site(dest: Path) -> Path:
    """The whole repository with the kitchen-sink records added, for a real Hugo build."""
    shutil.copytree(REPO, dest, ignore=IGNORE, dirs_exist_ok=True)
    _overlay(dest, append=True)
    return dest


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"{old!r} occurs {text.count(old)} times in {path}")
    path.write_text(text.replace(old, new), encoding="utf-8")
