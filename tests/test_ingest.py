# SPDX-License-Identifier: MIT
"""End-to-end tests of ingest's deterministic half, offline, on invented material only."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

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
