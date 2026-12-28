"""A target is found in its knowledge place however its path is spelt; a target in none is said to be."""

import json
import os
import sys
from pathlib import Path

import pytest

from ingest import tools
from ingest.profile import Profile


def _profile(root):
    return Profile.from_dict({
        "name": "demo", "raw": {"path": "comms"},
        "knowledge": [{"path": "notes"}, {"path": "shared", "audience": "shared"}],
    }, root=root)


def test_dot_dot_is_resolved_before_the_lookup(tmp_path):
    p = _profile(tmp_path)
    for spelt in ("notes/../shared/menu.md", "./shared/./menu.md", str(tmp_path / "notes" / ".." / "shared" / "menu.md")):
        assert p.audience_of(spelt) == "shared", spelt
        assert p.knowledge_of(spelt).path == "shared", spelt


def test_a_link_is_followed_to_the_place_it_reaches(tmp_path):
    (tmp_path / "shared").mkdir()
    (tmp_path / "notes").mkdir()
    try:
        os.symlink(tmp_path / "shared", tmp_path / "notes" / "team")
    except OSError:
        pytest.skip("no symlinks here")
    p = _profile(tmp_path)
    assert p.audience_of("notes/team/menu.md") == "shared"
    assert p.knowledge_of("notes/team/menu.md").path == "shared"


def test_a_place_spelt_with_another_case_is_found_where_the_disk_ignores_case(tmp_path):
    (tmp_path / "shared").mkdir()
    if not (tmp_path / "SHARED").exists():
        pytest.skip("this file system tells case apart")
    assert _profile(tmp_path).audience_of("SHARED/menu.md") == "shared"


def test_the_most_specific_place_still_wins(tmp_path):
    p = Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, "knowledge": [
        {"path": "kb", "audience": "shared"}, {"path": "kb/drafts"}]}, root=tmp_path)
    assert p.knowledge_of("kb/drafts/x.md").path == "kb/drafts"
    assert p.knowledge_of("kb/drafts/../x.md").path == "kb"


@pytest.fixture
def hub(tmp_path, monkeypatch):
    (tmp_path / "demo.toml").write_text(
        'name = "demo"\n[raw]\npath = "comms"\n[[knowledge]]\npath = "notes"\n'
        '[[knowledge]]\npath = "shared"\naudience = "shared"\n'
    )
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    return tmp_path


def test_the_gate_asks_for_a_shared_place_spelt_another_way(hub):
    out = tools.gate(json.dumps([{"verb": "extends", "target": "notes/../shared/menu.md", "summary": "add rye"}]), "demo")
    assert out["decisions"][0]["mode"] == "ask"


def test_the_gate_says_when_no_knowledge_place_holds_a_target(hub):
    out = tools.gate(json.dumps([
        {"verb": "extends", "target": "elsewhere/plan.md", "summary": "add a step"},
        {"verb": "extends", "target": "notes/plan.md", "summary": "add a note"},
    ]), "demo")
    notes = {d["summary"]: d["notes"] for d in out["decisions"]}
    assert any("no knowledge place" in n for n in notes["add a step"])
    assert not any("no knowledge place" in n for n in notes["add a note"])
    assert "no knowledge place" in out["text"]


def _link(link, to):
    try:
        os.symlink(to, link)
    except OSError:
        pytest.skip("no symlinks here")


def test_a_file_seen_from_a_shared_place_through_a_link_stays_shared(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "shared").mkdir()
    (tmp_path / "notes" / "x.md").write_text("x")
    _link(tmp_path / "shared" / "x.md", tmp_path / "notes" / "x.md")
    (tmp_path / "notes" / "team").mkdir()
    _link(tmp_path / "shared" / "team", tmp_path / "notes" / "team")
    p = _profile(tmp_path)
    assert p.audience_of("shared/x.md") == "shared"
    assert p.audience_of("shared/team/new.md") == "shared"
    assert p.audience_of("notes/x.md") == "private"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows takes .. from the path's text before any link")
def test_dot_dot_after_a_link_is_taken_as_the_disk_takes_it(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "shared" / "sub").mkdir(parents=True)
    _link(tmp_path / "notes" / "team", tmp_path / "shared" / "sub")
    assert _profile(tmp_path).audience_of("notes/team/../menu.md") == "shared"


def test_two_entries_reaching_one_folder_take_the_stricter(tmp_path):
    (tmp_path / "shared").mkdir()
    _link(tmp_path / "notes", tmp_path / "shared")
    assert _profile(tmp_path).audience_of("shared/x.md") == "shared"
    assert _profile(tmp_path).audience_of("notes/x.md") == "shared"


def test_on_a_disk_that_ignores_case_a_nested_place_spelt_otherwise_is_found(tmp_path, monkeypatch):
    (tmp_path / "notes" / "pub").mkdir(parents=True)
    p = Profile.from_dict({"name": "demo", "raw": {"path": "comms"}, "knowledge": [
        {"path": "notes"}, {"path": "notes/pub", "audience": "public"}]}, root=tmp_path)

    def folded(path):
        path = os.path.abspath(path)
        return path if not path.startswith(str(tmp_path)) else str(tmp_path) + path[len(str(tmp_path)):].lower()

    monkeypatch.setattr(Path, "exists", lambda self, **kw: os.path.lexists(folded(self)))
    monkeypatch.setattr(os.path, "samefile", lambda a, b: os.stat(folded(a)) == os.stat(folded(b)))
    assert p.audience_of("notes/PUB/x.md") == "public"


def test_the_note_goes_to_the_change_whose_target_no_place_holds_not_to_another_with_its_key(hub):
    out = tools.gate(json.dumps([
        {"verb": "extends", "target": "notes/plan.md", "summary": "inside", "key": "same"},
        {"verb": "extends", "target": "elsewhere/plan.md", "summary": "outside", "key": "same"},
    ]), "demo")
    notes = {d["summary"]: d["notes"] for d in out["decisions"]}
    assert not any("no knowledge place" in n for n in notes["inside"])
    assert any("no knowledge place" in n for n in notes["outside"])


def test_a_decision_reached_through_a_link_under_notes_stays_a_decision(hub):
    (hub / "notes").mkdir()
    (hub / "dec").mkdir()
    _link(hub / "notes" / "declink", hub / "dec")
    (hub / "demo.toml").write_text(
        'name = "demo"\n[raw]\npath = "comms"\n[[knowledge]]\npath = "notes"\n'
        '[[knowledge]]\npath = "dec"\nkind = "decision"\n'
    )
    change = {"verb": "contradicts", "target": "notes/declink/d.md", "summary": "bake on Sundays", "confidence": 0.9}
    assert tools.gate(json.dumps([change]), "demo")["decisions"][0]["mode"] == "ask"
