# SPDX-License-Identifier: MIT
"""End-to-end tests of ingest's deterministic half, offline, on invented material only."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ingest import guard, tools
from ingest.gate import Proposal, decide
from ingest.items import Item
from ingest.record import file_item, iter_records, read_record, verify

PROFILE = """
name = "demo"
[raw]
path = "comms"
commit = true
never_commit = ["recording*"]
also_read_schemas = ["bakery.visit-record/1"]
retention = "seven-years"
[[knowledge]]
path = "docs/decisions"
kind = "decision"
entrenched = true
[[knowledge]]
path = "shared"
kind = "kb"
audience = "shared"
[gate]
max_asks = 2
[watch]
refs = ["github:example/demo"]
every = "2h"
integrate_every = "1d"
"""


def _work_item(mid, text, sent):
    return {
        "key": f"ingest-demo/demo/{mid}",
        "context": "demo",
        "subscription": "demo",
        "message": {
            "id": mid,
            "conversation": {"ref": "fake:example/demo"},
            "author": {"handle": "ada", "channel": "fake"},
            "sent_at": sent,
            "text": text,
            "url": f"https://example.org/{mid}",
        },
    }


OVEN = _work_item("m1", "The oven arrives Monday.", "2031-03-04T09:30:00Z")
WORK_ITEMS = {"rule": {"name": "ingest-demo"}, "items": [OVEN]}


def _take(profile, payload, **kw):
    return tools.take(profile, payload=json.dumps(payload), **kw)


@pytest.fixture
def hub(tmp_path, monkeypatch):
    (tmp_path / "demo.toml").write_text(PROFILE)
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(guard, "check_commit_place", lambda path: "PRIVATE")
    return tmp_path


def test_take_files_once_and_indexes(hub):
    first = _take("demo", WORK_ITEMS)
    assert first["ok"] and first["records"][0]["_created"]
    rid = first["records"][0]["id"]
    assert rid == "20310304__the-oven-arrives-monday"
    folder = hub / "comms" / rid
    assert json.loads((folder / "message.json").read_text())["text"] == "The oven arrives Monday."
    assert read_record(rid, store={f"{rid}/record.yaml": (folder / "record.yaml").read_bytes()})["retention"] == "seven-years"
    assert "20310304" in (hub / "comms" / "INDEX.md").read_text()
    assert not _take("demo", WORK_ITEMS)["records"][0]["_created"]
    assert tools.pending("demo")["records"][0]["id"] == rid


def test_changed_message_supersedes_and_leaves_pending(hub):
    old = _take("demo", WORK_ITEMS)["records"][0]["id"]
    edited = json.loads(json.dumps(WORK_ITEMS))
    edited["items"][0]["message"]["text"] += " (edited)"
    new = _take("demo", edited)["records"][0]
    assert new["_created"] and new["supersedes"] == old
    assert [r["id"] for r in tools.pending("demo")["records"]] == [new["id"]]
    assert "superseded by" in (hub / "comms" / "INDEX.md").read_text()


def test_files_with_the_same_name_do_not_supersede(hub, tmp_path):
    for n, word in enumerate(["flour", "sugar"]):
        d = tmp_path / f"batch{n}" / "notes"
        d.mkdir(parents=True)
        (d / "list.md").write_text(word)
        assert not tools.file(str(d), "demo", title=f"List {word}", sent="2031-03-05")["records"][0]["supersedes"]


def test_never_commit_parts_and_their_words_stay_out_of_git(hub, tmp_path):
    visit = tmp_path / "visit"
    visit.mkdir()
    (visit / "notes.md").write_text("notes")
    (visit / "recording #1.txt").write_text("the secret recipe")
    record = tools.file(str(visit), "demo", kind="meeting", title="The secret recipe call", sent="2031-03-05")["records"][0]
    rid = record["id"]
    assert "secret" not in rid and "secret" not in record["title"]
    assert (hub / "comms" / rid / ".gitignore").read_text().strip() == "/recording\\ \\#1.txt"
    committed = [p for p in (hub / "comms").rglob("*") if p.is_file() and p.name != "recording #1.txt"]
    assert not any("secret" in p.read_text(errors="ignore") for p in committed)


def test_commit_place_must_be_private(hub, monkeypatch):
    def public(path):
        raise guard.UnsafePlace("public repository")

    monkeypatch.setattr(guard, "check_commit_place", public)
    out = _take("demo", WORK_ITEMS)
    assert not out["ok"] and out["error_kind"] == "unsafe_place"
    assert not (hub / "comms").exists()


def test_check_commit_place_fails_closed(tmp_path):
    with pytest.raises(guard.UnsafePlace):
        guard.check_commit_place(tmp_path, visibility=lambda p: "PUBLIC")
    assert guard.check_commit_place(tmp_path, visibility=lambda p: "PRIVATE") == "PRIVATE"
    with pytest.raises(guard.UnsafePlace):
        guard.github_visibility(tmp_path)  # not a git repository


def test_uncommitted_place_is_ignored_by_git(tmp_path, monkeypatch):
    (tmp_path / "loose.toml").write_text('name = "loose"\n[raw]\npath = "raw"\n')
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    assert _take("loose", WORK_ITEMS)["ok"]
    assert (tmp_path / "raw" / ".gitignore").read_text().splitlines()[-1] == "*"


def test_fixity(hub):
    rid = _take("demo", WORK_ITEMS)["records"][0]["id"]
    assert tools.verify("demo")["ok"]
    (hub / "comms" / rid / "message.md").write_text("tampered")
    v = tools.verify("demo")
    assert not v["ok"] and v["changed"] == {rid: ["message.md"]}


def test_status_edit_and_index(hub):
    rid = _take("demo", WORK_ITEMS)["records"][0]["id"]
    assert tools.edit(rid, "display name corrected in a copy", "demo")["ok"]
    out = tools.status(rid, "integrated", "demo", into="docs/notes/x.md", outstanding="ask about the fridge")
    assert out["integration"]["status"] == "integrated"
    assert tools.pending("demo")["records"] == []
    assert "ask about the fridge" in (hub / "comms" / "INDEX.md").read_text()


def test_gate_asks_once_caps_and_settles(hub):
    rid = _take("demo", WORK_ITEMS)["records"][0]["id"]
    proposals = [
        {"verb": "contradicts", "target": "docs/decisions/0001.md", "summary": "launch moved to March",
         "confidence": 0.9, "weight": "high", "proposed": "launch in March"},
        {"verb": "extends", "target": "shared/spec.md", "summary": "add the new menu"},  # no audience given
        {"verb": "new", "target": "docs/notes/oven.md", "summary": "record the supplier call"},
        {"verb": "contradicts", "target": "docs/notes/old.md", "summary": "weak hunch", "confidence": 0.2},
        {"verb": "supersedes", "target": "docs/decisions/0002.md", "summary": "old rule", "confidence": 0.6, "weight": "low"},
    ]
    proposals.append({"verb": "confirms", "target": str(hub / "docs" / "notes" / "x.md"), "summary": "said again"})
    findings = json.dumps({"record": rid, "proposals": proposals})
    out = tools.gate(findings, "demo")
    assert str(hub) not in out["text"] and "`docs/notes/x.md`" in out["text"]  # no local path in a digest
    modes = {d["summary"]: d["mode"] for d in out["decisions"] if d["summary"] != "said again"}
    assert modes == {"launch moved to March": "ask", "add the new menu": "ask", "record the supplier call": "act",
                     "weak hunch": "digest", "old rule": "digest"}
    digest = Path(out["digest"])
    assert digest.read_text().startswith("# Ingest digest: demo")
    if sys.platform != "win32":
        assert oct(digest.stat().st_mode)[-3:] == "600"
    asks = tools.asks("demo")["asks"]
    assert len(asks) == 2
    again = tools.gate(findings, "demo")
    assert [d["summary"] for d in again["decisions"] if d["mode"] == "ask"] == ["old rule"]
    launch = next(k for k, v in asks.items() if v["proposal"]["summary"] == "launch moved to March")
    assert tools.answer(launch, "yes, update it", "demo")["ok"]
    reworded = [dict(proposals[0], summary="the launch date changed")]
    third = tools.gate(json.dumps({"record": rid, "proposals": reworded}), "demo")["decisions"][0]
    assert third["mode"] == "act" and "settled" in third["notes"][0]  # same change, other words: not asked again


def test_gate_rules():
    assert decide([Proposal(verb="new", target="x", summary="send it", sends=True)])[0].mode == "ask"
    assert decide([Proposal(verb="refines", target="d", summary="n", target_kind="decision")])[0].mode == "digest"
    assert decide([Proposal(verb="new", target="s", summary="a skill", target_kind="skill")])[0].mode == "digest"
    with pytest.raises(ValueError):
        Proposal(verb="rewrite", target="x", summary="y")
    for verb in ("confirms", "noop"):  # nothing is ever written to a shared place without a yes
        assert decide([Proposal(verb=verb, target="kb/q.md", summary="answered", audience="shared")])[0].mode == "digest"


def test_other_schemas_are_read_only_when_named():
    store = {"20310301__visit/record.yaml": b"schema: bakery.visit-record/1\ntitle: A visit\ndate: 2031-03-01\n"}
    file_item(Item(source="x", parts={"a.md": "b"}, title="New", sent="2031-03-02T00:00:00Z"), store=store)
    assert [r["id"] for r in iter_records(store=store)] == ["20310302__new"]
    named = [r["id"] for r in iter_records(store=store, also_read=("bakery.visit-record/1",))]
    assert named == ["20310301__visit", "20310302__new"]
    assert verify("20310301__visit", store=store) == []


def test_take_one_thread_and_a_fuller_thread_supersedes(hub):
    fridge = _work_item("m2", "The fridge waits.", "2031-03-04T09:35:00Z")
    first = _take("demo", {"items": [OVEN, fridge]}, one=True, title="Kitchen deliveries")["records"][0]
    assert first["kind"] == "thread" and first["id"] == "20310304__kitchen-deliveries"
    thread = (hub / "comms" / first["id"] / "thread.md").read_text()
    assert thread.index("oven") < thread.index("fridge")
    later = _work_item("m3", "The mixer is late.", "2031-03-04T10:00:00Z")
    fuller = _take("demo", {"items": [OVEN, fridge, later]}, one=True, title="Kitchen deliveries")["records"][0]
    assert fuller["supersedes"] == first["id"]


def test_watch_plan_and_show(hub):
    out = tools.watch_plan("demo")
    assert out["commands"][0] == "correspond subscribe github:example/demo --context demo"
    agent = next(c for c in out["commands"] if c.startswith("whenthen add integrate-demo --agent"))
    assert "--agent-tools" in agent and "--machine" not in agent
    shown = tools.show("demo")
    assert [k["kind"] for k in shown["knowledge"]] == ["decision", "kb"]


def test_cli_take_from_stdin(tmp_path):
    (tmp_path / "loose.toml").write_text('name = "loose"\n[raw]\npath = "raw"\n')
    env = {"INGEST_PROFILES": str(tmp_path), "INGEST_DATA_DIR": str(tmp_path / "state"), "PATH": ""}
    run = subprocess.run([sys.executable, "-m", "ingest", "take", "loose"],
                         input=json.dumps(WORK_ITEMS), capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stderr
    assert "1 new record" in run.stdout
    bad = subprocess.run([sys.executable, "-m", "ingest", "pending", "nope"], capture_output=True, text=True, env=env)
    assert bad.returncode == 1


def _file(folder, name, text, **kw):
    """File one invented document, as if it came from ``source``."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    return tools.file(str(folder / name), "demo", sent="2031-03-05", **kw)


def _integrated(hub):
    record = _file(hub / "a", "price-list.csv", "rye,4", source="upload:1", title="Prices")["records"][0]["id"]
    tools.status(record, "integrated", "demo", into="kb/prices.md")
    return record


def _files(hub):
    return sorted(p.relative_to(hub).as_posix() for p in (hub / "comms").rglob("*") if p.is_file())


def test_identical_material_is_filed_once_and_integrated_again_only_on_a_yes(hub):
    record = _integrated(hub)
    before = _files(hub)
    out = _file(hub / "b", "same prices.csv", "rye,4", source="upload:2")
    assert _files(hub) == before and not out["records"][0]["_created"]
    [ask] = tools.asks("demo")["asks"].items()
    assert ask[1]["record"] == record and ask[1]["default"] == "do not integrate it again"
    assert 'upload:2 ("same prices") is identical to "Prices" of 2031-03-05' in Path(out["digest"]).read_text()
    assert not tools.pending("demo")["records"]
    # the same arrival again (a rule that runs twice) says nothing new
    _file(hub / "b", "same prices.csv", "rye,4", source="upload:2")
    noted = read_record(record, store=_comms(hub))["received_again"]
    assert [n["source"]["ref"] for n in noted] == ["upload:2"] and len(tools.asks("demo")["asks"]) == 1
    # yes: back among those to integrate, with where it went the first time
    assert "to integrate again" in tools.answer(ask[0], "Yes, please", "demo")["summary"]
    [row] = tools.pending("demo")["records"]
    assert row["id"] == record and row["integration"]["into"] == ["kb/prices.md"]
    # that yes was for that copy: the next one is asked about again
    tools.status(record, "integrated", "demo")
    _file(hub / "c", "prices.csv", "rye,4", source="upload:3")
    [again] = tools.asks("demo")["asks"]
    assert again != ask[0] and not tools.pending("demo")["records"]


def _comms(hub):
    return {p.relative_to(hub / "comms").as_posix(): p.read_bytes() for p in (hub / "comms").rglob("*") if p.is_file()}


def test_a_no_about_a_duplicate_stands_for_later_copies(hub):
    _integrated(hub)
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    [key] = tools.asks("demo")["asks"]
    assert "not integrated again" in tools.answer(key, "no", "demo")["summary"]
    out = _file(hub / "c", "p.csv", "rye,4", source="upload:3")
    assert "digest" not in out and out["decisions"][0]["mode"] != "ask"
    assert not tools.asks("demo")["asks"] and not tools.pending("demo")["records"]


def test_a_duplicate_of_what_is_still_to_integrate_is_only_noted(hub):
    record = _file(hub / "a", "p.csv", "rye,4", source="upload:1")["records"][0]["id"]
    out = _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    assert "received again" in out["text"] and not tools.asks("demo")["asks"]
    assert [r["id"] for r in tools.pending("demo")["records"]] == [record]


def test_only_a_whole_intact_copy_counts_as_a_duplicate(hub):
    record = _integrated(hub)
    # one file more: there is something new in it
    more = hub / "more"
    _file(more, "a.csv", "rye,4", source="upload:2")
    (more / "b.csv").write_text("spelt,5", encoding="utf-8")
    assert tools.file(str(more), "demo", source="upload:3")["records"][0]["_created"]
    # empty files are all alike
    for n in (4, 5):
        assert _file(hub / str(n), "empty.txt", "", source=f"upload:{n}")["records"][0]["_created"]
    # a source that now says what another one says has changed: that is news
    _file(hub / "d", "d.csv", "oats,3", source="doc:9")
    changed = _file(hub / "d", "d.csv", "rye,4", source="doc:9")["records"][0]
    assert changed["_created"] and changed["_superseded"]
    # the copies held are damaged or gone: the new one is kept
    for held in (hub / "comms").rglob("*.csv"):
        held.write_text("damaged", encoding="utf-8")
    assert _file(hub / "e", "p.csv", "rye,4", source="upload:6")["records"][0]["_created"]
    assert tools.verify("demo")["changed"][record] == ["price-list.csv"]


def test_what_was_superseded_before_anybody_integrated_it_waits_again(hub):
    old = _file(hub / "a", "p.csv", "rye,4", source="doc:1")["records"][0]["id"]
    new = _file(hub / "a", "p.csv", "rye,5", source="doc:1")["records"][0]["id"]
    assert _pending_ids(hub) == [new]
    for _ in range(2):  # and a retry changes nothing
        out = _file(hub / "b", "p.csv", "rye,4", source="email:9")
        assert "decisions" not in out and "superseded_by" not in out["records"][0]
        assert set(_pending_ids(hub)) == {old, new} and not tools.asks("demo")["asks"]
    assert "email:9 sent it too" in str(_history(hub, old))


def test_a_yes_keeps_what_was_outstanding_and_an_empty_one_clears_it(hub):
    record = _integrated(hub)
    tools.status(record, "integrated", "demo", outstanding="ask Ada for the signed copy")
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    [key] = tools.asks("demo")["asks"]
    tools.answer(key, "yes", "demo")
    left = tools.status(record, "integrated", "demo", into="notes.md")["integration"]
    assert left["outstanding"] == "ask Ada for the signed copy"
    assert not tools.status(record, "integrated", "demo", outstanding="")["integration"]["outstanding"]


def test_a_no_holds_when_another_record_has_the_same_bytes(hub):
    first = _integrated(hub)
    source = "doc:9"
    _file(hub / "d", "d.csv", "oats,3", source=source)
    twin = _file(hub / "d", "d.csv", "rye,4", source=source)["records"][0]["id"]
    tools.status(twin, "integrated", "demo")
    _file(hub / "b", "p.csv", "rye,4", source="email:3")
    [(key, ask)] = tools.asks("demo")["asks"].items()
    tools.answer(key, "no", "demo")
    # the record that was asked about is superseded, by whichever source it came from
    asked = ask["proposal"]["target"]
    where = {first: ("a", "upload:1"), twin: ("d", source)}[asked]
    _file(hub / where[0], "x.csv", "rye,5", source=where[1])
    _file(hub / "c", "p.csv", "rye,4", source="email:4")
    assert not tools.asks("demo")["asks"]


def test_an_emptied_file_is_something_new(hub):
    (hub / "a").mkdir()
    (hub / "a" / "cancelled.csv").write_text("oats,3", encoding="utf-8")
    _file(hub / "a", "orders.csv", "rye,4", source="upload:1")
    tools.file(str(hub / "a"), "demo", source="upload:2")
    (hub / "a" / "cancelled.csv").write_text("", encoding="utf-8")
    assert tools.file(str(hub / "a"), "demo", source="upload:3")["records"][0]["_created"]


def test_each_question_has_its_own_digest(hub, monkeypatch):
    monkeypatch.setattr(tools, "now_iso", lambda: "2031-03-05T10:00:00+00:00")
    title = "Oven delivery and maintenance contract for the bakery, part"
    digests = set()
    for n in "12":
        record = _file(hub / n, "c.txt", f"text {n}", source=f"doc:{n}", title=f"{title} {n}")
        tools.status(record["records"][0]["id"], "integrated", "demo")
        digests.add(_file(hub / f"{n}b", "c.txt", f"text {n}", source=f"email:{n}", title=title)["digest"])
    assert len(digests) == 2


def test_a_yes_brings_back_a_superseded_copy(hub):
    old = _file(hub / "a", "p.csv", "rye,4", source="doc:1")["records"][0]["id"]
    tools.status(old, "integrated", "demo")
    new = _file(hub / "a", "p.csv", "rye,5", source="doc:1")["records"][0]["id"]
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    [(key, ask)] = tools.asks("demo")["asks"].items()
    assert f"superseded by {new}" in ask["proposal"]["why"]
    assert [r["id"] for r in tools.pending("demo")["records"]] == [new]
    tools.answer(key, "yes", "demo")
    assert {r["id"] for r in tools.pending("demo")["records"]} == {old, new}


def test_a_hidden_title_stays_out_of_the_question(hub):
    record = _file(hub / "a", "recording 1.txt", "the secret recipe", source="call:1", title="Secret recipe")
    tools.status(record["records"][0]["id"], "integrated", "demo")
    out = _file(hub / "b", "recording 2.txt", "the secret recipe", source="call:2", title="Secret recipe")
    assert out["decisions"][0]["mode"] == "ask" and "ecret" not in json.dumps(out["decisions"])
    # nor when the copy came under a name the profile does not keep out
    out = _file(hub / "c", "call.txt", "the secret recipe", source="call:3", title="Secret recipe")
    assert "ecret" not in json.dumps(out["records"])


def _history(hub, record):
    return yaml.safe_load((hub / "comms" / record / "record.yaml").read_text(encoding="utf-8"))["history"]


def _pending_ids(hub):
    return [r["id"] for r in tools.pending("demo")["records"]]


def test_what_a_second_source_sent_is_not_lost_when_the_first_one_changes(hub):
    draft = _file(hub / "a", "p.csv", "rye,4", source="doc:1", title="Draft")["records"][0]["id"]
    _file(hub / "b", "signed.csv", "rye,4", source="email:9", title="Signed offer")
    new = _file(hub / "a", "p.csv", "rye,5", source="doc:1", title="Draft v2")["records"][0]["id"]
    assert set(_pending_ids(hub)) == {draft, new}
    [line] = read_record(draft, store=_comms(hub))["received_again"]
    assert (line["title"], line["files"]) == ("Signed offer", ["signed.csv"])


def test_a_rerun_never_asks_about_a_copy_already_dealt_with(hub):
    record = _file(hub / "a", "p.csv", "rye,4", source="upload:1")["records"][0]["id"]
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    tools.status(record, "integrated", "demo")  # it covered both
    assert "decisions" not in _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    _file(hub / "c", "p.csv", "rye,4", source="upload:3")
    [key] = tools.asks("demo")["asks"]
    tools.answer(key, "yes", "demo")
    tools.status(record, "integrated", "demo")
    [again] = _file(hub / "c", "p.csv", "rye,4", source="upload:3")["decisions"]
    assert again["mode"] == "digest" and not tools.asks("demo")["asks"] and not _pending_ids(hub)


def test_a_rerun_files_the_copy_when_the_one_held_is_damaged(hub):
    record = _integrated(hub)
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    (hub / "comms" / record / "price-list.csv").write_text("damaged", encoding="utf-8")
    assert _file(hub / "b", "p.csv", "rye,4", source="upload:2")["records"][0]["_created"]


def test_a_source_that_changes_back_is_filed(hub):
    _integrated(hub)
    for text in ("rye,4", "rye,5"):
        _file(hub / "b", "p.csv", text, source="doc:2")
    back = _file(hub / "b", "p.csv", "rye,4", source="doc:2")["records"][0]
    assert back["_created"] and back["id"] in _pending_ids(hub)


def test_the_reply_about_a_duplicate_is_yes_or_no_and_a_no_can_be_corrected(hub):
    record = _integrated(hub)
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    [key] = tools.asks("demo")["asks"]
    for other in ("go ahead", "No problem, integrate it again", "no objection", "y'all decide", "", "not now", "No. 2 is new", "N.B. ask Ada"):
        assert not tools.answer(key, other, "demo")["ok"] and list(tools.asks("demo")["asks"]) == [key]
    assert tools.answer(key, "no", "demo")["ok"] and not _pending_ids(hub)
    assert tools.answer(key, "**Y**, sorry", "demo")["ok"] and _pending_ids(hub) == [record]
    for late in ("yes", "no"):  # it was acted on already
        assert not tools.answer(key, late, "demo")["ok"]


def test_a_copy_goes_to_the_record_still_to_integrate(hub):
    _integrated(hub)
    _file(hub / "d", "d.csv", "oats,3", source="doc:9")
    changed = _file(hub / "d", "d.csv", "rye,4", source="doc:9")["records"][0]["id"]
    out = _file(hub / "b", "p.csv", "rye,4", source="upload:3")
    assert out["records"][0]["id"] == changed and "decisions" not in out


def test_an_empty_file_with_a_new_name_is_something_new(hub):
    _integrated(hub)
    (hub / "b").mkdir()
    (hub / "b" / "CANCELLED.txt").write_text("", encoding="utf-8")
    _file(hub / "b", "p.csv", "rye,4", source="upload:2")
    assert tools.file(str(hub / "b"), "demo", source="upload:3")["records"][0]["_created"]


def _says(hub, text, sent="", source="doc:1", title="Prices"):
    """One source says ``text``; ``sent`` is the item's own date."""
    (hub / "p.csv").write_text(text, encoding="utf-8")
    return tools.file(str(hub / "p.csv"), "demo", source=source, sent=sent, title=title)


def test_a_source_dated_later_that_goes_back_is_integrated_again(hub):
    first = _says(hub, "rye,4", "2031-03-01")["records"][0]["id"]
    tools.status(first, "integrated", "demo", into="kb/prices.md")
    second = _says(hub, "rye,5", "2031-03-02")["records"][0]["id"]
    out = _says(hub, "rye,4", "2031-03-03")
    assert "back to integrate" in out["text"] and "1 back to integrate" in out["summary"]
    assert not tools.asks("demo")["asks"]
    [row] = tools.pending("demo")["records"]  # and no longer the one the source took back
    assert row["id"] == first and row["integration"]["into"] == ["kb/prices.md"]
    assert f"doc:1 says it again, in place of {second}" in str(_history(hub, first))
    # what it says after that takes the place of the record it went back to
    before = _comms(hub)
    for text, sent in (("rye,4", "2031-03-03"), ("rye,5", "2031-03-02"), ("rye,4", "2031-03-01")):
        _says(hub, text, sent)  # every payload so far, sent again
    assert _comms(hub) == before
    third = _says(hub, "rye,6", "2031-03-04")["records"][0]
    assert third["supersedes"] == first and _pending_ids(hub) == [third["id"]]
    assert _says(hub, "rye,5", "2031-03-05")["records"][0]["_superseded"] == third["id"]
    assert _pending_ids(hub) == [second]


def test_an_old_payload_sent_again_changes_nothing(hub):
    _says(hub, "rye,4", "2031-03-01")
    _says(hub, "rye,5", "2031-03-02")
    before = _comms(hub)
    out = _says(hub, "rye,4", "2031-03-01")
    assert "already filed" in out["text"] and "decisions" not in out
    assert _comms(hub) == before and not tools.asks("demo")["asks"]


@pytest.mark.parametrize("dates", [("", "", ""), ("2031-03-01", "2031-03-01", "2031-03-01"), ("2021-03-01", "", "2021-03-03"), ("2031-03-01", "2031-03-03T09:00:00Z", "2031-03-03")])
def test_when_the_dates_cannot_tell_there_is_one_question(hub, dates):
    first = _says(hub, "rye,4", dates[0])["records"][0]["id"]
    second = _says(hub, "rye,5", dates[1])["records"][0]["id"]
    before = {k: v for k, v in _comms(hub).items()}
    out = _says(hub, "rye,4", dates[2])
    assert out["decisions"][0]["mode"] == "ask" and "did it change back?" in Path(out["digest"]).read_text()
    _says(hub, "rye,4", dates[2])
    [(key, ask)] = tools.asks("demo")["asks"].items()
    assert ask["default"] == f"{second} stands" and _comms(hub) == before
    assert not tools.answer(key, "maybe", "demo")["ok"]
    tools.answer(key, "no", "demo")
    assert _says(hub, "rye,4", dates[2])["decisions"][0]["mode"] == "digest"
    assert _pending_ids(hub) == [second] and _comms(hub) == before
    assert tools.answer(key, "yes, it did", "demo")["ok"] and _pending_ids(hub) == [first]
    # it went on and back again: that is another question
    assert _says(hub, "rye,5", dates[1])["decisions"][0]["mode"] == "ask"


def test_a_yes_comes_too_late_when_the_source_has_moved_on(hub):
    for text in ("rye,4", "rye,5", "rye,4"):
        _says(hub, text)
    [key] = tools.asks("demo")["asks"]
    now = _says(hub, "rye,6")["records"][0]["id"]
    before = _pending_ids(hub)
    assert "nothing changed" in tools.answer(key, "yes", "demo")["summary"]
    assert before == [now] == _pending_ids(hub)


def test_going_back_counts_when_another_source_sent_the_same(hub):
    first = _says(hub, "rye,4", "2031-03-01")["records"][0]["id"]
    _says(hub, "rye,4", "2031-03-01", source="email:9")
    second = _says(hub, "rye,5", "2031-03-02")["records"][0]["id"]
    assert set(_pending_ids(hub)) == {first, second}  # the first is not marked superseded
    _says(hub, "rye,4", "2031-03-03")
    assert _pending_ids(hub) == [first]


def test_the_last_record_of_a_source_is_the_last_filed_not_the_last_by_name(hub):
    _says(hub, "rye,4", "2031-03-01", title="Winter prices")
    second = _says(hub, "rye,5", "2031-03-01", title="Autumn prices")["records"][0]["id"]
    third = _says(hub, "rye,6", "2031-03-01", title="Prices")["records"][0]
    assert third["supersedes"] == second and _pending_ids(hub) == [third["id"]]


def test_an_edited_message_whose_old_payload_comes_again(hub):
    edited = json.loads(json.dumps(OVEN))
    edited["message"].update(text="The oven arrives Tuesday.", edited_at="2031-03-04T11:00:00Z")
    _take("demo", {"items": [OVEN]})
    new = _take("demo", {"items": [edited]})["records"][0]["id"]
    out = _take("demo", {"items": [OVEN]})  # it was sent before the edit
    assert "decisions" not in out and _pending_ids(hub) == [new]


def test_a_record_that_kept_no_edit_time_is_asked_about(hub):
    messages = []
    for day, hour in (("Monday", 10), ("Tuesday", 11)):
        message = json.loads(json.dumps(OVEN))
        message["message"].update(text=f"The oven arrives {day}.", edited_at=f"2031-03-04T{hour}:00:00Z")
        messages.append(message)
        record = _take("demo", {"items": [message]})["records"][0]["id"]
    path = hub / "comms" / record / "record.yaml"
    path.write_text("".join(l for l in path.read_text().splitlines(True) if "edited:" not in l))
    out = _take("demo", {"items": messages[:1]})
    assert out["decisions"][0]["mode"] == "ask" and _pending_ids(hub) == [record]


def test_a_shorter_copy_of_a_thread_changes_nothing(hub):
    later = _work_item("m3", "The mixer is late.", "2031-03-04T10:00:00Z")
    _take("demo", {"items": [OVEN]}, one=True, title="Deliveries")
    fuller = _take("demo", {"items": [OVEN, later]}, one=True, title="Deliveries")["records"][0]["id"]
    out = _take("demo", {"items": [OVEN]}, one=True, title="Deliveries")
    assert "decisions" not in out and _pending_ids(hub) == [fuller]


def test_going_back_cut_short_is_done_by_the_next_run(hub):
    first = _says(hub, "rye,4", "2031-03-01")["records"][0]["id"]
    _says(hub, "rye,5", "2031-03-02")
    store = _comms(hub)

    class Cut(dict):
        def __setitem__(self, k, v):
            if k.startswith(first + "/"):
                raise OSError("disk full")
            super().__setitem__(k, v)

    item = Item(source="doc:1", parts={"p.csv": "rye,4"}, sent="2031-03-03")
    cut = Cut(store)
    with pytest.raises(OSError):
        file_item(item, store=cut)
    store = dict(cut)
    assert file_item(item, store=store).superseded
    assert "superseded_by" not in read_record(first, store=store)


def test_a_no_is_about_that_time_only(hub):
    first = _says(hub, "rye,4", "2031-03-01")["records"][0]["id"]
    second = _says(hub, "rye,5", "2031-03-02")["records"][0]["id"]
    _says(hub, "rye,4")
    [old] = tools.asks("demo")["asks"]
    tools.answer(old, "no", "demo")
    _says(hub, "rye,6", "2031-03-03")
    _says(hub, "rye,5", "2031-03-04")  # back to the second, by its date
    assert _says(hub, "rye,4")["decisions"][0]["mode"] == "ask"
    # and a late yes to the old question does not act on the new one
    assert "nothing changed" in tools.answer(old, "yes", "demo")["summary"] and _pending_ids(hub) == [second]
    [new] = tools.asks("demo")["asks"]
    tools.answer(new, "yes", "demo")
    assert _pending_ids(hub) == [first]


@pytest.mark.parametrize("dated", ["2031-03-02", ""])
def test_the_same_text_dated_later_is_what_the_source_said_last(hub, dated):
    _says(hub, "rye,4", "2031-03-01")
    second = _says(hub, "rye,5", dated)["records"][0]["id"]
    _says(hub, "rye,5", "2031-03-05")
    out = _says(hub, "rye,4", "2031-03-03")  # an older payload that arrives late
    assert "already filed" in out["text"] and "decisions" not in out and _pending_ids(hub) == [second]


def test_questions_over_the_cap_can_still_be_answered(hub):
    def batch(day):
        messages = [_work_item(f"m{n}", f"Oven {n} arrives {day}.", "2031-03-04T09:30:00Z") for n in range(4)]
        return _take("demo", {"items": messages})

    olds = [r["id"] for r in batch("Monday")["records"]]
    batch("Tuesday")
    out = batch("Monday")
    assert [d["mode"] for d in out["decisions"]].count("ask") == 2  # the profile's cap
    open_asks = tools.asks("demo")["asks"]
    assert len(open_asks) == 4
    for key in open_asks:
        assert tools.answer(key, "yes", "demo")["ok"]
    assert sorted(_pending_ids(hub)) == sorted(olds)


def test_no_question_is_left_when_the_batch_settles_it(hub):
    monday, tuesday, friday = (_work_item("m1", f"The oven arrives {d}.", None) for d in ("Monday", "Tuesday", "Friday"))
    for message in (monday, tuesday):
        _take("demo", {"items": [message]})
    out = _take("demo", {"items": [monday, friday]})
    assert "decisions" not in out and _pending_ids(hub) == [out["records"][1]["id"]]


def test_a_record_deleted_by_hand_does_not_make_an_old_one_the_last(hub):
    ids = [_says(hub, f"rye,{n}", f"2031-03-0{n}")["records"][0]["id"] for n in (1, 2, 3, 4)]
    for n, record in enumerate(ids, 1):  # filed within one second here; days apart in life
        path = hub / "comms" / record / "record.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        path.write_text(yaml.safe_dump({**data, "captured": f"2021-03-0{n}T10:00:00Z"}), encoding="utf-8")
    (hub / "comms" / ids[2] / "record.yaml").rename(hub / "gone.yaml")
    assert "back to integrate" in _says(hub, "rye,1", "2031-03-05")["text"]
    before = _comms(hub)
    assert "already filed" in _says(hub, "rye,1", "2031-03-05")["text"] and _comms(hub) == before


def test_after_a_yes_old_payloads_still_change_nothing(hub):
    first = _says(hub, "rye,4", "2031-03-01")["records"][0]["id"]
    second = _says(hub, "rye,5", "2031-03-02")["records"][0]["id"]
    _says(hub, "rye,4")
    [key] = tools.asks("demo")["asks"]
    tools.answer(key, "yes", "demo")
    for text, sent in (("rye,4", "2031-03-01"), ("rye,5", "2031-03-02"), ("rye,5", "2031-03-01")):
        _says(hub, text, sent)
        assert _pending_ids(hub) == [first]
    _says(hub, "rye,5", "2031-03-05")
    assert _pending_ids(hub) == [second]


def test_an_undated_text_is_as_old_as_its_arrival_at_most(hub):
    """All it says is that the source had said it by then: dates before that cannot place it."""
    first, second = (_says(hub, text)["records"][0]["id"] for text in ("rye,4", "rye,5"))
    _says(hub, "rye,5", "2021-03-01")  # an old copy of it does not make it that old
    out = _says(hub, "rye,4", "2021-03-03")
    assert out["decisions"][0]["mode"] == "ask" and _pending_ids(hub) == [second]
    [key] = tools.asks("demo")["asks"]
    tools.answer(key, "no", "demo")
    _says(hub, "rye,4", "2031-03-03")  # it certainly came after: no question, whatever was answered
    assert _pending_ids(hub) == [first]


def test_a_no_after_a_yes_does_not_silence_dated_changes(hub):
    first, second = (_says(hub, text)["records"][0]["id"] for text in ("rye,4", "rye,5"))
    _says(hub, "rye,4")
    [key] = tools.asks("demo")["asks"]
    tools.answer(key, "yes", "demo")
    _says(hub, "rye,4", "2031-03-05")
    assert "decisions" not in _says(hub, "rye,5", "2031-03-02") and _pending_ids(hub) == [first]
    _says(hub, "rye,5", "2031-03-09")
    assert _pending_ids(hub) == [second]


def test_the_cap_holds_for_an_agents_own_questions(hub):
    record = _integrated(hub)
    again = [{"verb": "noop", "target": record, "summary": f"copy {n}", "place": f"line {n}", "duplicate": True} for n in range(4)]
    findings = hub / "findings.json"
    findings.write_text(json.dumps({"record": record, "proposals": again}))
    tools.gate(str(findings), "demo")
    asks = tools.asks("demo")["asks"]
    assert len(asks) == 2
    tools.answer(next(iter(asks)), "yes", "demo")  # whatever it says of a place, it is about the copy
    assert _pending_ids(hub) == [record]
