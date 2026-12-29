"""Filing a folder files its own files and names the sub-folders it left out."""

import pytest

from ingest import tools


@pytest.fixture
def hub(tmp_path, monkeypatch):
    (tmp_path / "demo.toml").write_text('name = "demo"\n[raw]\npath = "comms"\n')
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    return tmp_path


def test_the_sub_folders_left_out_are_named(hub):
    visit = hub / "visit"
    (visit / "photos").mkdir(parents=True)
    (visit / "attachments" / "deeper").mkdir(parents=True)
    (visit / ".cache").mkdir()
    (visit / "notes.txt").write_text("The oven arrives Monday.")
    (visit / "photos" / "oven.jpg").write_bytes(b"\xff\xd8")
    out = tools.file(str(visit), "demo")
    assert out["ok"]
    assert out["left_out"] == ["attachments", "photos"]  # hidden ones stay unsaid, as hidden files do
    assert "attachments" in out["summary"] and "photos" in out["summary"]


def test_a_folder_with_no_sub_folder_says_nothing_of_them(hub):
    (hub / "visit").mkdir()
    (hub / "visit" / "notes.txt").write_text("x")
    out = tools.file(str(hub / "visit"), "demo")
    assert out["ok"] and out.get("left_out", []) == [] and "left out" not in out["summary"]


def test_a_folder_holding_only_sub_folders_says_so(hub):
    (hub / "visit" / "photos").mkdir(parents=True)
    (hub / "visit" / "photos" / "oven.jpg").write_bytes(b"\xff\xd8")
    out = tools.file(str(hub / "visit"), "demo")
    assert not out["ok"] and "photos" in out["summary"]
