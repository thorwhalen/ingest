"""An answered ask is settled by what the answer says: a yes alone is done, anything else is only told."""

import json

import pytest

from ingest import tools
from ingest.gate import Proposal, decide, said_only_yes, said_yes_or_no
from ingest.report import render_digest

ASKED = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="bake on Sundays",
                 target_kind="decision", entrenched=True, confidence=0.9)


def _settled(answer, proposal=ASKED, state="answered"):
    (d,) = decide([proposal], asked={ASKED.key: {"state": state, "answer": answer}})
    return d


@pytest.mark.parametrize("answer", ["yes", "Yes.", "y", "**yes**.", "YES!", "\u201cyes\u201d"])
def test_a_yes_alone_is_done(answer):
    d = _settled(answer)
    assert d.mode == "act" and repr(answer) in d.notes[0]


@pytest.mark.parametrize("answer", [
    "no", "No, keep Saturdays", "n", "not now", "only the date, not the day", "no problem, go ahead", "",
    "Yes, but only the title", "yes, except the date", "Yes (for now)", "Yes. No wait, no.", "yes please",
    None, 3, ["yes"],
])
def test_anything_but_a_yes_alone_is_told_and_not_done(answer):
    d = _settled(answer)
    assert d.mode == "digest"
    assert repr(answer) in d.notes[0] or repr(str(answer)) in d.notes[0]


def test_a_yes_with_conditions_says_so():
    assert "apply only what it allows" in _settled("yes, only the date").notes[0]
    assert "not to apply" in _settled("no").notes[0]


@pytest.mark.parametrize("answer", ["ok", "go ahead", "yep", "yes please", "Yes \U0001f44d"])
def test_an_answer_read_as_neither_is_not_told_as_a_no(answer):
    note = _settled(answer).notes[0]
    assert "not to apply" not in note and "not read as a yes or a no" in note


def test_a_yes_never_makes_more_of_a_candidate_even_one_that_sends():
    for flag in ("sends", "deletes", "money"):
        p = Proposal(verb="new", target="notes/plan.md", summary="x", candidate=True, key=ASKED.key, **{flag: True})
        assert decide([p])[0].mode == "ask"
        assert _settled("yes", p).mode == "digest"


@pytest.mark.parametrize("verb", ["extends", "new", "refines", "confirms"])
def test_a_refused_change_is_not_done_under_another_verb_or_target(verb):
    again = Proposal(verb=verb, target="notes/plan.md", summary="Sundays too", key=ASKED.key)
    assert decide([again])[0].mode == "act"  # unknown to the ledger, the rule would do it
    for state, answer in (("answered", "no"), ("open", ""), ("expired", ""), ("answered", "yes, the date only")):
        d = _settled(answer, again, state)
        assert d.mode == "digest" and d.notes, (state, answer)
    assert _settled("yes", again).mode == "act"


def test_a_yes_never_makes_more_of_what_the_rule_only_tells():
    told = Proposal(verb="new", target="notes/plan.md", summary="a hunch", candidate=True, key=ASKED.key)
    assert _settled("yes", told).mode == "digest"


def test_the_digest_says_what_the_owner_answered_beside_what_was_done():
    done, refused = _settled("yes"), _settled("no, keep Saturdays")
    text = render_digest(profile="demo", filed=[], decisions=[done, refused])
    done_part = text.split("## Done", 1)[1].split("##", 1)[0]
    told_part = text.split("## To know", 1)[1]
    assert "'yes'" in done_part and "keep Saturdays" not in done_part
    assert "no, keep Saturdays" in told_part


@pytest.mark.parametrize(("reply", "said"), [
    ("yes", "yes"), ("No.", "no"), ("no, thanks", "no"), ("YES - go", "yes"), ("Yes\u2014go", "yes"),
    ("yes\u2026", "yes"), ("\u201cno\u201d", "no"),
    ("no problem, go ahead", None), ("No. 2 is new", None), ("maybe", None), ("", None), (None, None),
])
def test_said_yes_or_no(reply, said):
    assert said_yes_or_no(reply) == said


def test_said_only_yes():
    assert [said_only_yes(r) for r in ("yes", "Yes!!", "y", "yes, go", "no", "yes yes")] == [
        True, True, True, False, False, False]


PROFILE = """
name = "demo"
[raw]
path = "comms"
[[knowledge]]
path = "docs/decisions"
kind = "decision"
entrenched = true
"""


@pytest.fixture
def hub(tmp_path, monkeypatch):
    (tmp_path / "demo.toml").write_text(PROFILE)
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    return tmp_path


def _gate(proposal):
    (d,) = tools.gate(json.dumps([proposal]), "demo")["decisions"]
    return d


def test_through_the_commands_a_no_stays_a_no(hub):
    change = {"verb": "contradicts", "target": "docs/decisions/0003.md", "summary": "bake on Sundays",
              "confidence": 0.9}
    first = _gate(change)
    assert first["mode"] == "ask"
    key = next(iter(tools.asks("demo")["asks"]))
    said = tools.answer(key, "no, keep Saturdays", "demo")
    assert said["ok"] and "only tells" in said["summary"]
    assert _gate(change)["mode"] == "digest"
    assert _gate({**change, "verb": "extends", "target": "notes/plan.md", "key": key})["mode"] == "digest"
    assert "yes alone" in tools.answer(key, "yes, update it", "demo")["summary"]
    assert _gate(change)["mode"] == "digest"
    assert "does this change" in tools.answer(key, "yes", "demo")["summary"]  # a yes may correct an earlier no
    assert _gate(change)["mode"] == "act"
