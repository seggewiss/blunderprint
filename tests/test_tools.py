"""The release tooling: notes come from the changelog, and the version is consistent everywhere."""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import blunderprint

ROOT = Path(__file__).resolve().parent.parent


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_changelog_has_a_section_for_the_current_version():
    notes = load_tool("release_notes")
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    current = notes.section(text, blunderprint.__version__)
    assert current and "### " in current
    assert "[Unreleased]:" not in current  # link definitions aren't part of a section


def test_release_notes_stop_at_the_next_section():
    notes = load_tool("release_notes")
    text = "## [2.0.0] - x\n\nnew\n\n## [1.0.0] - y\n\nold\n\n[2.0.0]: url\n"
    assert notes.section(text, "2.0.0") == "new"
    assert notes.section(text, "1.0.0") == "old"
    assert notes.section(text, "3.0.0") is None


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", blunderprint.__version__)


def test_stockfish_pins_are_sha256():
    fetch = load_tool("fetch_stockfish")
    assert fetch.this_platform() in fetch.SHA256
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in fetch.SHA256.values())


def test_maia_pins_cover_every_level_the_app_knows():
    from blunderprint import human

    fetch = load_tool("fetch_maia")
    assert set(fetch.MAIA_SHA256) == set(human.LEVELS)
    pins = [fetch.LC0_SHA256, *fetch.MAIA_SHA256.values()]
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in pins)
    assert re.fullmatch(r"[0-9a-f]{40}", fetch.MAIA_COMMIT)
