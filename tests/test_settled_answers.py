"""An answered ask is settled by what the answer says: a plain yes is done, anything else is only told."""

import json

import pytest

from ingest import tools
from ingest.gate import Proposal, decide, read_answer, said_yes_or_no
from ingest.report import render_digest

ASKED = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="bake on Sundays",
                 target_kind="decision", entrenched=True, confidence=0.9)


def _settled(answer, proposal=ASKED, state="answered"):
    (d,) = decide([proposal], asked={ASKED.key: {"state": state, "answer": answer}})
    return d


#: Replies that are a plain yes to the asked change: done.
PLAIN_YES = [
    "yes", "Yes.", "y", "**yes**.", "YES!", "\u201cyes\u201d", "yes please", "Yes, update it", "yes, do it", "ok",
    "OK, go ahead", "okay", "sure", "Sure, go ahead", "go ahead", "no problem, go ahead", "No problem", "yep",
    "yeah, do it", "Yes thanks", "Yes \U0001f44d", "Yes!\nThanks", "sounds good", "of course", "please do",
    "yes, apply it", "Approved.", "agreed", "\U0001f44d", "alright", "LGTM", "accepted", "yes \u2705",
    "Yes \U0001f44d\U0001f3fd", "yes :)", "ok :-)", "ok :):)",
]
#: Replies that limit, change, refuse or do not say: told with their words, never done.
TOLD = [
    "no", "No, keep Saturdays", "n", "not now", "only the date, not the day", "", "Yes, but only the title",
    "yes, except the date", "Yes (for now)", "Yes. No wait, no.", "yes, but from March", "yes, on 2031-04-01",
    "yes, ask Ada first", "Yes, only on the shared page", "ok, but not the title", "sure, later", "yes, wait",
    "yes if the supplier agrees", "yes, but keep the old text", "don't", "maybe", "ja", "nope",
    "yes, instead write May", "go ahead with the title only", "please", None, 3, ["yes"],
    "Do it?", "ok?", "yes?", "No problem?", "sure \U0001f644", "fine \U0001f644", "Yes \U0001f44e", "ok \u270b",
    "sure...", "great\u2026", "confirm the change", "approve", "ok so so", "do this and that", "Do not update",
    "OK no thanks", "Fine, no", "No problem, keep it", "Sure, not now", "\U0001f64f",
    "ok :(", "yes :(", "sure :-(", "fine ):", "ok :'(", "ok -_-", "sure ;_;", "yes ;)", "ok :((", "ok..", "yes. . .",
    "ok\uff1f", "\u00bfok", "ok ._.", "ok -.-", "ok ;-;", "ok ,_,", "ok '_'", "ok : (", "ok :- (", "ok (;", "ok ;;",
    "ok '-'", "(no) yes",
]


def test_plain_yeses_are_done_and_the_rest_told_a_wrong_done_weighing_most():
    wrong_done = [a for a in TOLD if _settled(a).mode == "act"]
    wrong_told = [a for a in PLAIN_YES if _settled(a).mode != "act"]
    cost = 5 * len(wrong_done) + len(wrong_told)  # doing what was limited or refused costs most
    assert cost == 0, (wrong_done, wrong_told)
    assert all(repr(a) in _settled(a).notes[0] for a in PLAIN_YES)


@pytest.mark.parametrize("answer", TOLD)
def test_what_is_told_carries_the_answer(answer):
    d = _settled(answer)
    assert d.mode == "digest" and (repr(answer) in d.notes[0] or repr(str(answer)) in d.notes[0])


def test_each_kind_of_answer_is_told_in_its_own_words():
    assert "apply only what it allows" in _settled("yes, only the date").notes[0]
    assert "apply only what it allows" in _settled("ok, but not the title").notes[0]
    assert read_answer("yes :)") == "yes" and read_answer("ok\uff1f") == "unclear"
    assert "not to apply" in _settled("no").notes[0]
    for answer in ("maybe", "ja", "\U0001f64f", None, "Do not update", "OK no thanks", "Fine, no", "ok?"):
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
    for state, answer in (("answered", "no"), ("open", ""), ("expired", ""), ("answered", "yes, the date only"), ("answered", "ok, but later")):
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


def test_read_answer():
    assert [read_answer(r) for r in ("yes", "Yes, update it", "yes, only the date", "No, thanks", "maybe", "")] == [
        "yes", "yes", "limited", "no", "unclear", "unclear"]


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
    assert "a plain yes" in tools.answer(key, "yes, but only from May", "demo")["summary"]
    assert _gate(change)["mode"] == "digest"
    assert "does this change" in tools.answer(key, "yes, update it", "demo")["summary"]  # a yes may correct a no
    assert _gate(change)["mode"] == "act"
