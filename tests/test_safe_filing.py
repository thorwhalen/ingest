# SPDX-License-Identifier: MIT
"""Nothing filed is lost: two runs at once, a run cut short, a store with records that cannot be read."""

import json
import os
import subprocess
import sys

import pytest

from ingest import record, state, tools
from ingest.items import Item
from ingest.record import file_item, folder_store, iter_records, read_record

LATER = "2031-03-05T10:00:00Z"


def _message(mid, text, *, ref="fake:x/y", **said):
    return {
        "id": mid,
        "conversation": {"ref": ref},
        "author": {"handle": "ada"},
        "sent_at": "2031-03-04T10:00:00Z",
        "text": text,
        **said,
    }


def _take(profile, *messages):
    return tools.take(str(profile), payload=json.dumps({"messages": messages}))


def _records(profile):
    return list(iter_records(store=folder_store(profile.parent / "raw")))


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    path = tmp_path / "demo.toml"
    path.write_text('name = "demo"\n[raw]\npath = "raw"\ncommit = false\n[limits]\nitem_bytes = 900\n')
    return path


_RUN = """
import json, sys
from ingest import tools
who, profile = sys.argv[1:]
sent = {"author": {"handle": "ada"}, "sent_at": "2031-03-04T10:00:00Z"}
both = {"id": "both", "conversation": {"ref": "fake:x/both"}, "text": "The same to each", **sent}
for i in range(6):
    mine = {"id": f"{who}{i}", "conversation": {"ref": f"fake:x/{who}"}, "text": f"Daily note\\n{who}{i}", **sent}
    assert tools.take(profile, payload=json.dumps({"messages": [mine, both]}))["ok"]
"""


def test_runs_at_the_same_time_keep_every_item(profile, tmp_path):
    runs = [subprocess.Popen([sys.executable, "-c", _RUN, who, str(profile)]) for who in "abc"]
    assert [run.wait(timeout=100) for run in runs] == [0, 0, 0]
    filed = _records(profile)
    texts = [(tmp_path / "raw" / r["id"] / r["files"][0]["name"]).read_text() for r in filed]
    wanted = {f"{who}{i}" for who in "abc" for i in range(6)}
    assert len(filed) == len(wanted) + 1 and all(any(w in text for text in texts) for w in wanted)
    assert tools.verify(str(profile))["ok"]
    assert tools.usage(str(profile))["total"]["received"] == len(wanted) + 1


@pytest.mark.parametrize("spoilt", ["a: [unclosed", "schema: older/1\n", None])
def test_a_folder_that_is_there_is_never_written_over(profile, spoilt):
    first = _take(profile, _message("m1", "Menu notes\nfirst"))["records"][0]["id"]
    folder = profile.parent / "raw" / first
    if spoilt is None:
        (folder / "record.yaml").unlink()
    else:
        (folder / "record.yaml").write_text(spoilt)
    before = {f.name: f.read_bytes() for f in folder.iterdir()}
    second = _take(profile, _message("m2", "Menu notes\nsecond"))["records"][0]["id"]
    assert second == f"{first}-2"
    assert {f.name: f.read_bytes() for f in folder.iterdir()} == before


def test_nor_in_any_other_store():
    item = Item(source="a:1", kind="document", title="Menu", parts={"a.md": "one"}, sent="2031-03-04")
    store = {"20310304__menu/record.yaml": b"a: [unclosed", "20310304__menu-2/a.md": b"another"}
    held = dict(store)
    assert file_item(item, store=store).id == "20310304__menu-3"
    assert {k: store[k] for k in held} == held


def test_the_files_of_a_run_that_was_killed_are_taken_up_again(profile):
    raw = profile.parent / "raw"
    first = _take(profile, _message("m1", "Menu notes\nfirst"))["records"][0]["id"]
    (raw / first / "record.yaml").unlink()  # killed between the files and the record
    assert _take(profile, _message("m1", "Menu notes\nfirst"))["records"][0]["id"] == first
    assert [f.name for f in raw.iterdir() if f.is_dir()] == [first]


def test_a_record_that_cannot_be_written_leaves_nothing(tmp_path, monkeypatch):
    store = folder_store(tmp_path)
    item = Item(
        source="a:1", kind="document", title="Menu", parts={"a.md": "one", "b.md": "two"}, sent="2031-03-04"
    )

    def full(record):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(record, "_dump", full)
    with pytest.raises(OSError, match="No space"):
        file_item(item, store=store)
    assert not list(tmp_path.iterdir())
    monkeypatch.undo()
    assert file_item(item, store=store).id == "20310304__menu"


@pytest.mark.parametrize("others", [False, True])
def test_a_run_stopped_before_it_marked_the_old_record_is_finished(profile, tmp_path, monkeypatch, others):
    page = tmp_path / "price.md"

    def file(text, source, sent):
        page.write_text(text)
        return tools.file(str(page), str(profile), source=source, sent=sent)["records"][0]["id"]

    old = file("Price is 10", "drive:1", "2031-03-04")
    if others:  # another source said it too, so it stays to be integrated
        assert file("Price is 10", "drive:2", "2031-03-04") == old

    def stopped(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(record, "_supersede", stopped)
        with pytest.raises(KeyboardInterrupt):
            file("Price is 12", "drive:1", "2031-03-05")
    for _ in range(2):  # and once only
        new = file("Price is 12", "drive:1", "2031-03-05")
    held = read_record(old, store=folder_store(profile.parent / "raw"))
    assert held.get("superseded_by") == (None if others else new)
    assert sum(new in h["event"] for h in held["history"]) == 1
    waiting = [r["id"] for r in tools.pending(str(profile))["records"]]
    assert waiting == ([old, new] if others else [new])


def test_a_source_that_went_back_is_not_marked_again(profile):
    old = _take(profile, _message("m1", "Price is 10"))["records"][0]["id"]
    new = _message("m1", "Price is 12", edited_at=LATER)
    _take(profile, new)
    _take(profile, _message("m1", "Price is 10", edited_at="2031-03-06T10:00:00Z"))
    _take(profile, {**new, "edited_at": "2031-03-07T10:00:00Z"})
    held = read_record(old, store=folder_store(profile.parent / "raw"))
    before = len(held["history"])
    _take(profile, {**new, "edited_at": "2031-03-07T10:00:00Z"})
    held = read_record(old, store=folder_store(profile.parent / "raw"))
    assert len(held["history"]) == before


def test_a_refusal_that_nobody_could_hear_of_is_not_settled(profile, tmp_path):
    (tmp_path / "state" / "demo" / "events.jsonl").mkdir(parents=True)
    small, large = _message("m1", "short"), _message("m2", "z" * 2000)
    assert _take(profile, small)["ok"]  # it is filed: the log never costs the work
    done = _take(profile, small, large)
    assert not done["ok"] and done["error_kind"] == "refused_unlogged"
    assert "not noted in the event log" in done["text"] and "refused: " in done["text"]


def test_an_older_text_delivered_again_does_not_settle_a_refusal(profile):
    _take(profile, _message("m1", "short"))
    _take(profile, _message("m1", "long " * 400, edited_at=LATER))
    _take(profile, _message("m1", "short"))
    assert "1 item(s) refused" in tools.pending(str(profile))["summary"]
    _take(profile, _message("m1", "shorter", edited_at="2031-03-06T10:00:00Z"))  # but a new one does
    assert "refused" not in tools.pending(str(profile))["summary"]


def test_filing_goes_on_without_a_state_folder(profile, tmp_path):
    (tmp_path / "state").write_text("a file, so no folder can be made here")
    with state.one_at_a_time(tmp_path / "raw"):
        pass
    assert _take(profile, _message("m1", "short"))["records"]


def test_one_place_has_one_lock_however_it_is_named(profile, tmp_path):
    (tmp_path / "raw").mkdir()
    os.makedirs(tmp_path / "other")
    for place in (tmp_path / "raw", tmp_path / "other" / ".." / "raw"):
        with state.one_at_a_time(place):
            pass
    assert len(list((tmp_path / "state" / "locks").iterdir())) == 1
