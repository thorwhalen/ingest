"""An answered ask is settled by what the answer says: a yes is done, anything else is only told."""

import pytest

from ingest.gate import Proposal, decide, said_yes_or_no
from ingest.report import render_digest

ASKED = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="bake on Sundays",
                 target_kind="decision", entrenched=True, confidence=0.9)


def _settled(answer):
    (d,) = decide([ASKED], asked={ASKED.key: {"state": "answered", "answer": answer}})
    return d


@pytest.mark.parametrize("answer", ["yes", "Yes, update it", "y", "**yes**."])
def test_a_yes_is_done(answer):
    d = _settled(answer)
    assert d.mode == "act" and answer in d.notes[0]


@pytest.mark.parametrize("answer", ["no", "No, keep Saturdays", "n", "not now", "only the date, not the day",
                                    "no problem, go ahead", ""])
def test_anything_but_a_yes_is_told_and_not_applied(answer):
    d = _settled(answer)
    assert d.mode == "digest"
    assert repr(answer) in d.notes[0]


def test_the_digest_says_what_the_owner_answered_beside_what_was_done():
    done, refused = _settled("yes, from March"), _settled("no, keep Saturdays")
    text = render_digest(profile="demo", filed=[], decisions=[done, refused])
    done_part = text.split("## Done", 1)[1].split("##", 1)[0]
    told_part = text.split("## To know", 1)[1]
    assert "yes, from March" in done_part and "keep Saturdays" not in done_part
    assert "no, keep Saturdays" in told_part


@pytest.mark.parametrize(("reply", "said"), [
    ("yes", "yes"), ("No.", "no"), ("no, thanks", "no"), ("YES - go", "yes"),
    ("no problem, go ahead", None), ("No. 2 is new", None), ("maybe", None), ("", None),
])
def test_said_yes_or_no(reply, said):
    assert said_yes_or_no(reply) == said
