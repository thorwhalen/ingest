# SPDX-License-Identifier: MIT
"""The door: the caps of a profile, and the log of what came in."""

import json
import time
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ingest import __main__ as cli
from ingest import guard, intake, record, tools
from ingest.intake import DayCount, JsonLines, Limits, OverQuota, event, usage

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
    real = Path.open
    monkeypatch.setattr(
        Path,
        "open",
        lambda self, *a, **kw: pytest.fail("read") if str(self) == path else real(self, *a, **kw),
    )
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
    done = _take(
        _message("m1", "The oven arrives."), _message("m2", "x" * 3000, "bob"), _message("m3", "Noon.")
    )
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
    assert "cap: none" in tools.show("demo")["text"]
    _set_limits(hub, "[limits]\nitem_bytes = 1_000")
    assert "cap: 1,000 bytes an item" in tools.show("demo")["text"]
    assert tools.show("demo")["limits"]["item_bytes"] == 1000


# ------------------------------------------------------------------------- the caps of a day


@pytest.fixture
def today(monkeypatch):
    """Set the day at which things happen."""

    def on(day):
        for module in (tools, record, intake):
            monkeypatch.setattr(module, "now_iso", lambda: f"2031-03-{day:02}T09:30:00Z")

    on(4)
    return on


def _send(hub, size, name, who="ada", **kw):
    return tools.file(_document(hub, size, name), "demo", source=f"upload:{name}", who=who, **kw)


def test_a_person_may_send_so_many_items_a_day(hub, today):
    _set_limits(hub, "[limits]\nperson_items_per_day = 2")
    assert _send(hub, 1, "a")["ok"] and _send(hub, 2, "b")["ok"]
    over = _send(hub, 3, "c")
    assert not over["ok"] and over["error_kind"] == "over_quota" and len(_filed(hub)) == 2
    assert "ada has sent 2 items on 2031-03-04 (UTC), and may send 2 a day" in over["text"]
    assert _send(hub, 3, "c", who="bob")["ok"]  # another person
    assert _send(hub, 4, "d", who="")["ok"] and _send(hub, 5, "e", who="")["ok"]  # the owner's own
    assert _send(hub, 6, "f", who="", authors="ada")["ok"]  # an author is only an author
    today(5)
    assert _send(hub, 7, "g")["ok"]


def test_what_is_filed_already_takes_nothing_of_a_day(hub, today):
    _set_limits(hub, "[limits]\nperson_items_per_day = 1\nbytes_per_day = 5")
    assert _send(hub, 5, "a")["ok"]
    assert _send(hub, 5, "a")["ok"]  # the same again, at the cap
    copy = _send(hub, 5, "b")  # the same bytes from elsewhere
    assert copy["ok"] and len(_filed(hub)) == 1
    changed = _send(hub, 4, "a")  # a new version is a new record
    assert (
        changed["error_kind"] == "over_quota" and tools.pending("demo")["records"][0]["id"] == _filed(hub)[0]
    )


@pytest.mark.parametrize("cap", ["person_bytes_per_day", "bytes_per_day"])
def test_the_bytes_of_a_day_are_capped_to_the_byte(hub, today, cap):
    _set_limits(hub, f"[limits]\n{cap} = 10")
    assert _send(hub, 6, "a")["ok"]
    assert _send(hub, 5, "b")["error_kind"] == "over_quota"
    assert _send(hub, 4, "c")["ok"]
    assert _send(hub, 1, "d")["error_kind"] == "over_quota"


def test_the_total_of_a_day_counts_everybody(hub, today):
    _set_limits(hub, "[limits]\nitems_per_day = 2")
    assert _send(hub, 1, "a")["ok"] and _send(hub, 2, "b", who="")["ok"]
    over = _send(hub, 3, "c", who="bob")
    assert "there came in 2 items on 2031-03-04 (UTC), and the cap is 2 a day" in over["text"]


def test_a_batch_is_counted_as_it_is_filed_and_the_rest_comes_in_another_day(hub, today):
    _set_limits(hub, "[limits]\nperson_items_per_day = 2")
    batch = [_message(f"m{n}", f"Loaf {n}") for n in range(3)]
    done = _take(*batch, who="ada")
    assert not done["ok"] and done["error_kind"] == "over_quota"  # a rule must give them again
    assert len(done["records"]) == 2 and done["refused"][0]["another_day"]
    assert not _take(*batch, who="ada")["ok"] and len(_filed(hub)) == 2
    assert "1 item(s) refused" in tools.pending("demo")["summary"]
    today(5)
    assert _take(*batch, who="ada")["ok"] and len(_filed(hub)) == 3
    assert "refused" not in tools.pending("demo")["summary"]


@pytest.mark.parametrize(
    "caps", ["bytes_per_day = 9", "person_items_per_day = 5\nbytes_per_day = 9", "items_per_day = 0"]
)
def test_what_no_day_would_take_is_refused_for_good(hub, today, caps):
    _set_limits(hub, f"[limits]\n{caps}")
    done = _take(_message("m1", "x" * 50), who="ada")
    assert done["ok"] and not done["refused"][0]["another_day"] and _filed(hub) == []


def test_a_cap_of_a_day_stops_the_filing_when_the_log_cannot_be_read(hub, today):
    _set_limits(hub, "[limits]\nitems_per_day = 5")
    assert _send(hub, 1, "a")["ok"]
    log = hub / "state" / "demo" / "events.jsonl"
    log.rename(log.with_name("kept"))
    log.mkdir()
    assert _send(hub, 2, "b")["error_kind"] == "unreadable"
    assert len(_filed(hub)) == 1
    _set_limits(hub, "")
    assert _send(hub, 2, "b")["ok"]  # without such a cap the log is not needed


def test_a_cap_of_a_day_stops_the_filing_when_the_log_cannot_be_written(hub, today, monkeypatch):
    _set_limits(hub, "[limits]\nitems_per_day = 5")
    monkeypatch.setattr(
        intake, "_open_private", lambda *_: (_ for _ in ()).throw(PermissionError("read-only"))
    )
    done = _send(hub, 1, "a")
    assert done["error_kind"] == "unreadable" and _filed(hub) == []


def test_an_item_that_no_day_would_take_is_no_success_for_who_files_it(hub, today):
    _set_limits(hub, "[limits]\nperson_items_per_day = 1\nbytes_per_day = 20")
    assert _send(hub, 1, "a")["ok"]
    done = _send(hub, 50, "b")
    assert not done["ok"] and done["error_kind"] == "refused"
    assert "50 bytes are over the 20 of any day ([limits] bytes_per_day)" in done["text"]
    _set_limits(hub, "[limits]\nperson_items_per_day = 0")
    assert _send(hub, 2, "c")["error_kind"] == "refused" and _send(hub, 2, "c", who="")["ok"]


def test_who_may_be_a_number_and_is_shown_plainly(hub, today):
    _set_limits(hub, "[limits]\nperson_items_per_day = 1")
    assert _send(hub, 1, "a", who=7)["ok"] and _send(hub, 2, "b", who=7)["error_kind"] == "over_quota"
    assert _send(hub, 2, "b", who="x\x1b[2J")["ok"]
    assert "\x1b" not in _send(hub, 3, "c", who="x\x1b[2J")["text"]


def test_the_bytes_of_a_batch_are_counted_as_it_is_filed(hub, today):
    _set_limits(hub, "[limits]\nbytes_per_day = 1000")
    done = _take(*(_message(f"m{n}", f"{n}" * 250) for n in range(3)), who="ada")
    assert 0 < len(done["records"]) < 3 and done["error_kind"] == "over_quota"


def test_a_refusal_that_is_not_in_the_log_is_said_before_the_day(hub, today, monkeypatch):
    _set_limits(hub, "[limits]\nitems_per_day = 1")
    assert _send(hub, 1, "a")["ok"]
    monkeypatch.setattr(tools, "_log", lambda *_, **__: "not noted in the event log")
    assert _send(hub, 2, "b")["error_kind"] == "refused_unlogged"


def test_odd_lines_of_the_log_count_as_nothing():
    odd = [
        {"event": "received"},
        {"event": "received", "at": 3},
        {"event": "received", "at": "2031-03-04", "bytes": "9"},
    ]
    day = DayCount(odd, Limits(items_per_day=2, bytes_per_day=9), day="2031-03-04")
    day.check(9)
    day.add(0)
    with pytest.raises(OverQuota):
        day.check(1)


def test_the_caps_of_a_day_are_shown(hub):
    _set_limits(hub, "[limits]\nperson_items_per_day = 20\nbytes_per_day = 5_000")
    text = tools.show("demo")["text"]
    assert "cap: 20 items a day for each person" in text and "cap: 5,000 bytes a day\n" in text + "\n"


# ------------------------------------------------------------------------- the log


def test_what_happens_to_an_item_is_noted_without_its_content(hub):
    message = _message("m1", "Menu\n\nThe recipe is a secret.")
    rid = _take(message)["records"][0]["id"]
    _take(message)
    for state in ("partial", "integrated", "integrated"):
        tools.status(rid, state, "demo")
    log = _log(hub)
    assert [(e["event"], e["author"], e["record"]) for e in log] == [
        ("received", "ada", rid),
        ("duplicate", "ada", rid),
        ("integrated", "ada", rid),
    ]
    assert log[0]["bytes"] > 0 and log[0]["source"] == "fake:example/demo#m1"
    assert set().union(*log) == {"at", "event", "author", "source", "bytes", "record"}
    assert "secret" not in repr(log)


def test_a_title_kept_out_of_git_is_not_in_the_log(hub, monkeypatch):
    monkeypatch.setattr(guard, "check_commit_place", lambda path: "PRIVATE")
    text = PROFILE.format(limits='commit = true\nnever_commit = ["*"]\n[limits]\nitem_bytes = 900')
    (hub / "demo.toml").write_text(text, encoding="utf-8")
    done = _take(_message("m1", "Fire the baker"), _message("m2", "Fire the cook " + "x" * 900))
    assert len(done["records"]) == len(done["refused"]) == 1
    assert "ire" not in repr([e.get("record") for e in _log(hub)]) + repr(done["refused"])


def test_the_same_bytes_from_elsewhere_are_a_duplicate(hub):
    rid = tools.file(_document(hub, 5), "demo", who="ada")["records"][0]["id"]
    tools.file(_document(hub, 5), "demo", source="upload:2", who="bob")
    said = [(e["event"], e["who"], e["record"]) for e in _log(hub)]
    assert said == [("received", "ada", rid), ("duplicate", "bob", rid)]


def test_who_sent_it_is_the_callers_word_and_an_author_is_only_an_author(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 1000")
    tools.file(_document(hub, 5), "demo", authors="ada,eve")
    tools.file(_document(hub, 2000, "big.txt"), "demo", authors="ada,eve", source="upload:9")
    rid = tools.file(_document(hub, 6), "demo", authors="ada", who="user-7")["records"][0]["id"]
    tools.status(rid, "integrated", "demo")
    _take(_message("m1", "Hello.", "user-7"))
    _take(_message("m2", "Hello again."), who="user-8")
    said = [(e["event"], e.get("who"), e.get("author")) for e in _log(hub)]
    assert said == [
        ("received", None, "ada, eve"),
        ("refused", None, "ada, eve"),
        ("received", "user-7", "ada"),
        ("integrated", "user-7", "ada"),
        ("received", None, "user-7"),
        ("received", "user-8", "ada"),
    ]
    assert _log(hub)[1]["source"] == "upload:9"
    counts = tools.usage("demo")
    assert counts["by_who"]["user-7"]["received"] == counts["by_author"]["user-7"]["received"] == 1


def test_a_record_that_the_log_does_not_know_has_its_authors(hub):
    rid = tools.file(_document(hub, 5), "demo", authors="ada", who="user-7")["records"][0]["id"]
    (hub / "state" / "demo" / "events.jsonl").write_text("", encoding="utf-8")
    tools.status(rid, "integrated", "demo")
    assert _log(hub)[0]["author"] == "ada" and "who" not in _log(hub)[0]


def test_an_author_that_is_not_text_costs_nothing(hub, monkeypatch):
    monkeypatch.setattr(guard, "check_commit_place", lambda path: "PRIVATE")
    text = PROFILE.format(limits='commit = true\nnever_commit = ["*"]')
    (hub / "demo.toml").write_text(text, encoding="utf-8")
    message = {**_message("m1", "Hello."), "author": {"id": 12345}}
    done = _take(message, who=Path("odd"))
    assert done["ok"] and _log(hub)[0]["author"] == "12345" and _log(hub)[0]["who"] == "odd"
    assert (hub / "comms" / done["records"][0]["id"] / ".gitignore").exists()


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


def test_a_text_that_cannot_be_encoded_is_noted_as_failed(hub):
    with pytest.raises(UnicodeEncodeError):
        _take(_message("m1", "broken \ud800 text"))
    assert [(e["event"], e["why"]) for e in _log(hub)] == [("failed", "UnicodeEncodeError")]


def test_a_file_that_grows_is_read_no_further_than_the_cap(hub, monkeypatch):
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    path = Path(_document(hub, 5000))
    real = Path.stat

    def small(self, **kw):
        found = real(self, **kw)
        return os.stat_result([*found[:6], 5, *found[7:]]) if self == path else found

    monkeypatch.setattr(Path, "stat", small)
    refused = tools.file(str(path), "demo")
    assert refused["error_kind"] == "too_large" and "11 bytes" in refused["summary"]


def test_what_was_refused_is_named_until_it_comes_in(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 2000")
    _take(_message("m1", "x" * 3000), _message("m2", "y" * 3000))
    assert "2 item(s) refused" in tools.pending("demo")["summary"]
    _set_limits(hub, "")
    _take(_message("m1", "x" * 3000))
    assert "1 item(s) refused" in tools.pending("demo")["summary"]
    assert "fake:example/demo#m2: " in tools.usage("demo")["text"]
    assert "#m1" not in tools.usage("demo")["text"]


def test_a_refusal_is_settled_for_its_sender_only_or_by_hand(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    for who in ("bob", "zoe"):
        tools.file(_document(hub, 50, "report.txt"), "demo", who=who)
    tools.file(_document(hub, 5, "report.txt"), "demo", who="ada")
    assert [e["who"] for e in tools.usage("demo")["refused"]] == ["bob", "zoe"]
    tools.file(_document(hub, 6, "report.txt"), "demo", who="bob")
    assert [e["who"] for e in tools.usage("demo")["refused"]] == ["zoe"]
    assert tools.usage("demo", dismiss="file:other.txt")["error_kind"] == "not_found"
    done = tools.usage("demo", dismiss="file:report.txt")
    assert done["ok"] and done["refused"] == [] and "refused" not in tools.pending("demo")["summary"]
    tools.file(_document(hub, 50, "report.txt"), "demo", who="zoe")
    assert len(tools.usage("demo")["refused"]) == 1


def test_usage_says_how_many_refusals_it_leaves_out(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    _take(*(_message(f"m{n}", "x" * 50) for n in range(25)))
    text = tools.usage("demo")["text"]
    assert text.count("\nrefused ") == 20 and "and 5 refused earlier" in text


def test_pending_says_when_the_log_cannot_be_read(hub):
    (hub / "state" / "demo" / "events.jsonl").mkdir(parents=True)
    assert "is not known" in tools.pending("demo")["summary"]


def test_a_huge_cap_takes_no_memory(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 10_000_000_000_000_000_000")
    assert tools.file(_document(hub, 5), "demo")["ok"]


def test_a_folder_whose_files_grow_is_read_no_further_than_the_cap(hub, monkeypatch):
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    folder = hub / "grows"
    folder.mkdir()
    for name in ("a.txt", "b.txt"):
        (folder / name).write_text("123456", encoding="utf-8")
    real = Path.stat

    def small(self, **kw):
        found = real(self, **kw)
        return os.stat_result([*found[:6], 1, *found[7:]]) if self.suffix == ".txt" else found

    monkeypatch.setattr(Path, "stat", small)
    assert tools.file(str(folder), "demo")["error_kind"] == "too_large"


def test_a_place_that_cannot_be_made_is_noted_as_failed(hub, monkeypatch):
    def broken(profile):
        raise FileExistsError("raw")

    monkeypatch.setattr(tools, "_guard_place", broken)
    with pytest.raises(FileExistsError):
        _take(_message("m1", "Hello."))
    assert [e["why"] for e in _log(hub)] == ["FileExistsError"]


@pytest.mark.skipif(not hasattr(os, "fchmod"), reason="no modes here")
def test_a_file_system_without_modes_still_has_a_log(tmp_path, monkeypatch):
    def denied(fd, mode):
        raise PermissionError("no modes")

    monkeypatch.setattr(os, "fchmod", denied)
    log = JsonLines(tmp_path / "events.jsonl")
    log.append(event("received"))
    assert len(list(log)) == 1


def test_no_cap_is_not_a_cap_of_nothing(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 0")
    assert tools.file(_document(hub, 1), "demo")["error_kind"] == "too_large"
    assert tools.file(_document(hub, 0, "empty.txt"), "demo")["ok"]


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
    with log.path.open("ab") as f:
        f.write(b'[1]\n"event"\n{"event": ["a"]}\n' + b"[" * 100_000 + b"\n\xff\n")
    assert [e["event"] for e in log] == ["received", "refused"]


def test_an_event_is_one_of_those_there_are():
    with pytest.raises(ValueError, match="an event is one of"):
        event("recieved")


def test_an_event_written_in_part_is_not_taken_for_written(tmp_path, monkeypatch):
    from ingest import intake

    class Full:
        def __init__(self, *a, **kw):
            pass

        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: None  # noqa: E731
        seek = lambda self, *a: 0  # noqa: E731
        write = lambda self, line: len(line) - 1  # noqa: E731

    monkeypatch.setattr(intake, "open", Full, raising=False)
    with pytest.raises(OSError, match="in part"):
        JsonLines(tmp_path / "events.jsonl").append(event("received"))


@pytest.mark.skipif(sys.platform == "win32", reason="no such permissions there")
def test_the_log_is_its_owners(tmp_path):
    log = JsonLines(tmp_path / "events.jsonl")
    log.path.touch(mode=0o644)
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
            "ada": {"received": 1, "duplicate": 1, "bytes": 10},
            "bob": {"received": 1, "bytes": 5},
        },
        "by_author": {"": {"refused": 1}},
        "refused": [log[-1]],
    }
    assert usage(log, since="2031-03-06")["total"] == {"received": 1, "refused": 1, "bytes": 5}
    for since in ("2031-03-06T10:00:00Z", "2031-03-06T12:00:00+02:00", "2031-03-06T10:00"):
        assert usage(log, since=since)["total"] == {"refused": 1}
    for since in ("7d", "yesterday", "04/03/2031", "0001-01-01T00:00:00+02:00"):
        with pytest.raises(ValueError, match="since is a date"):
            usage(log, since=since)


def test_odd_events_are_counted_and_cost_nothing():
    odd = [{"event": "received", "at": "2031", "bytes": size} for size in (None, "x", float("inf"), 4)]
    odd += [{"event": "sneezed", "at": 5, "who": ["a"]}]
    counts = usage(odd)
    assert counts["total"] == {"received": 4, "sneezed": 1, "bytes": 4}
    assert counts["by_who"] == {"['a']": {"sneezed": 1}}


def test_a_name_cannot_forge_a_row(hub):
    tools.file(_document(hub, 5), "demo", who="zoe\nada: 900 received\x1b[2J")
    [line] = tools.usage("demo")["text"].splitlines()
    assert line == "who zoe\\nada: 900 received\\x1b[2J: 1 received, 5 bytes"


def test_usage_on_the_command_line(hub, capsys):
    tools.file(_document(hub, 5), "demo", who="ada")
    with pytest.raises(SystemExit) as done:
        cli.main(["usage", "demo"])
    assert not done.value.code
    assert capsys.readouterr().out.splitlines() == [
        "demo: 1 received, 5 bytes",
        "who ada: 1 received, 5 bytes",
    ]
    assert tools.usage("demo", since="2999-01-01")["summary"] == "demo: nothing came in since 2999-01-01"
    assert tools.usage("demo", since="7d")["error_kind"] == "invalid"


def _stands(hub):
    return [r["title"] for r in tools.pending("demo")["records"]]


def _day(monkeypatch, day):
    """The clock of the event log, which the caps of a day count by."""
    for module in (intake, record, tools):
        if hasattr(module, "now_iso"):
            monkeypatch.setattr(module, "now_iso", lambda: f"{day}T10:00:00Z")


def test_an_item_refused_for_a_day_does_not_replace_what_came_after_it(hub, monkeypatch):
    old, new = _message("price", "Rye costs 4 " + "." * 400), _message("price", "Rye costs 5")
    _set_limits(hub, "[limits]\nbytes_per_day = 400")
    _day(monkeypatch, "2031-04-01")
    assert len(_take(old, new)["refused"]) == 1
    assert len(_take(old)["refused"]) == 1  # when it first came is what counts
    assert _stands(hub) == ["Rye costs 5"]
    _set_limits(hub, "[limits]\nbytes_per_day = 6000")
    _day(monkeypatch, "2031-04-02")
    done = _take(old)
    assert done["ok"] and "first came before" in done["text"] and "which stands" in done["text"]
    assert _stands(hub) == ["Rye costs 5"]
    assert _take(old, new)["ok"] and _stands(hub) == ["Rye costs 5"]


def test_refused_items_that_come_again_keep_their_order(hub, monkeypatch):
    first, second = _message("price", "Rye costs 4"), _message("price", "Rye costs 5")
    _set_limits(hub, "[limits]\nitems_per_day = 1")
    _day(monkeypatch, "2031-04-01")
    _take(_message("other", "The oven is hot"), first, second)
    for day, comes in (("2031-04-02", first), ("2031-04-03", second)):
        _day(monkeypatch, day)
        assert _take(comes)["ok"]
    assert "Rye costs 5" in _stands(hub) and "Rye costs 4" not in _stands(hub)


def test_a_later_date_counts_more_than_when_an_item_first_came(hub, monkeypatch):
    late = {**_message("price", "Rye costs 6"), "edited_at": "2031-03-09T09:30:00Z"}
    _set_limits(hub, "[limits]\nitems_per_day = 1")
    _day(monkeypatch, "2031-04-01")
    _take(_message("other", "The oven is hot"), late)
    _set_limits(hub, "")
    _take(_message("price", "Rye costs 5"))
    assert _take(late)["ok"] and "Rye costs 6" in _stands(hub) and "Rye costs 5" not in _stands(hub)


def test_a_log_that_cannot_be_read_costs_no_work_without_a_cap(hub, monkeypatch):
    def broken(self):
        raise OSError("no")

    monkeypatch.setattr(JsonLines, "__iter__", broken)
    assert _take(_message("price", "Rye costs 4"))["records"]


def _refuse(hub, *messages):
    """Send in messages on a day that takes none."""
    _set_limits(hub, "[limits]\nitems_per_day = 0")
    _take(*messages)
    _set_limits(hub, "")


def test_what_was_refused_is_older_than_what_comes_with_it_later(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, old := _message("price", "Rye costs 4"))
    _day(monkeypatch, "2031-04-02")
    _take(_message("price", "Rye costs 5"), old)
    assert _stands(hub) == ["Rye costs 5"]


def _lose_log(hub):
    """Leave only the refusals in the event log, as when nothing else could be written there."""
    path = hub / "state" / "demo" / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text(
        "".join(line for line in lines if json.loads(line)["event"] == "refused"), encoding="utf-8"
    )


@pytest.mark.parametrize("is_logged", [True, False])
def test_what_was_refused_is_older_than_what_its_source_went_back_to(hub, monkeypatch, is_logged):
    first = _message("price", "Rye costs 4")
    _day(monkeypatch, "2031-04-01")
    _take(first)
    _refuse(hub, between := _message("price", "Rye costs 5"))
    _day(monkeypatch, "2031-04-02")
    _take(_message("price", "Rye costs 6"))
    (ask,) = _take(first)["decisions"]
    assert tools.answer(ask["key"], "yes", "demo")["ok"] and _stands(hub) == ["Rye costs 4"]
    if not is_logged:
        _lose_log(hub)
    _day(monkeypatch, "2031-04-03")
    _take(between)
    assert _stands(hub) == ["Rye costs 4"]


@pytest.mark.parametrize("is_logged", [True, False])
def test_what_was_refused_is_older_than_a_copy_of_what_another_source_said(hub, monkeypatch, is_logged):
    def of(source, text, mid):
        return {**_message(mid, text), "conversation": {"ref": source}}

    path = _document(hub, 30)
    _day(monkeypatch, "2031-03-31")
    assert tools.file(path, "demo", source="fake:example/list")["ok"]
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, old := of("fake:example/shop", "Rye costs 4", "price"))
    _day(monkeypatch, "2031-04-02")
    assert tools.file(path, "demo", source="fake:example/shop#price")["ok"]
    if not is_logged:
        _lose_log(hub)
    _day(monkeypatch, "2031-04-03")
    done = _take(old)
    assert done["ok"] and "Rye costs 4" not in _stands(hub)


def test_a_source_that_goes_back_to_what_was_refused_opens_a_question(hub, monkeypatch):
    back = _message("price", "Rye costs 4")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, back)
    _take(_message("price", "Rye costs 5"))
    _day(monkeypatch, "2031-04-02")
    (ask,) = _take(back)["decisions"]
    assert _stands(hub) == ["Rye costs 5"]
    assert tools.answer(ask["key"], "yes", "demo")["ok"] and _stands(hub) == ["Rye costs 4"]


def test_what_was_refused_is_older_than_what_its_source_said_again(hub, monkeypatch):
    said = _message("price", "Rye costs 4")
    _day(monkeypatch, "2031-04-01")
    _take(said)
    _refuse(hub, between := _message("price", "Rye costs 5"))
    _day(monkeypatch, "2031-04-02")
    _take(said)
    assert _take(between)["decisions"] and _stands(hub) == ["Rye costs 4"]


# ------------------------------------------------- recognising and counting what was refused


def _refuse_files(hub, *files, who="ada"):
    _set_limits(hub, "[limits]\nitems_per_day = 0")
    for path, text in files:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        tools.file(str(path), "demo", who=who)
    _set_limits(hub, "")


def test_a_file_that_comes_in_does_not_settle_another_of_its_name(hub):
    a, b, c = (hub / folder / "report.txt" for folder in ("a", "b", "c"))
    _refuse_files(hub, (a, "The oven."), (b, "The yeast"))  # as long as the first
    assert len(tools.usage("demo")["refused"]) == 2
    c.parent.mkdir()
    c.write_text("A third one", encoding="utf-8")
    for path, still in ((c, 2), (a, 1), (a, 1), (b, 0)):
        tools.file(str(path), "demo", who="ada")
        assert len(tools.usage("demo")["refused"]) == still


def test_files_that_were_refused_unread_are_told_apart_by_their_size(hub):
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    for size in (50, 60, 50):
        tools.file(_document(hub, size, "report.txt"), "demo", who="ada")
    said = tools.usage("demo")
    assert [e["bytes"] for e in said["refused"]] == [60, 50] and said["total"]["refused"] == 2
    _set_limits(hub, "")
    tools.file(_document(hub, 60, "report.txt"), "demo", who="ada")
    assert [e["bytes"] for e in tools.usage("demo")["refused"]] == [50]


def test_an_item_refused_on_several_days_counts_once_for_each_sender(hub, monkeypatch):
    message, other = _message("m1", "Rye costs 4"), _message("m2", "Rye costs 4")
    for day in ("2031-04-01", "2031-04-02"):
        _day(monkeypatch, day)
        _refuse(hub, message, {**message, "reactions": [day]}, other)
    _set_limits(hub, "[limits]\nitems_per_day = 0")
    _take(message, who="bob")
    said = tools.usage("demo")
    assert said["by_author"]["ada"] == {"refused": 2} and said["by_who"]["bob"] == {"refused": 1}
    assert said["total"] == {"refused": 3}


def test_a_copy_of_what_is_filed_is_no_refusal_however_big(hub):
    big = _message("m1", "x" * 3000)
    assert _take(big)["ok"]
    _set_limits(hub, "[limits]\nitem_bytes = 2000")
    again = _take(big)
    assert again["ok"] and "refused" not in again and len(_filed(hub)) == 1
    assert len(_take(_message("m1", "y" * 3000))["refused"]) == 1


@pytest.mark.parametrize("change", [{"reactions": ["heart"]}, {"read": True}])
def test_a_refused_message_is_known_by_its_text(hub, monkeypatch, change):
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, old := _message("price", "Rye costs 4"))
    _day(monkeypatch, "2031-04-02")
    _take(_message("price", "Rye costs 5"))
    done = _take({**old, **change})
    assert "first came before" in done["text"] and _stands(hub) == ["Rye costs 5"]


def test_a_change_beside_the_text_of_what_stands_is_no_older_version(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, said := _message("price", "Rye costs 4"))
    for day in ("2031-04-02", "2031-04-03"):
        _day(monkeypatch, day)
        _take(liked := {**said, "reactions": ["heart"]})
    _day(monkeypatch, "2031-04-04")
    assert "supersedes" in _take({**liked, "read": True})["text"]


def test_a_source_that_may_have_gone_back_to_a_refused_text_keeps_it_and_asks(hub, monkeypatch):
    first, second = _message("price", "Rye costs 4"), _message("price", "Rye costs 50")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, first, second)
    _day(monkeypatch, "2031-04-02")
    _take({**first, "reactions": ["heart"]})
    assert _take(second)["decisions"] and _stands(hub) == ["Rye costs 4"]


def test_a_refused_text_as_long_as_what_stands_is_known(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, _message("price", "Rye costs 4"))
    _day(monkeypatch, "2031-04-02")
    _take({**_message("price", "Rye costs 5"), "read": True})
    assert _take({**_message("price", "Rye costs 4"), "read": True})["decisions"]
    assert _stands(hub) == ["Rye costs 5"]


def test_the_first_of_several_refusals_of_a_text_is_what_counts(hub, monkeypatch):
    old = _message("price", "Rye costs 4")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, old)
    _day(monkeypatch, "2031-04-02")
    _take(_message("price", "Rye costs 50"))
    _day(monkeypatch, "2031-04-03")
    _refuse(hub, liked := {**old, "reactions": ["heart"]})
    _day(monkeypatch, "2031-04-04")
    assert _take(liked)["decisions"] and _stands(hub) == ["Rye costs 50"]


def test_a_file_refused_unread_and_then_for_the_day_is_settled_at_once(hub):
    path = _document(hub, 50, "report.txt")
    _set_limits(hub, "[limits]\nitem_bytes = 10")
    tools.file(path, "demo", who="ada")
    _set_limits(hub, "[limits]\nitems_per_day = 0")
    tools.file(path, "demo", who="ada")
    _set_limits(hub, "")
    tools.file(path, "demo", who="ada")
    assert tools.usage("demo")["refused"] == []


def test_a_file_does_not_settle_one_of_its_name_that_was_read(hub):
    a, b = (hub / folder / "report.txt" for folder in ("a", "b"))
    _refuse_files(hub, (a, "The oven."))
    b.parent.mkdir()
    b.write_text("Something else", encoding="utf-8")
    for path, still in ((b, 1), (a, 0)):
        tools.file(str(path), "demo", who="ada")
        assert len(tools.usage("demo")["refused"]) == still


def test_an_older_text_that_comes_in_does_not_settle_the_newer_one(hub, monkeypatch):
    first, second = _message("price", "Rye costs 4"), _message("price", "Rye costs 50")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, first, second, first, second)
    _day(monkeypatch, "2031-04-02")
    _take({**first, "reactions": ["heart"]})
    assert len(tools.usage("demo")["refused"]) == 1
    _take(second)
    assert tools.usage("demo")["refused"] == []


def test_a_refusal_settled_in_the_whole_log_is_settled_since_any_day(hub, monkeypatch):
    a, b = (hub / folder / "report.txt" for folder in ("a", "b"))
    _day(monkeypatch, "2031-04-01")
    _refuse_files(hub, (a, "The oven."))
    _day(monkeypatch, "2031-04-03")
    _refuse_files(hub, (b, "The yeast"))
    tools.file(str(a), "demo", who="ada")
    since = tools.usage("demo", since="2031-04-02")
    assert len(since["refused"]) == 1 and since["total"]["refused"] == 1
    assert tools.usage("demo", since="2031-04-04")["refused"] == []


def test_a_record_with_an_odd_hash_costs_nothing(hub):
    rid = _take(_message("price", "Rye costs 4"))["records"][0]["id"]
    path = hub / "comms" / rid / "record.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("sha256: ", "sha256: \u00e9", 1), encoding="utf-8")
    assert _take(_message("price", "Rye costs 5"))["ok"]


def test_a_long_log_of_one_name_takes_little_time():
    log = [event("refused", source="file:a.txt", key=f"k{n}", bytes=n) for n in range(20_000)]
    start = time.perf_counter()
    assert len(usage(log)["refused"]) == 20_000
    assert time.perf_counter() - start < 10  # far more when each line copies the others


def test_messages_without_a_text_are_not_taken_for_one_another(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, {**_message("photo", ""), "files": ["a.jpg"]})
    _day(monkeypatch, "2031-04-02")
    _take({**_message("photo", ""), "files": ["b.jpg"]})
    assert "supersedes" in _take({**_message("photo", ""), "files": ["c.jpg"]})["text"]


def test_a_file_refused_unread_is_older_than_what_its_source_said_since(hub, monkeypatch):
    def send(size):
        return tools.file(_document(hub, size), "demo", source="upload:menu")

    _day(monkeypatch, "2031-04-01")
    _set_limits(hub, "[limits]\nitem_bytes = 50")
    assert send(90)["error_kind"] == "too_large" and send(20)["ok"]
    _set_limits(hub, "")
    _day(monkeypatch, "2031-04-02")
    assert "first came before" in send(90)["text"]
    assert "supersedes" in send(30)["text"]


def test_a_log_written_before_there_were_keys_is_read(hub):
    log = JsonLines(hub / "state" / "demo" / "events.jsonl")
    for size in (50, 60):
        log.append(event("refused", who="ada", author="ada", source="fake:example/demo#m1", bytes=size, key=f"k{size}"))
    assert [e["bytes"] for e in tools.usage("demo")["refused"]] == [60]
    _take(_message("m1", "Rye costs 4"), who="ada")
    assert tools.usage("demo")["refused"] == []


def test_a_record_that_is_gone_costs_no_count(hub):
    _refuse(hub, _message("m1", "Rye costs 4"))
    log = JsonLines(hub / "state" / "demo" / "events.jsonl")
    log.append(event("duplicate", author="ada", source="fake:example/demo#m1", bytes=1, record="20310304__gone"))
    assert len(tools.usage("demo")["refused"]) == 1


# --------------------------------------------- refusals in a row: what stands, what is still named


def _upload(hub, text, source="upload:menu"):
    path = hub / "menu.txt"
    path.write_text(text, encoding="utf-8")
    return tools.file(str(path), "demo", source=source)


def test_a_file_refused_unread_does_not_replace_one_of_its_size_that_came_since(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _set_limits(hub, "[limits]\nitem_bytes = 5")
    assert _upload(hub, "Rye costs 4")["error_kind"] == "too_large"
    _set_limits(hub, "")
    _day(monkeypatch, "2031-04-02")
    assert _upload(hub, "Rye costs 5")["ok"]
    [stands] = tools.pending("demo")["records"]
    _day(monkeypatch, "2031-04-03")
    done = _upload(hub, "Rye costs 4")
    assert "first came before" in done["text"] and done["decisions"]
    assert [r["id"] for r in tools.pending("demo")["records"]] == [stands["id"]]


def test_a_file_refused_unread_passes_for_one_of_its_size_only_once(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _set_limits(hub, "[limits]\nitem_bytes = 5")
    _upload(hub, "Rye costs 4")
    _set_limits(hub, "")
    _day(monkeypatch, "2031-04-02")
    _upload(hub, "Rye costs 4")
    _day(monkeypatch, "2031-04-03")
    (ask,) = _upload(hub, "Rye costs 5")["decisions"]
    assert tools.answer(ask["key"], "yes", "demo")["ok"]
    _day(monkeypatch, "2031-04-04")
    done = _upload(hub, "Rye costs 6")
    assert "supersedes" in done["text"] and "decisions" not in done


def test_a_file_refused_unread_stays_older_than_a_later_one_of_another_size(hub, monkeypatch):
    _day(monkeypatch, "2031-04-01")
    _set_limits(hub, "[limits]\nitem_bytes = 5")
    _upload(hub, "Rye costs 4")
    _set_limits(hub, "")
    for day, text in ((2, "Rye costs 5"), (3, "Rye costs 6"), (4, "Rye costs 10")):
        _day(monkeypatch, f"2031-04-0{day}")
        _upload(hub, text)
    [stands] = tools.pending("demo")["records"]
    _day(monkeypatch, "2031-04-05")
    done = _upload(hub, "Rye costs 4")
    assert "first came before" in done["text"] and done["decisions"]
    assert [r["id"] for r in tools.pending("demo")["records"]] == [stands["id"]]


def test_a_batch_that_is_sent_until_it_is_in_keeps_its_order(hub, monkeypatch):
    first, second = _message("price", "Rye costs 4"), _message("price", "Rye costs 5")
    _refuse(hub, first, second)
    for day, other in ((2, []), (3, [_message("oven", "It is hot")]), (4, [])):
        _day(monkeypatch, f"2031-04-0{day}")
        _set_limits(hub, "[limits]\nitems_per_day = 1")
        done = _take(*other, first, second)
    assert "decisions" not in done and "Rye costs 5" in _stands(hub) and "Rye costs 4" not in _stands(hub)


def test_an_older_text_does_not_settle_what_was_refused_after_what_stands(hub, monkeypatch):
    first, last = _message("price", "Rye costs 4"), _message("price", "Rye costs 50")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, first)
    _day(monkeypatch, "2031-04-02")
    _take(_message("price", "Rye costs 5"))
    _day(monkeypatch, "2031-04-03")
    _refuse(hub, last)
    _day(monkeypatch, "2031-04-04")
    (ask,) = _take(first)["decisions"]
    assert _stands(hub) == ["Rye costs 5"] and len(tools.usage("demo")["refused"]) == 1
    # unless its source had gone back to it: then that is what it said last
    assert tools.answer(ask["key"], "yes", "demo")["ok"] and _stands(hub) == ["Rye costs 4"]
    assert tools.usage("demo")["refused"] == []


def test_what_was_refused_is_older_than_a_once_refused_text_that_was_said_again(hub, monkeypatch):
    said = _message("price", "Rye costs 4")
    _day(monkeypatch, "2031-04-01")
    _refuse(hub, said)
    _day(monkeypatch, "2031-04-02")
    _take(said)
    _refuse(hub, between := _message("price", "Rye costs 5"))
    _day(monkeypatch, "2031-04-03")
    _take(said)
    _day(monkeypatch, "2031-04-04")
    assert _take(between)["decisions"] and _stands(hub) == ["Rye costs 4"]


@pytest.mark.parametrize("source", ["", "upload:menu"])
def test_a_file_refused_unread_and_then_for_the_day_is_one_item(hub, monkeypatch, source):
    path = _document(hub, 50, "report.txt")
    for day, limit in ((1, "item_bytes = 10"), (2, "items_per_day = 0"), (3, "items_per_day = 0")):
        _day(monkeypatch, f"2031-04-0{day}")
        _set_limits(hub, f"[limits]\n{limit}")
        tools.file(path, "demo", who="ada", source=source)
        said = tools.usage("demo")
        assert len(said["refused"]) == said["total"]["refused"] == 1
    assert tools.usage("demo", since="2031-04-02")["total"] == {"refused": 1}
    _set_limits(hub, "[limits]\nitems_per_day = 0")
    Path(path).write_text("y" * 50, encoding="utf-8")  # another one, as long, that was read
    tools.file(path, "demo", who="ada", source=source)
    assert tools.usage("demo")["total"]["refused"] == 2


def test_a_new_unread_refusal_passes_for_one_of_its_size_again(hub, monkeypatch):
    def comes(day, text, limits=""):
        _day(monkeypatch, f"2031-04-{day:02}")
        _set_limits(hub, limits)
        done = _upload(hub, text)
        for ask in done.get("decisions", []):
            assert tools.answer(ask["key"], "yes", "demo")["ok"]
        return bool(done.get("decisions"))

    comes(1, "Rye costs 4", "[limits]\nitem_bytes = 5")
    assert [comes(day, f"Rye costs {day + 2}") for day in (2, 3, 4)] == [False, True, False]
    comes(5, "Rye costs 7", "[limits]\nitem_bytes = 5")
    assert [comes(day, f"Rye costs {day + 1}") for day in (6, 7, 8)] == [True, True, False]


def test_what_is_refused_again_after_the_text_that_stands_is_the_last_word(hub, monkeypatch):
    def comes(day, text, limits=""):
        _day(monkeypatch, f"2031-04-0{day}")
        _set_limits(hub, limits)
        return _upload(hub, text)

    comes(1, "Rye costs 4", "[limits]\nitems_per_day = 0")
    comes(2, "Rye costs 4")
    comes(3, "Rye costs 50", "[limits]\nitem_bytes = 5")
    comes(4, "Rye costs 4")  # its source says it again, and then the other one again
    comes(5, "Rye costs 50", "[limits]\nitems_per_day = 0")
    done = comes(6, "Rye costs 50")
    assert "supersedes" in done["text"] and "decisions" not in done
