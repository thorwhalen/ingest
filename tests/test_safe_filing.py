# SPDX-License-Identifier: MIT
"""Nothing filed is lost: two runs at once, a run cut short, a store with records that cannot be read."""

import json
import os
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path

import pytest
import yaml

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


class _Killed(BaseException):
    """A run that dies: nothing of ours may catch it."""


def _every_way_to_stop(tmp_path, monkeypatch, steps):
    """Run ``steps(profile)`` once for each write in it, dying in the middle of that write."""
    from dol import atomic

    n_writes = [0]
    real = atomic.os.replace
    deadline = [None]

    def replace(*args, **kwargs):
        n_writes[0] += 1
        if n_writes[0] == deadline[0]:
            raise _Killed  # the new bytes are in a temporary file, the old ones in place
        return real(*args, **kwargs)

    real_part = record._write_part

    def write_part(record_id, name, data, *, store):
        n_writes[0] += 1
        if n_writes[0] == deadline[0]:
            real_part(record_id, name, data[: len(data) // 2], store=store)
            raise _Killed
        real_part(record_id, name, data, store=store)

    monkeypatch.setattr(atomic.os, "replace", replace)
    monkeypatch.setattr(record, "_write_part", write_part)
    for at in range(1, 200):
        folder = tmp_path / f"stop{at}"
        folder.mkdir()
        monkeypatch.setenv("INGEST_DATA_DIR", str(folder / "state"))
        path = folder / "demo.toml"
        path.write_text('name = "demo"\n[raw]\npath = "raw"\ncommit = false\n')
        n_writes[0], deadline[0] = 0, at
        try:
            steps(path)
        except _Killed:
            deadline[0] = None
            yield path
        else:
            return


def _say(profile, text, day, source="doc:1"):
    """File ``text`` as what ``source`` says on a day of March 2031; the id of its record."""
    page = profile.parent / "prices.md"
    page.write_text(text)
    done = tools.file(str(page), str(profile), source=source, sent=f"2031-03-{day}")
    return done["records"][0]["id"]


def _state(profile):
    """What a person sees of the records, whatever their ids: which wait, and what each one holds."""
    store = folder_store(profile.parent / "raw")
    waiting = {r["id"] for r in tools.pending(str(profile))["records"]}
    return sorted(
        (_text_of(store, r), r["id"] in waiting, bool(r.get("superseded_by")))
        for r in iter_records(store=store)
    )


def _text_of(store, r):
    return store[f"{r['id']}/{r['files'][0]['name']}"].decode()


@pytest.mark.parametrize("days", [[4], [4, 5], [4, 5, 6], [4, 5, 4]], ids=str)
def test_a_run_killed_at_any_write_is_finished_by_the_same_item(tmp_path, monkeypatch, days):
    """The last of the items is sent again; for ``4, 5, 4`` the source goes back to its first text."""

    def steps(profile):
        for turn, day in enumerate(days):
            _say(profile, f"Price is {day}", 10 + turn)

    whole = tmp_path / "whole"
    whole.mkdir()
    (whole / "demo.toml").write_text('name = "demo"\n[raw]\npath = "raw"\ncommit = false\n')
    steps(whole / "demo.toml")
    n = 0
    for n, stopped in enumerate(_every_way_to_stop(tmp_path, monkeypatch, steps), 1):
        steps(stopped)  # what the sender did not see settled comes again
        assert _state(stopped) == _state(whole / "demo.toml"), n
        checked = tools.verify(str(stopped))
        assert checked["ok"], checked["text"]
        assert not list((stopped.parent / "raw").rglob(".ingest-filing"))
    assert n >= 3 * len(days)  # the mark, the file, the record


def test_what_a_source_says_again_waits_after_a_going_back_that_was_cut_short(profile, monkeypatch):
    _say(profile, "Price is 10", 10)
    held = _say(profile, "Price is 12", 11)
    with monkeypatch.context() as m:
        m.setattr(record, "_reopened", lambda *a: (_ for _ in ()).throw(_Killed()))
        with pytest.raises(_Killed):
            _say(profile, "Price is 10", 12)
    assert tools.pending(str(profile))["records"] == []  # each says that the other replaced it
    _say(profile, "Price is 12", 13)
    assert [r["id"] for r in tools.pending(str(profile))["records"]] == [held]


def test_an_older_change_cut_short_is_finished_though_another_came_since(profile, monkeypatch):
    versions = [_message("m1", f"Price is {n}", edited_at=f"2031-03-{n}T10:00:00Z") for n in (10, 11, 12)]
    _take(profile, versions[0])
    with monkeypatch.context() as m:
        m.setattr(record, "_supersede", lambda *a, **k: (_ for _ in ()).throw(_Killed()))
        with pytest.raises(_Killed):
            _take(profile, versions[1])
    last = _take(profile, versions[2])["records"][0]["id"]
    _take(profile, versions[1])
    assert [r["id"] for r in tools.pending(str(profile))["records"]] == [last]


def test_a_failed_write_deletes_nothing(profile, monkeypatch):
    """Not even files with the same bytes, of a record whose ``record.yaml`` was lost."""
    raw = profile.parent / "raw"
    first = _take(profile, _message("m1", "Menu notes\nfirst"))["records"][0]["id"]
    (raw / first / "record.yaml").unlink()

    def full(record):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as m:
        m.setattr(record, "_dump", full)
        with pytest.raises(OSError, match="No space"):
            _take(profile, _message("m1", "Menu notes\nfirst"))
    assert [f.name for f in sorted((raw / first).iterdir())] == ["message.json", "message.md"]
    checked = tools.verify(str(profile))
    assert not checked["ok"] and set(checked["damaged"]) == {first, f"{first}-2"}
    done = _take(profile, _message("m1", "Menu notes\nfirst"))
    assert done["records"][0]["id"] == f"{first}-2"  # what the failed run began
    assert set(tools.verify(str(profile))["damaged"]) == {first}


@pytest.mark.parametrize("text", ["", "a: [unclosed", "- a list", b"\xff\xfe\x00"])
def test_verify_names_a_record_that_cannot_be_read(profile, text):
    filed = _take(profile, _message("m1", "short"))["records"][0]["id"]
    path = profile.parent / "raw" / filed / "record.yaml"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    for theirs in ("my notes", "my__notes", "__pycache__", "__MACOSX"):
        (profile.parent / "raw" / theirs).mkdir()
        (profile.parent / "raw" / theirs / "a.md").write_text("not a record")
    checked = tools.verify(str(profile))
    assert not checked["ok"] and checked["error_kind"] == "damaged"
    assert list(checked["damaged"]) == [filed]
    assert tools.pending(str(profile))["records"] == []


def test_a_store_that_names_records_otherwise_is_asked_itself(tmp_path):
    from dol import wrap_kvs

    inner = folder_store(tmp_path)
    store = wrap_kvs(inner, key_encoder=lambda k: f"mine/{k}", key_decoder=lambda k: k.removeprefix("mine/"))
    item = Item(source="a:1", kind="document", title="Menu", parts={"a.md": "one"}, sent="2031-03-04")
    store["20310304__menu/record.yaml"] = b"a: [unclosed"
    assert file_item(item, store=store).id == "20310304__menu-2"
    assert store["20310304__menu/record.yaml"] == b"a: [unclosed"


@pytest.mark.parametrize("name", ["../x/a.md", "/a.md", "a//b.md", "sub/record.yaml", ".ingest-filing"])
def test_a_part_cannot_leave_its_folder_or_pass_for_a_record(name):
    item = Item(source="a:1", kind="document", title="Menu", parts={name: "one"}, sent="2031-03-04")
    store = {}
    with pytest.raises(ValueError, match="may not carry"):
        file_item(item, store=store)
    assert not store


def test_a_date_written_otherwise_makes_a_plain_id(profile, tmp_path):
    (tmp_path / "a.md").write_text("x")
    done = tools.file(str(tmp_path / "a.md"), str(profile), sent="03/04/2031")
    assert done["records"][0]["id"] == "03042031__a"


def test_what_stays_out_of_git_is_said_before_it_is_there(tmp_path):
    seen = []

    class Store(dict):
        def __setitem__(self, key, value):
            seen.append(key.split("/")[1])
            super().__setitem__(key, value)

    item = Item(source="a:1", kind="document", title="Menu", parts={"a.md": "one"}, sent="2031-03-04")
    file_item(item, store=Store(), beside={".gitignore": b"a.md\n"})
    assert seen == [".ingest-filing", ".gitignore", "a.md", "record.yaml"]
    item = Item(source="a:2", kind="document", title="Menu", parts={".gitignore": "x"}, sent="2031-03-04")
    with pytest.raises(ValueError, match="of its own"):
        file_item(item, store={}, beside={".gitignore": b"a.md\n"})


VERBS = {
    "take": lambda p, rid, key: _take(p, _message("m7", "another")),
    "file": lambda p, rid, key: tools.file(str(p), str(p)),
    "index": lambda p, rid, key: tools.index(str(p)),
    "status": lambda p, rid, key: tools.status(rid, "partial", str(p)),
    "verify": lambda p, rid, key: tools.verify(str(p)),
    "edit": lambda p, rid, key: tools.edit(rid, "a name taken out", str(p)),
    "gate": lambda p, rid, key: tools.gate("[]", str(p)),
    "asks": lambda p, rid, key: tools.asks(str(p)),
    "answer": lambda p, rid, key: tools.answer(key, "no", str(p)),
}


@pytest.mark.parametrize("verb", VERBS)
def test_each_verb_that_writes_waits_for_the_one_at_work(profile, verb):
    rid = _take(profile, _message("m1", "short"))["records"][0]["id"]
    proposal = {"verb": "contradicts", "target": "d.md", "summary": "x", "target_kind": "decision"}
    gated = tools.gate(json.dumps([proposal]), str(profile))
    [key] = tools.asks(str(profile))["asks"]
    assert gated["ok"]
    done = []
    other = threading.Thread(target=lambda: done.append(VERBS[verb](profile, rid, key)))
    with state.one_at_a_time(profile.parent / "raw"):
        other.start()
        other.join(0.3)
        assert not done and other.is_alive()
    other.join(20)
    assert done and done[0]["ok"], done


def test_a_change_of_the_asks_waits_for_the_one_at_work(tmp_path):
    from dol import FileLock

    asks = state.JsonFile(tmp_path / "asks.json")
    other = threading.Thread(target=asks.__setitem__, args=("a", 1))
    with FileLock(tmp_path / "asks.json"):
        other.start()
        other.join(0.3)
        assert other.is_alive() and not (tmp_path / "asks.json").exists()
    other.join(20)
    assert dict(state.JsonFile(tmp_path / "asks.json")) == {"a": 1}


def test_the_same_bytes_from_another_place_settle_a_refusal(profile, tmp_path):
    page = tmp_path / "long.md"
    page.write_text("long " * 400)

    def file(source):
        return tools.file(str(page), str(profile), source=source, authors="ada")

    log = tools._events(tools.load_profile(str(profile)))
    assert not file("drive:1")["ok"]
    profile.write_text(profile.read_text().replace("900", "9000"))
    file("drive:2")
    assert len(tools.usage(str(profile))["refused"]) == 1
    file("drive:1")  # held already, from drive:2
    assert [e["event"] for e in log][-1] == "duplicate"
    assert tools.usage(str(profile))["refused"] == []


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


def test_a_part_kept_out_of_git_is_never_under_another_name(tmp_path, monkeypatch):
    """A run that is killed leaves no copy of it that the record's ``.gitignore`` does not name."""
    from dol import atomic

    moved = []
    real = atomic.os.replace
    monkeypatch.setattr(atomic.os, "replace", lambda a, b, **k: (moved.append(str(b)), real(a, b, **k)))
    item = Item(source="a:1", kind="document", title="Menu", parts={"sub/a.md": "one"}, sent="2031-03-04")
    file_item(item, store=folder_store(tmp_path), beside={".gitignore": b"/sub/a.md\n"})
    assert (tmp_path / "20310304__menu" / "sub" / "a.md").read_text() == "one"
    assert {Path(m).name for m in moved} == {".ingest-filing", "record.yaml"}


def test_a_store_that_does_not_delete_files_all_the_same():
    class Kept(dict):
        def __delitem__(self, key):
            raise PermissionError("kept")

        pop = None

    item = Item(source="a:1", kind="document", title="Menu", parts={"a.md": "one"}, sent="2031-03-04")
    store = Kept()
    assert file_item(item, store=store).created
    assert file_item(item, store=store).created is False


def test_a_mark_that_goes_while_it_is_read_is_no_error(tmp_path, monkeypatch):
    store = folder_store(tmp_path)
    (tmp_path / "20310304__menu").mkdir()
    (tmp_path / "20310304__menu" / ".ingest-filing").write_bytes(b"x")

    def gone(self):
        raise FileNotFoundError(self)

    monkeypatch.setattr(Path, "read_bytes", gone)
    assert record._claim("20310304__menu", "x", store=store) is False


@pytest.fixture
def send(profile, tmp_path):
    """Send ``text`` as what ``source`` says, dated a day of March 2031 (``None``: undated)."""

    def send(text, day, source="doc:1", year=2031):
        page = tmp_path / "prices.csv"
        page.write_text(text)
        sent = f"{year}-03-{day:02}" if day else ""
        done = tools.file(str(page), str(profile), source=source, sent=sent)
        return done["records"][0]["id"] if done["ok"] else None, done

    return send


def _waiting(profile):
    return [r["id"] for r in tools.pending(str(profile))["records"]]


def test_an_older_version_that_comes_late_does_not_take_over(profile, send):
    new, _ = send("rye,5", 7)
    old, done = send("rye,4", 1)
    assert _waiting(profile) == [new] and old != new
    assert f"older version: {profile.parent / 'raw' / old} (dated before {new}, which stands)" in done["text"]
    held = read_record(old, store=folder_store(profile.parent / "raw"))
    assert held["superseded_by"] == held["older_than"] == new and held["supersedes"] is None
    between, _ = send("rye,4.5", 3)  # nor do the next ones, of whatever age
    assert _waiting(profile) == [new]
    assert send("rye,4", 1)[1]["records"][0]["_created"] is False
    newest, _ = send("rye,6", 9)  # and what comes after replaces the one that stood
    assert _waiting(profile) == [newest]
    assert read_record(new, store=folder_store(profile.parent / "raw"))["superseded_by"] == newest


def test_a_source_can_go_back_to_a_version_that_came_late(profile, send):
    new, _ = send("rye,5", 7)
    old, _ = send("rye,4", 1)
    assert send("rye,4", 9)[0] == old
    assert _waiting(profile) == [old]
    assert send("rye,5", 11)[0] == new
    assert _waiting(profile) == [new]


@pytest.mark.parametrize("first, second", [(None, 1), (7, None), (7, 7), (None, None)])
def test_when_the_dates_cannot_tell_the_last_to_come_stands(profile, send, first, second):
    send("rye,5", first)
    last, done = send("rye,4", second)
    assert _waiting(profile) == [last] and done["records"][0]["_older_than"] is None


def test_the_first_words_of_a_second_source_sent_again_change_nothing(profile, send):
    first, _ = send("rye,4", 1)
    assert send("rye,4", 2, "mail:9")[0] == first
    moved, _ = send("rye,5", 7, "mail:9")
    folders = sorted(f.name for f in (profile.parent / "raw").iterdir())
    again, done = send("rye,4", 2, "mail:9")
    assert again == first and done["text"].startswith("received again:") and "decisions" not in done
    assert _waiting(profile) == [first, moved]
    assert sorted(f.name for f in (profile.parent / "raw").iterdir()) == folders


def test_an_older_version_that_another_source_sends_too_waits(profile, send):
    new, _ = send("rye,5", 7)
    old, _ = send("rye,4", 1)
    assert send("rye,4", 8, "mail:9")[0] == old
    assert _waiting(profile) == [old, new]


def test_an_older_version_that_comes_late_does_not_settle_a_refusal(profile, send):
    send("rye,5", 7)
    assert send("rye,6 " * 400, 9)[1]["error_kind"] == "too_large"
    for text, day in [("rye,4", 1), ("rye,5.5", 8)]:  # the second is what stands for now
        assert "not noted" not in send(text, day)[1]["text"]
        assert len(tools.usage(str(profile))["refused"]) == 1
    send("rye,7", 11)
    use = tools.usage(str(profile))
    assert use["refused"] == [] and use["total"]["received"] == 4


def test_a_run_killed_at_any_write_leaves_the_newer_text_standing(tmp_path, monkeypatch):
    def steps(profile):
        for text, day in [("Price is 5", 17), ("Price is 4", 11), ("Price is 6", 19), ("Price is 4.5", 13)]:
            _say(profile, text, day)

    n = 0
    for n, stopped in enumerate(_every_way_to_stop(tmp_path, monkeypatch, steps), 1):
        steps(stopped)
        assert [t for t, waits, _ in _state(stopped) if waits] == ["Price is 6"], n
        assert tools.verify(str(stopped))["ok"]
    assert n >= 13


def test_a_first_version_that_comes_after_a_refused_one_does_not_settle_it(profile, send):
    send("rye,6 " * 400, 9)
    send("rye,4", 1)
    assert len(tools.usage(str(profile))["refused"]) == 1


def test_an_undated_text_does_not_let_an_older_one_take_over(profile, send):
    send("rye,5", 7)
    undated, _ = send("rye,6", None)
    _, done = send("rye,4", 1)
    assert _waiting(profile) == [undated] and done["records"][0]["_older_than"] == undated


def test_the_words_of_a_second_source_are_filed_again_when_the_copy_is_gone(profile, send):
    first, _ = send("rye,4", 1)
    send("rye,4", 2, "mail:9")
    send("rye,5", 7, "mail:9")
    (profile.parent / "raw" / first / "prices.csv").unlink()
    again, done = send("rye,4", 2, "mail:9")
    assert again != first and done["records"][0]["_created"]
    assert (profile.parent / "raw" / again / "prices.csv").read_text() == "rye,4"


def test_what_a_second_source_sends_again_leaves_the_guard_of_the_first(profile, monkeypatch, tmp_path):
    """The names that stay out of git are those of the record, not of what came again."""
    monkeypatch.setattr(tools.guard, "check_commit_place", lambda place: "PRIVATE")
    profile.write_text(
        profile.read_text().replace("commit = false", 'commit = true\nnever_commit = ["*.csv"]')
    )

    def file(name, text, source, day):
        (tmp_path / name).write_text(text)
        done = tools.file(str(tmp_path / name), str(profile), source=source, sent=f"2031-03-{day:02}")
        return done["records"][0]["id"]

    first = file("one.csv", "rye,4", "doc:1", 1)
    file("two.csv", "rye,4", "mail:9", 2)
    file("two.csv", "rye,5", "mail:9", 7)
    assert file("two.csv", "rye,4", "mail:9", 2) == first
    assert (profile.parent / "raw" / first / ".gitignore").read_text() == "/one.csv\n"


def test_an_older_version_sent_twice_asks_nothing(profile, send):
    send("rye,5", 7)
    undated, _ = send("rye,6", None)
    send("rye,4", 1)
    _, done = send("rye,4", 1)
    assert "decisions" not in done and _waiting(profile) == [undated]


def test_a_yes_to_going_back_keeps_a_date_to_compare_with(profile, send):
    back, _ = send("rye,5", 7, year=2021)
    send("rye,6", None)
    send("rye,5", 7, year=2021)  # an old payload, or the source going back
    [key] = tools.asks(str(profile))["asks"]
    assert tools.answer(key, "yes", str(profile))["ok"] and _waiting(profile) == [back]
    _, done = send("rye,4", 1, year=2021)
    assert _waiting(profile) == [back] and done["records"][0]["_older_than"] == back


def test_the_refused_text_with_its_date_corrected_settles_the_refusal(profile, send):
    long = "rye,6 " * 400
    send(long, 9)
    profile.write_text(profile.read_text().replace("900", "9000"))
    send(long, 8)
    assert tools.usage(str(profile))["refused"] == []


def test_a_record_of_another_schema_does_not_stop_the_count(profile, send):
    profile.write_text(profile.read_text().replace("[raw]", '[raw]\nalso_read_schemas = ["old/1"]'))
    send("rye,5", 7)
    old = profile.parent / "raw" / "20300101__old"
    old.mkdir()
    (old / "record.yaml").write_text("schema: old/1\nid: 20300101__old\ntitle: x\nnative: telegram\n")
    send("rye,6 " * 400, 9)
    send("rye,5.5", 8)
    assert tools.pending(str(profile))["ok"] and len(tools.usage(str(profile))["refused"]) == 1
    assert record.date_of("20300101__old", store=folder_store(profile.parent / "raw")) == ""


def test_an_older_version_does_not_take_over_what_another_source_said_too(profile, send):
    """What a source said last may be no more than a line in the record of another one."""
    both, _ = send("rye,5", 5)
    assert send("rye,5", 7, "mail:9")[0] == both
    old, done = send("rye,4", 1, "mail:9")
    assert _waiting(profile) == [both] and done["records"][0]["_older_than"] == both
    send("rye,4.5", 3, "mail:9")  # nor the next one
    assert send("rye,5", 7, "mail:9")[0] == both and _waiting(profile) == [both]
    assert send("rye,4", 9, "mail:9")[0] == old  # but going back does
    assert _waiting(profile) == [old, both]  # and the first source still says the other
    newest, _ = send("rye,6", 11, "mail:9")
    assert _waiting(profile) == [both, newest]


def test_the_last_time_a_second_source_said_it_counts(profile, send):
    both, _ = send("rye,5", 5)
    send("rye,5", 7, "mail:9")
    send("rye,5", 12, "mail:9")
    _, done = send("rye,4", 9, "mail:9")
    assert _waiting(profile) == [both] and done["records"][0]["_older_than"] == both


def test_an_old_copy_from_a_second_source_does_not_bring_a_record_back(profile, send):
    old, _ = send("rye,4", 1)
    new, _ = send("rye,5", 5)
    send("rye,5", 7, "mail:9")
    assert send("rye,4", 2, "mail:9")[0] == old  # both had moved on by then
    assert _waiting(profile) == [new]


def test_pending_names_a_date_that_cannot_be_right(profile, send):
    wrong, _ = send("rye,5", 5, year=2301)
    assert "to check" not in tools.pending(str(profile))["summary"]
    late, _ = send("rye,6", 9, year=2021)
    said = tools.pending(str(profile))
    assert "1 date(s) to check" in said["summary"] and f"taken for older: {late}" in said["text"]
    tools.status(late, "integrated", str(profile))
    assert "to check" not in tools.pending(str(profile))["summary"]
    send("rye,7", 9, year=2021)
    assert _waiting(profile) == [wrong] and "to check" in tools.pending(str(profile))["summary"]


def test_a_right_date_is_not_to_check(profile, send):
    send("rye,5", 5, year=2021)
    send("rye,4", 1, year=2021)
    assert "to check" not in tools.pending(str(profile))["summary"]


def test_a_text_repeated_without_a_date_is_not_put_back_by_an_older_one(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 3, year=2021)
    send("rye,5", None)
    _, done = send("rye,4", 5, year=2021)  # before the repeat or after what it repeats: who knows
    assert _waiting(profile) == [new] and len(done["decisions"]) == 1
    [key] = tools.asks(str(profile))["asks"]
    assert tools.answer(key, "yes", str(profile))["ok"] and _waiting(profile) == [old]


def test_an_undated_text_repeated_changes_nothing(profile, send):
    only, _ = send("rye,5", None)
    path = profile.parent / "raw" / only / "record.yaml"
    before = path.read_bytes()
    send("rye,5", None)
    assert path.read_bytes() == before


def test_a_latest_record_deleted_by_hand_leaves_the_one_before_it_waiting(profile, send, tmp_path):
    old, _ = send("rye,4", 1)
    new, _ = send("rye,5", 3)
    (profile.parent / "raw" / new).rename(tmp_path / "gone")
    send("rye,4", 1)
    assert _waiting(profile) == [old]


def test_a_second_source_that_goes_back_to_an_old_copy_brings_it_back(profile, send):
    old, _ = send("rye,4", 1)
    new, _ = send("rye,5", 5)
    send("rye,5", 7, "mail:9")
    send("rye,4", 2, "mail:9")  # late
    assert _waiting(profile) == [new]
    assert send("rye,4", 9, "mail:9")[0] == old and _waiting(profile) == [old, new]


def test_a_second_source_that_goes_back_to_what_was_integrated_is_a_question(profile, send):
    old, _ = send("rye,4", 1)
    tools.status(old, "integrated", str(profile))
    send("rye,5", 5)
    send("rye,5", 7, "mail:9")
    assert not send("rye,4", 2, "mail:9")[1].get("decisions")
    assert len(send("rye,4", 9, "mail:9")[1]["decisions"]) == 1
    send("rye,4", 10, "mail:9")  # it says so already
    assert len(tools.asks(str(profile))["asks"]) == 1


def test_a_source_is_compared_with_its_own_dates_in_a_record_of_another(profile, send):
    both, _ = send("rye,5", 12)
    send("rye,5", 5, "mail:9")
    late, _ = send("rye,6", 3, "mail:9")
    assert _waiting(profile) == [both]
    assert send("rye,6", 9, "mail:9")[0] == late and _waiting(profile) == [late, both]
    assert "superseded_by" not in read_record(both, store=folder_store(profile.parent / "raw"))


def test_a_yes_keeps_the_date_of_what_was_asked_about(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 3, year=2021)
    send("rye,5", None)
    send("rye,4", 8, year=2021)
    [key] = tools.asks(str(profile))["asks"]
    assert tools.answer(key, "yes", str(profile))["ok"] and _waiting(profile) == [old]
    send("rye,5", 6, year=2021)
    assert _waiting(profile) == [old]


def test_a_yes_uses_the_date_of_the_sources_own_line(profile, send):
    both, _ = send("rye,5", 12, year=2021)
    send("rye,5", 5, "mail:9", year=2021)
    late, _ = send("rye,6", 3, "mail:9", year=2021)
    send("rye,6", None, "mail:9")
    [key] = tools.asks(str(profile))["asks"]
    assert tools.answer(key, "yes", str(profile))["ok"]
    newest, _ = send("rye,7", 9, "mail:9", year=2021)
    assert _waiting(profile) == [newest, both]


def test_a_date_given_later_to_an_undated_text_counts(profile, send):
    stands, _ = send("rye,5", None)
    send("rye,5", 16, year=2021)
    send("rye,4", 4, year=2021)
    assert _waiting(profile) == [stands]



def test_a_dated_repeat_counts_after_an_undated_one(profile, send):
    stands, _ = send("rye,4", 3, year=2021)
    send("rye,4", None)
    send("rye,4", 7, year=2021)
    send("rye,5", 5, year=2021)
    assert _waiting(profile) == [stands]


def test_a_wrong_date_in_the_line_of_a_second_source_is_to_check(profile, send):
    both, _ = send("rye,5", 1, year=2021)
    send("rye,5", 3, "mail:9", year=2301)
    late, _ = send("rye,6", 5, "mail:9", year=2021)
    said = tools.pending(str(profile))["text"]
    assert f"{both} has a date after the day it came" in said and f"{late}. Correct that date" in said


def test_a_wrong_date_is_to_check_while_an_undated_change_stands(profile, send):
    wrong, _ = send("rye,4", 3, year=2301)
    send("rye,5", None)
    assert "to check" not in tools.pending(str(profile))["summary"]
    send("rye,6", 9, year=2021)
    assert f"{wrong} has a date after" in tools.pending(str(profile))["text"]
    send("rye,7", None)  # the source has moved on: what was taken for older is older by now
    assert "to check" not in tools.pending(str(profile))["summary"]


def test_a_corrected_date_lets_what_is_filed_again_take_over(profile, send):
    wrong, _ = send("rye,4", 3, year=2301)
    late, _ = send("rye,5", 9, year=2021)
    path = profile.parent / "raw" / wrong / "record.yaml"
    path.write_text(path.read_text().replace("2301-", "2021-"))
    assert send("rye,5", 9, year=2021)[0] == late and _waiting(profile) == [late]


@pytest.mark.parametrize("line", ["- mail:9 sent it too", "- {source: mail:9, key: 1}", "- 3"])
def test_a_line_written_by_hand_stops_no_other_item(profile, send, line):
    first, _ = send("rye,4", 1)
    path = profile.parent / "raw" / first / "record.yaml"
    path.write_text(path.read_text() + f"received_again:\n{line}\n")
    other, _ = send("wheat,4", 2, "mail:9")
    assert _waiting(profile) == [first, other]


def test_a_later_copy_that_is_still_older_than_the_last_does_not_bring_it_back(profile, send):
    send("rye,4", 1)
    new, _ = send("rye,5", 3)
    send("rye,5", 7, "mail:9")
    send("rye,4", 2, "mail:9")
    send("rye,4", 5, "mail:9")
    assert _waiting(profile) == [new]


def test_what_a_second_source_leaves_is_not_marked_when_the_first_still_says_it(profile, send):
    both, _ = send("rye,5", 1)
    tools.status(both, "integrated", str(profile))
    send("rye,5", 5, "mail:9")
    late, _ = send("rye,6", 3, "mail:9")
    send("rye,6", 9, "mail:9")
    assert _waiting(profile) == [late]
    assert "superseded_by" not in read_record(both, store=folder_store(profile.parent / "raw"))


def test_a_second_source_that_repeats_what_it_said_last_asks_nothing(profile, send):
    old, _ = send("rye,4", 1)
    send("rye,5", 3)
    send("rye,4", 9, "mail:9")
    tools.status(old, "integrated", str(profile))
    send("rye,5", 5, "mail:9")  # late: what it said last is the other
    send("rye,4", 10, "mail:9")
    assert tools.asks(str(profile))["asks"] == {}


def test_an_undated_repeat_is_forgotten_when_the_source_has_come_back_since(profile, send):
    first, _ = send("rye,4", 3, year=2021)
    send("rye,4", None)
    other, _ = send("rye,5", 5, year=2021)
    send("rye,4", 9, year=2021)
    assert _waiting(profile) == [first]
    send("rye,5", 12, year=2021)
    assert _waiting(profile) == [other] and tools.asks(str(profile))["asks"] == {}


def test_the_edit_time_of_a_second_sources_copy_counts():
    store = {}

    def file(text, source, sent, **native):
        return file_item(Item(source=source, parts={"a.txt": text}, sent=sent, native=native), store=store)

    both = file("A", "doc:1", "2021-03-01")
    file("A", "mail:9", "2021-03-02", edited="2021-03-09")
    assert file("B", "mail:9", "2021-03-05").older_than == both.id


def _yes(profile):
    for key in list(tools.asks(str(profile))["asks"]):
        assert tools.answer(key, "yes", str(profile))["ok"]


def test_a_second_source_that_goes_back_without_a_date_is_heard(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 5, year=2021)
    send("rye,5", 7, "mail:9", year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    assert _waiting(profile) == [new]
    send("rye,4", None, "mail:9", year=2021)
    assert set(_waiting(profile)) == {old, new}
    lines = read_record(old, store=folder_store(profile.parent / "raw"))["received_again"]
    assert [line["dates"] for line in lines] == [{"sent": "2021-03-07"}]  # after what it said before


def test_a_second_source_that_goes_back_without_a_date_asks_about_what_was_integrated(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    tools.status(old, "integrated", str(profile))
    send("rye,5", 5, year=2021)
    send("rye,5", 7, "mail:9", year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    assert not tools.asks(str(profile))["asks"]
    send("rye,4", None, "mail:9", year=2021)
    assert len(tools.asks(str(profile))["asks"]) == 1


def test_a_wrong_date_is_named_when_what_it_hides_is_in_a_replaced_record(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 3, year=2021)
    send("rye,5", 4, "mail:9", year=2301)
    send("rye,4", 9, "mail:9", year=2021)
    said = tools.pending(str(profile))
    assert f"{new} has a date after the day it came" in said["text"] and old in said["text"]


def test_a_yes_never_lowers_the_date_of_a_text(profile, send):
    first, _ = send("rye,4", 26, year=2021)
    send("rye,5", None, year=2021)
    send("rye,5", 2, year=2021)
    send("rye,4", None, year=2021)
    _yes(profile)
    assert _waiting(profile) == [first]
    send("rye,6", 22, year=2021)
    assert _waiting(profile) == [first]


def test_a_yes_takes_the_last_date_at_which_the_question_came_up(profile, send):
    first, _ = send("rye,4", 1, year=2021)
    send("rye,5", 3, year=2021)
    send("rye,5", None, year=2021)
    for day in (5, 8, 7):
        send("rye,4", day, year=2021)
    assert len(tools.asks(str(profile))["asks"]) == 1
    _yes(profile)
    send("rye,6", 7, year=2021)
    assert _waiting(profile) == [first]


def test_a_yes_without_a_date_keeps_the_later_of_the_two_texts_dates(profile, send):
    first, _ = send("rye,4", 1, year=2021)
    send("rye,5", 3, year=2021)
    send("rye,5", None)
    send("rye,4", None)
    _yes(profile)
    held = read_record(first, store=folder_store(profile.parent / "raw"))
    assert held["last_said"]["dates"] == {"sent": "2021-03-03"}


def test_what_a_deleted_record_had_replaced_waits_again_when_another_source_says_it(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 5, year=2021)
    send("rye,5", 7, "mail:9", year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    last, _ = send("rye,6", 8, year=2021)
    (profile.parent / "raw" / new).rename(profile.parent / "deleted")
    send("rye,4", 9, "mail:9", year=2021)
    assert set(_waiting(profile)) == {old, last}


def _correct(profile, record_id, old, new):
    file = profile.parent / "raw" / record_id / "record.yaml"
    text = file.read_text()
    assert old in text
    file.write_text(text.replace(old, new))


@pytest.mark.parametrize("integrated", [False, True])
def test_after_a_wrong_date_is_corrected_the_same_item_is_heard(profile, send, integrated):
    old, _ = send("rye,4", 1, year=2021)
    if integrated:
        tools.status(old, "integrated", str(profile))
    new, _ = send("rye,5", 3, year=2021)
    send("rye,5", 4, "mail:9", year=2301)
    send("rye,4", 9, "mail:9", year=2021)
    assert "date(s) to check" in tools.pending(str(profile))["summary"]
    _correct(profile, new, "2301-03-04", "2021-03-04")
    _, done = send("rye,4", 9, "mail:9", year=2021)  # as `pending` says
    assert "date(s) to check" not in tools.pending(str(profile))["summary"]
    if integrated:
        assert len(done["decisions"]) == 1
    else:
        assert set(_waiting(profile)) == {old, new}


def test_what_came_late_is_heard_once_what_it_was_late_for_is_deleted(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 5, year=2021)
    other, _ = send("oat,2", 6, "web:3", year=2021)
    send("oat,2", 7, "mail:9", year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    (profile.parent / "raw" / other).rename(profile.parent / "deleted")
    send("rye,4", 9, "mail:9", year=2021)
    assert set(_waiting(profile)) == {old, new}


@pytest.mark.parametrize("day", [None, 2])
def test_a_source_that_went_back_is_not_asked_about_again(profile, send, day, monkeypatch):
    tick = iter(range(3600))
    monkeypatch.setattr(record, "now_iso", lambda: "2031-04-01T10:{:02}:{:02}Z".format(*divmod(next(tick), 60)))
    old, _ = send("rye,4", 1, year=2021)
    if day:
        send("rye,4", day, "mail:9", year=2021)
    new, _ = send("rye,5", 5, year=2021)
    send("rye,5", None if day else 7, "mail:9", year=2021)
    if not day:
        send("rye,4", 2, "mail:9", year=2021)
    for one in (old, new):
        tools.status(one, "integrated", str(profile))
    asked = []
    for _ in range(3):
        send("rye,4", day, "mail:9", year=2021)
        asked += tools.asks(str(profile))["asks"]
        _yes(profile)
        tools.status(old, "integrated", str(profile))
    assert len(asked) == 1


def test_what_was_integrated_is_asked_about_when_its_successor_is_gone(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    tools.status(old, "integrated", str(profile))
    new, _ = send("rye,5", 5, year=2021)
    _correct(profile, old, f"superseded_by: {new}", "superseded_by: kept in the archive")
    send("rye,4", 2, "mail:9", year=2021)
    assert not tools.asks(str(profile))["asks"]  # somebody's own words are not a deleted record
    _correct(profile, old, "superseded_by: kept in the archive", f"superseded_by: {new}")
    (profile.parent / "raw" / new).rename(profile.parent / "deleted")
    send("rye,4", 2, "mail:9", year=2021)
    assert len(tools.asks(str(profile))["asks"]) == 1


def test_words_written_by_hand_in_a_record_are_not_a_deleted_record(profile, send):
    old, _ = send("rye,4", 1, year=2021)
    new, _ = send("rye,5", 5, year=2021)
    send("rye,5", 7, "mail:9", year=2021)
    send("rye,4", 2, "mail:9", year=2021)
    _correct(profile, old, f"superseded_by: {new}", "superseded_by: kept in the archive")
    send("rye,4", 2, "mail:9", year=2021)
    assert _waiting(profile) == [new]
    _correct(profile, new, "received_again:", "received_again: 3\nwas:")
    _correct(profile, new, "was:", "last_said: 2021-03-05\nwas:")
    assert tools.pending(str(profile))["ok"] and send("oat,2", 8, year=2021)[1]["ok"]


def test_a_date_corrected_without_quotes_is_read(profile, send):
    first, _ = send("rye,4", 1)
    send("rye,4", 2, "mail:9", year=2301)
    send("rye,4", 4, year=2301)
    file = profile.parent / "raw" / first / "record.yaml"
    text = file.read_text()
    assert "'2301-03-0" in text or "2301-03-0" in text
    record = yaml.safe_load(text)
    record["last_said"]["dates"] = {"sent": date(2031, 3, 4)}
    record["received_again"][0]["dates"] = {"sent": date(2031, 3, 2)}
    file.write_text(yaml.safe_dump(record))
    assert tools.pending(str(profile))["ok"]
    newer, _ = send("rye,5", 6)
    assert set(_waiting(profile)) == {first, newer}  # the other source still says the first
