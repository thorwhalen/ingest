# SPDX-License-Identifier: MIT
"""The knowledge-base lint, on an invented bakery: what each check finds, and what it must leave alone."""

import json

import pytest

from ingest import guard, tools
from ingest.lint import (
    Page,
    check_answered,
    check_behind,
    check_estimates,
    check_specific,
    check_superseded,
    check_unregistered,
    check_unsourced,
    lint_pages,
    parse_question_record,
    parse_register,
)

FACTS = """
# Facts

## The shop

| Id | Fact | Status | Source | Date |
|---|---|---|---|---|
| F01 | ~~The new oven arrives on Monday~~ | superseded by F02 on 2031-03-05 (the supplier moved it) | visit-1 | 2031-03-01 |
| F02 | The new oven arrives on Thursday | stated (ada) | call-2 | 2031-03-05 |
| F03 | The north shop sells 140 loaves a day | documented | ledger | 2031-03-02 |
| E01 | A second oven would pay for itself in 18 months | estimate (from F03) |  | 2031-03-02 |
| F04 | Rye flour keeps for six months | public | leaflet | 2031-03-02 |
| F05 | The café seats 32 people | stated (ada) |  | 2031-03-02 |
"""
QUESTIONS = """
| Id | Question | Asked | To | Status | Answer |
|---|---|---|---|---|---|
| Q01 | Which day are deliveries made to the north shop? | 2031-03-01 | ada | answered | Tuesdays (F06) |
| Q02 | Which day are deliveries made to the south shop? | 2031-03-01 | ada | asked | |
| Q03 | Who signs the flour order? | | ada | half answered | |
"""
facts = parse_register(FACTS, place="facts.md")
questions = parse_register(QUESTIONS, place="questions.md")


def _found(check, text, **kw):
    return [f.proposal for f in check(Page("plan.md", text), **kw)]


def test_the_register_is_read_with_its_statuses():
    assert [r.id for r in facts] == ["F01", "F02", "F03", "E01", "F04", "F05"]
    first = facts[0]
    assert first.is_superseded and first.replaced_by == ["F02"] and "~" not in first.text
    assert [r.id for r in facts if r.is_estimate] == ["E01"]
    assert [r.is_answered for r in questions] == [True, False, False]


def test_escaped_pipes_and_tables_that_are_no_register():
    [row] = parse_register("| Id | Fact | Status |\n|---|---|---|\n| F1 | a \\| b | stated |\n")
    assert row.text == "a | b"
    assert parse_register("| Id | Name |\n|---|---|\n| 1 | x |\n") == []


@pytest.mark.parametrize(
    "text",
    [
        "The new oven arrives on Monday, so hire a van.",
        "- Hire a van for Monday, when the new oven arrives.",
        "| Van | the new oven arrives Monday |",
        "Hire a van [F01].",
    ],
)
def test_the_old_wording_of_a_superseded_fact_is_found(text):
    [p] = _found(check_superseded, "# Plan\n\n" + text, facts=facts)
    assert (p.verb, p.place) == ("supersedes", "line 3")
    assert p.proposed == "The new oven arrives on Thursday [F02]" and "F01" in p.evidence[0]


@pytest.mark.parametrize(
    "text",
    [
        "The new oven arrives on Thursday.",
        "The new oven arrives soon.",  # true of both rows
        "~~The new oven arrives on Monday~~ The new oven arrives on Thursday.",
        "The new oven no longer arrives on Monday.",
        "## History\n\nThe new oven arrives on Monday.",
        "```\nThe new oven arrives on Monday.\n```",
        "The café is closed on Monday.",
        "The new oven arrives on Thursday, not Monday [F02].",
    ],
)
def test_what_is_not_stale_is_left_alone(text):
    assert _found(check_superseded, text, facts=facts) == []


def test_an_estimate_needs_a_word_that_says_so():
    [p] = _found(check_estimates, "A second oven would pay for itself in 18 months.", facts=facts)
    assert p.verb == "refines" and "[E01]" in p.proposed
    [p] = _found(check_estimates, "Buy the second oven [E01].", facts=facts)
    assert p.confidence > 0.9
    for ok in ("We estimate a second oven would pay for itself in 18 months.",
               "A second oven would pay for itself in about 18 months [E01].",
               "Buy the second oven [E01, estimate].",
               "The north shop sells 140 loaves a day [F03]."):
        assert _found(check_estimates, ok, facts=facts) == []


def test_an_answered_question_is_dropped_from_the_to_ask_list():
    page = """
# Call on Friday

## To ask

- Which day are deliveries made to the north shop?
- Which day are deliveries made to the south shop?
- Who signs the flour order?
- [x] Q01

### For ada

- Q01: deliveries

## Notes

- Which day are deliveries made to the north shop?
"""
    found = _found(check_answered, page, questions=questions)
    assert [(p.place, "Tuesdays" in p.proposed) for p in found] == [("line 6", True), ("line 13", True)]


def test_generic_research_holds_nothing_of_the_project():
    page = "Ovens last ten years. The north shop sells 140 loaves a day. Rye flour keeps six months. Ask Ada."
    found = _found(check_specific, page, facts=facts, private_terms=["ada"])
    assert [p.summary for p in found] == [
        "generic research holds F03, a fact of this project", "generic research holds the private term 'ada'"
    ]
    assert _found(check_specific, "Adaptive ovens save energy.", facts=facts, private_terms=["ada", ""]) == []


def test_unknown_ids_and_figures_no_row_holds():
    page = "Sales are up [F99]. See [the note](F98.md) and [F03]. The fryer costs €1,250. It sells 140 loaves."
    ids, figure = _found(check_unregistered, page, facts=facts)
    assert "F99" in ids.summary and "1250" in figure.summary and figure.confidence < 0.5
    dated = "On 2031-03-04 at 9:30 we met in room 4, since 2029. See https://example.org/5555 and `x 777`."
    assert _found(check_unregistered, dated, facts=facts) == []


def test_a_fact_with_no_source_is_named_unless_it_is_an_estimate():
    [f] = check_unsourced(facts)
    assert f.proposal.place == "F05" and f.proposal.target == "facts.md"


def test_the_register_is_behind_only_when_much_newer_material_waits():
    waiting = [{"id": "20310404__call", "sent": "2031-04-04T09:00:00Z"}, {"id": "old", "sent": "2031-03-01"}]
    [f] = check_behind(facts, pending=waiting)
    assert "20310404__call" in f.proposal.proposed and "old" not in f.proposal.proposed
    assert check_behind(facts, pending=waiting, stale_days=60) == []
    assert check_behind([], pending=waiting) == []


def test_a_finding_keeps_its_key_when_lines_move_and_the_page_kind_picks_the_checks():
    text = "The new oven arrives on Monday."
    a, b = (_found(check_superseded, t, facts=facts)[0] for t in (text, "# New top\n\n" + text))
    assert a.key == b.key and a.place != b.place
    assert [f.check for f in lint_pages([Page("r.md", text, kind="research")], facts=facts[:2])] == ["specific"]


def test_a_qna_record_is_a_question_row():
    row = parse_question_record("---\nid: q-001\nquestion: Is it: open?\nstatus: checked\nworking_answer: yes\n---\n")
    assert (row.id, row.text, row.is_answered, row.answer) == ("q-001", "Is it: open?", True, "yes")
    assert parse_question_record("# A page") is None


PROFILE = """
name = "bakery"
[raw]
path = "comms"
commit = true
[[knowledge]]
path = "docs/decisions"
kind = "decision"
[[knowledge]]
path = "kb"
kind = "kb"
[[knowledge]]
path = "kb/facts.md"
kind = "facts"
[[knowledge]]
path = "kb/questions"
kind = "questions"
[[knowledge]]
path = "kb/research"
kind = "research"
[[knowledge]]
path = "shared"
kind = "plan"
audience = "shared"
[lint]
private_terms = ["Ada"]
"""


@pytest.fixture
def bakery(tmp_path, monkeypatch):
    monkeypatch.setenv("INGEST_PROFILES", str(tmp_path))
    monkeypatch.setenv("INGEST_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(guard, "check_commit_place", lambda path: "PRIVATE")
    stale = "The new oven arrives on Monday."
    files = {
        "bakery.toml": PROFILE,
        "kb/facts.md": FACTS,
        "kb/questions/q-001-day.md": "---\nid: q-001\nquestion: Which day are deliveries made to the north shop?\n"
                                     "status: answered\nworking_answer: Tuesdays\n---\n",
        "kb/brief.md": f"# Brief\n\n{stale}\n\n## Open questions\n\n- Which day are north shop deliveries made?\n",
        "kb/log.md": f"- 2031-03-05: {stale} is superseded.\n- {stale}\n",
        "kb/research/ovens.md": "Ada likes deck ovens.\n",
        "docs/decisions/0001.md": stale + "\n",
        "shared/plan.md": stale + "\n",
        "comms/20310301__visit/takeaways.md": stale + "\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_lint_reads_the_profile_and_its_findings_go_through_the_gate(bakery):
    before = {f: f.read_bytes() for f in bakery.rglob("*") if f.is_file()}
    out = tools.lint("bakery")
    assert out["ok"], out
    assert [(p["check"], p["target"]) for p in out["proposals"]] == [
        ("superseded", "kb/brief.md"), ("superseded", "shared/plan.md"), ("answered", "kb/brief.md"),
        ("specific", "kb/research/ovens.md"), ("unsourced", "kb/facts.md"),
    ]
    assert out["counts"]["superseded"] == 2 and "kb/brief.md line 3" in out["text"]
    assert {f: f.read_bytes() for f in bakery.rglob("*") if f.is_file()} == before
    gated = tools.gate(json.dumps(out), "bakery")
    modes = {d["target"]: d["mode"] for d in gated["decisions"] if d["verb"] == "supersedes"}
    assert modes == {"kb/brief.md": "act", "shared/plan.md": "ask"}


def test_lint_says_when_there_is_nothing_to_check_against(bakery):
    (bakery / "empty.toml").write_text('name = "empty"\n[raw]\npath = "comms"\n')
    out = tools.lint("empty")
    assert not out["ok"] and out["error_kind"] == "no_register" and "facts" in out["summary"]


def test_a_bad_lint_setting_is_refused_by_name(bakery):
    path = bakery / "bakery.toml"
    path.write_text(path.read_text() + 'min_overlap = "high"\n')
    out = tools.lint("bakery")
    assert not out["ok"] and "[lint]" in out["summary"]


def test_the_command_prints_findings_and_exits_zero(bakery, capsys):
    from ingest.__main__ import main

    with pytest.raises(SystemExit) as e:
        main(["lint", "bakery", "--json"])
    assert not e.value.code and json.loads(capsys.readouterr().out)["proposals"]
