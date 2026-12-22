# SPDX-License-Identifier: MIT
"""The door: the caps of a profile, and the log of what came in."""

import json
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ingest import __main__ as cli
from ingest import guard, record, tools
from ingest.intake import JsonLines, Limits, event, usage

PROFILE = """
name = "demo"
[raw]
path = "comms"
{limits}
"""


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    _set_limits(tmp_path, "")
    return tmp_path


def _set_limits(hub, text):
    (hub / "demo.toml").write_text(PROFILE.format(limits=text), encoding="utf-8")


def _document(hub, size, name="menu.txt"):
    path = hub / name
    path.write_text("x" * size, encoding="utf-8")
    return str(path)


def _message(mid, text, handle="ada"):
    return {
        "id": mid,
        "conversation": {"ref": "fake:example/demo"},
        "author": {"handle": handle},
        "sent_at": "2031-03-04T09:30:00Z",
        "text": text,
    }


def _take(*messages, **kw):
    return tools.take("demo", payload=json.dumps({"messages": messages}), **kw)


def _log(hub):
    return list(JsonLines(hub / "state" / "demo" / "events.jsonl"))


def _filed(hub):
    comms = hub / "comms"
    return sorted(p.name for p in comms.iterdir() if p.is_dir()) if comms.exists() else []


# ------------------------------------------------------------------------- the caps


def test_an_item_at_its_cap_is_filed_and_one_byte_more_is_not(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 100")
    assert tools.file(_document(hub, 100), "demo")["ok"]
    before = _filed(hub)
    refused = tools.file(_document(hub, 101, "film.txt"), "demo", who="bob")
    assert not refused["ok"] and refused["error_kind"] == "too_large"
    assert "101 bytes is over the cap of 100 bytes" in refused["summary"]
    assert _filed(hub) == before
    assert _log(hub)[-1] | {"at": ""} == {
        "at": "",
        "event": "refused",
        "who": "bob",
        "source": "file:film.txt",
        "bytes": 101,
        "why": "101 bytes is over the cap of 100 bytes an item ([limits] item_bytes)",
    }


def test_a_file_over_the_cap_is_not_even_read(hub, monkeypatch):
    _set_limits(hub, "[limits]\nitem_bytes = 5")
    path = _document(hub, 9)
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("read"))
    assert tools.file(path, "demo")["error_kind"] == "too_large"


def test_the_files_of_a_folder_weigh_together(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 100")
    folder = hub / "visit"
    folder.mkdir()
    for name in ("a.txt", "b.txt"):
        (folder / name).write_text("x" * 60, encoding="utf-8")
    assert tools.file(str(folder), "demo")["error_kind"] == "too_large"


def test_one_message_too_big_does_not_keep_the_others_out(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 2000")
    done = _take(_message("m1", "The oven arrives."), _message("m2", "x" * 3000, "bob"), _message("m3", "Noon."))
    assert done["ok"] and len(done["records"]) == 2 and "1 refused" in done["summary"]
    [refused] = done["refused"]
    assert refused["source"] == "fake:example/demo#m2" and "refused: fake:example/demo#m2" in done["text"]
    assert [e["event"] for e in _log(hub)] == ["received", "refused", "received"]


@pytest.mark.parametrize(
    "limits, said",
    [
        ("[limits]\nitem_byte = 5", "has no 'item_byte'"),
        ('[limits]\nitem_bytes = "5 MB"', "whole number"),
        ("[limits]\nitem_bytes = true", "whole number"),
        ("[limits]\nitem_bytes = -1", "whole number"),
        ("[limits]\nitem_bytes = 1.5", "whole number"),
    ],
)
def test_a_cap_that_is_not_understood_stops_the_filing(hub, limits, said):
    _set_limits(hub, limits)
    done = tools.file(_document(hub, 3), "demo")
    assert not done["ok"] and said in done["summary"] and _filed(hub) == []


def test_without_a_table_there_is_no_cap(hub):
    assert tools.load_profile("demo").limits == Limits()
    assert "cap" not in tools.show("demo")["text"]
    _set_limits(hub, "[limits]\nitem_bytes = 1_000")
    assert "cap: 1,000 bytes an item" in tools.show("demo")["text"]
    assert tools.show("demo")["limits"] == {"item_bytes": 1000}


# ------------------------------------------------------------------------- the log


def test_what_happens_to_an_item_is_noted_without_what_it_says(hub):
    rid = _take(_message("m1", "The secret recipe."))["records"][0]["id"]
    _take(_message("m1", "The secret recipe."))
    for state in ("partial", "integrated", "integrated"):
        tools.status(rid, state, "demo")
    log = _log(hub)
    assert [(e["event"], e["who"], e["record"]) for e in log] == [
        ("received", "ada", rid),
        ("duplicate", "ada", rid),
        ("integrated", "ada", rid),
    ]
    assert log[0]["bytes"] > 0 and log[0]["source"] == "fake:example/demo#m1"
    assert set().union(*log) == {"at", "event", "who", "source", "bytes", "record"}


def test_the_same_bytes_from_elsewhere_are_a_duplicate(hub):
    rid = tools.file(_document(hub, 5), "demo", who="ada")["records"][0]["id"]
    tools.file(_document(hub, 5), "demo", source="upload:2", who="bob")
    said = [(e["event"], e["who"], e["record"]) for e in _log(hub)]
    assert said == [("received", "ada", rid), ("duplicate", "bob", rid)]


def test_who_sent_it_is_the_callers_word_then_the_authors(hub):
    tools.file(_document(hub, 5), "demo", authors="ada, eve")
    rid = tools.file(_document(hub, 6), "demo", authors="ada", who="user-7")["records"][0]["id"]
    tools.file(_document(hub, 7), "demo")
    tools.status(rid, "integrated", "demo")
    assert [e.get("who") for e in _log(hub)] == ["ada, eve", "user-7", None, "user-7"]


def test_what_could_not_be_filed_is_noted(hub, monkeypatch):
    def broken(*a, **kw):
        raise OSError("disk full at /somewhere")

    def unsafe(profile):
        raise guard.UnsafePlace("public")

    monkeypatch.setattr(record, "file_item", broken)
    with pytest.raises(OSError):
        tools.file(_document(hub, 5), "demo")
    monkeypatch.setattr(tools, "_guard_place", unsafe)
    assert not _take(_message("m1", "a"), _message("m2", "b"))["ok"]
    assert {e["event"] for e in _log(hub)} == {"failed"}
    assert [e["why"] for e in _log(hub)] == ["OSError", "unsafe_place", "unsafe_place"]


def test_a_log_that_cannot_be_written_costs_nothing(hub):
    (hub / "state" / "demo" / "events.jsonl").mkdir(parents=True)  # a folder where the log goes
    done = tools.file(_document(hub, 5), "demo")
    assert done["ok"] and "not noted in the event log" in done["text"] and len(_filed(hub)) == 1
    marked = tools.status(done["records"][0]["id"], "integrated", "demo")
    assert marked["ok"] and "not noted in the event log" in marked["text"]
    assert tools.usage("demo")["error_kind"] == "unreadable"


def test_a_line_cut_short_costs_only_itself(tmp_path):
    log = JsonLines(tmp_path / "log" / "events.jsonl")
    assert list(log) == []
    log.append(event("received", who="ada\ud800"))  # a name that is not text is kept too
    with log.path.open("ab") as f:
        f.write(b'{"event": "rece')
    log.append(event("refused"))
    assert [e["event"] for e in log] == ["received", "refused"]


@pytest.mark.skipif(sys.platform == "win32", reason="no such permissions there")
def test_the_log_is_its_owners(tmp_path):
    log = JsonLines(tmp_path / "events.jsonl")
    log.append(event("received"))
    assert stat.S_IMODE(os.stat(log.path).st_mode) == 0o600


def test_events_written_at_once_are_all_kept(tmp_path):
    path = tmp_path / "events.jsonl"
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: JsonLines(path).append(event("received", record=str(n))), range(400)))
    assert sorted(int(e["record"]) for e in JsonLines(path)) == list(range(400))


# ------------------------------------------------------------------------- the counts


def test_usage_counts_by_who_and_since():
    log = [
        event("received", who="ada", bytes=10, now="2031-03-04T09:00:00Z"),
        event("duplicate", who="ada", bytes=10, now="2031-03-05T09:00:00Z"),
        event("received", who="bob", bytes=5, now="2031-03-06T09:00:00Z"),
        event("refused", bytes=99, now="2031-03-06T10:00:00Z"),
    ]
    assert usage(log) == {
        "total": {"received": 2, "duplicate": 1, "refused": 1, "bytes": 15},
        "by_who": {
            "": {"refused": 1},
            "ada": {"received": 1, "duplicate": 1, "bytes": 10},
            "bob": {"received": 1, "bytes": 5},
        },
    }
    assert usage(log, since="2031-03-06")["total"] == {"received": 1, "refused": 1, "bytes": 5}
    assert usage(log, since="2031-03-06T10:00:00Z")["total"] == {"refused": 1}


def test_usage_on_the_command_line(hub, capsys):
    tools.file(_document(hub, 5), "demo", who="ada")
    with pytest.raises(SystemExit) as done:
        cli.main(["usage", "demo"])
    assert not done.value.code
    assert capsys.readouterr().out.splitlines() == ["demo: 1 received, 5 bytes", "ada: 1 received, 5 bytes"]
    assert tools.usage("demo", since="2999-01-01")["summary"] == "demo: nothing came in since 2999-01-01"
