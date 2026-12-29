"""A trial gate run changes no ask; asks that expire are told in a digest, whichever command expired them."""

import json
from pathlib import Path

import pytest

from ingest import tools
from ingest.profile import load_profile

CHANGE = {"verb": "contradicts", "target": "docs/decisions/0003.md", "summary": "bake on Sundays", "confidence": 0.9}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    (tmp_path / "demo.toml").write_text(
        'name = "demo"\n[raw]\npath = "comms"\n[[knowledge]]\npath = "docs/decisions"\nkind = "decision"\n'
        "[gate]\nask_expiry_days = 0\n"  # an ask expires at the next run
    )
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    return tmp_path


def _ledger():
    return {k: dict(v) for k, v in tools._asks(load_profile("demo")).items()}


def test_a_gate_run_that_writes_nothing_leaves_the_asks_as_they_are(hub):
    assert tools.gate(json.dumps([CHANGE]), "demo")["decisions"][0]["mode"] == "ask"
    before = _ledger()
    assert [v["state"] for v in before.values()] == ["open"]
    trial = tools.gate(json.dumps([CHANGE]), "demo", write=False)
    assert trial["ok"] and "Expired asks" in trial["text"]  # what a real run would expire is shown
    assert _ledger() == before


def test_asks_that_expire_under_the_asks_command_are_told_in_a_digest(hub):
    tools.gate(json.dumps([CHANGE]), "demo")
    out = tools.asks("demo")
    assert [v["state"] for v in _ledger().values()] == ["expired"]
    digest = Path(out["digest"])
    assert "Expired asks" in digest.read_text() and "bake on Sundays" in digest.read_text()
    again = tools.asks("demo")  # nothing more expired: no second digest
    assert "digest" not in again


def test_digests_saved_in_the_same_second_keep_each_other(hub, monkeypatch):
    tools.gate(json.dumps([CHANGE]), "demo")
    monkeypatch.setattr(tools, "now_iso", lambda: "2031-03-04T09:30:00Z")
    told = Path(tools.asks("demo")["digest"])
    after = Path(tools.gate(json.dumps([{**CHANGE, "summary": "another"}]), "demo")["digest"])
    assert told != after and "bake on Sundays" in told.read_text() and "another" in after.read_text()
