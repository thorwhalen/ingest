# SPDX-License-Identifier: MIT
"""The knowledge-base lint, on an invented bakery: what each check finds, and what it must leave alone."""

import json

import pytest

from ingest import guard, tools
from ingest.gate import decide
from ingest.kb import Page, Row, holds_facts, parse_question_record, parse_register
from ingest.lint import (
    CHECKS,
    check_answered,
    check_behind,
    check_estimates,
    check_private,
    check_specific,
    check_superseded,
    check_unregistered,
    check_unsourced,
    lint_pages,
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
    assert first.is_superseded and first.replaced_by == ["F2"] and "~" not in first.text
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
        "Hire a van [F01](facts.md#f01).",
        "Hire a van [F01][facts].",
        "Hire a van [see f01].",
        "Hire a van [F-1].",
        "Hire a van, the crane is used to lift it [F01].",
        "Hire a van, since the new\noven arrives on Monday.",
        "The [new oven](o.md) arrives on Monday.",
        "The [new oven][o] arrives on Monday.",
        "The [[new oven]] arrives on Monday.",
        "Run ```bake```: the new oven arrives on Monday.",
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
        "The new oven moves from Monday to Thursday [F01, F02].",
        "The new oven moves from Monday to Thursday.",
        "The new oven will not arrive on Monday.",
        "Ada says the new oven won't arrive Monday.",
        "> The new oven arrives on Monday, she wrote.",
        "<!--\nThe new oven arrives on Monday.\n-->",
        "- run:\n  ```\n  The new oven arrives on Monday.\n  ```",
        "<del>The new oven arrives on Monday.</del>",
        "The new oven does not come on Monday any more [F01].",
        "## History\n\nIt was to be Monday [F01].\n\n[F01]: facts.md#f01",
        "Hire a van [F02].\n\n[^F01]: see the facts register",
        "# Decision log\n\nThe new oven arrives on Monday.",
    ],
)
def test_what_is_not_stale_is_left_alone(text):
    assert _found(check_superseded, text, facts=facts) == []


def test_only_what_changed_is_stale_and_one_shared_word_is_no_match():
    longer = parse_register("""
| Id | Fact | Status |
|---|---|---|
| F1 | The oven arrives on Monday | superseded by F2 |
| F2 | The oven arrives on Thursday with two fitters, a crane and a new chimney | stated |
| F3 | Closed | superseded (moved) |
""")
    assert _found(check_superseded, "The oven arrives soon. We are closed today.", facts=longer) == []


@pytest.mark.parametrize("text, line", [
    ("<!-- a\nb\nc -->\nThe new oven arrives on Monday.", 4),
    ("| Item | Note |\n|---|---|\n| Van | small |\n| Oven | the new oven arrives Monday |", 4),
    ("The new oven arrives on Monday.\n> Good, she said.", 1),
    ("```bake``` is the command.\n\nThe new oven arrives on Monday.\n\n```\nx\n```", 3),
    ("We need a van.\nHire it soon, the new\noven arrives on Monday. Then rest.", 2),
])
def test_a_finding_names_the_line_its_sentence_starts_on(text, line):
    [f] = check_superseded(Page("p.md", text, kind="plan", audience="shared"), facts=facts)
    assert f.proposal.place == f"line {line}"
    assert (f.proposal.target_kind, f.proposal.audience) == ("plan", "shared")


def test_an_estimate_needs_a_word_that_says_so():
    [p] = _found(check_estimates, "A second oven would pay for itself in 18 months.", facts=facts)
    assert p.verb == "refines" and "[E01]" in p.proposed
    [p] = _found(check_estimates, "Buy the second oven [E01].", facts=facts)
    assert p.confidence > 0.9
    for ok in ("We estimate a second oven would pay for itself in 18 months.",
               "A second oven would pay for itself in about 18 months [E01].",
               "Buy the second oven [E01, estimate].",
               "We estimate that\na second oven would pay for itself in 18 months.",
               "## Our estimates\n\n- A second oven would pay for itself in 18 months",
               "A second oven used to pay for itself in 18 months.",
               "A second oven would pay for itself in est. 18 months [E01].",
               "A second oven would pay for itself in c. 18 months [E01].",
               "Buy the second oven: ≈18 months [E01].", "Buy the second oven: 18 months or so [E01].",
               "Buy the second oven: a rough 18 months [E01].", "It is a projection: 18 months [E01].",
               "The north shop sells 140 loaves a day [F03]."):
        assert _found(check_estimates, ok, facts=facts) == []
    for stated in ("A second oven, bought in May, would pay for itself in 18 months.",
                   "Talk about it: a second oven would pay for itself in 18 months."):
        assert len(_found(check_estimates, stated, facts=facts)) == 1


HALLS = parse_register("""
| Id | Fact | Status | Source | Date |
|---|---|---|---|---|
| F1 | ~~The south hall holds 80 visitors~~ | superseded by F2 on 2031-05-02 | a | 2031-04-01 |
| F2 | The south hall holds 60 visitors | documented | b | 2031-05-02 |
| F3 | The north hall holds 80 visitors | documented | b | 2031-05-02 |
| F4 | ~~The loan ends in 2034~~ | superseded by F5 on 2031-05-08 (see F3) | a | 2031-04-01 |
| F5 | ~~The loan ends in 2036~~ | superseded on 2031-05-20 by F6 | b | 2031-05-08 |
| F6 | The loan ends in 2038 | documented | c | 2031-05-20 |
| F7 | ~~The café opens on Sundays~~ | superseded on 2031-05-20 (dropped) | c | 2031-05-08 |
| E1 | The south hall could earn €6,000 a year | estimate |  | 2031-05-01 |
| F8 | The north hall earns €6,000 a year | documented | d | 2031-05-01 |
""", place="facts.md")


def test_a_live_row_that_says_the_same_wins_over_a_stale_or_estimated_one():
    for text in ("The north hall holds 80 visitors [F3].", "The north hall holds 80 visitors."):
        assert _found(check_superseded, text, facts=HALLS) == []
    assert _found(check_estimates, "The north hall earns €6,000 a year.", facts=HALLS) == []
    assert len(_found(check_superseded, "The south hall holds 80 visitors.", facts=HALLS)) == 1
    assert len(_found(check_estimates, "The south hall earns €6,000 a year.", facts=HALLS)) == 1


def test_what_is_proposed_is_what_holds_now_not_a_row_superseded_since():
    [f] = check_superseded(Page("p.md", "The loan ends in 2034."), facts=HALLS)
    assert f.proposal.proposed == "The loan ends in 2038 [F6]" and "F4" in f.proposal.evidence[0]
    [p] = _found(check_superseded, "The café opens on Sundays.", facts=HALLS)
    assert p.proposed.startswith("remove it")
    loop = parse_register("| Id | Fact | Status |\n|---|---|---|\n| F1 | the oven is red | superseded by F2 |\n"
                          "| F2 | the oven is blue | superseded by F1 |\n")
    assert all(p.proposed.startswith("remove it") for p in _found(check_superseded, "The oven is red.", facts=loop))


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

### Already answered

- Q01: deliveries

### What she said

- Q01: Tuesdays, before nine

## Notes

- Which day are deliveries made to the north shop?
"""
    found = _found(check_answered, page, questions=questions)
    assert [(p.place, "Tuesdays" in p.proposed) for p in found] == [("line 6", True), ("line 13", True)]


@pytest.mark.parametrize("item", ["Follow-up to Q01: is it before noon?", "What were the Q01 2031 takings?",
                                  "~~Q01 Which day are deliveries made to the north shop?~~ Tuesdays",
                                  "Which day is the shop closed?",
                                  "Which day are deliveries made to the north shop, and could the driver take the "
                                  "empty crates and the old mixer back to the mill?"])
def test_an_item_that_only_mentions_an_answered_question_stays(item):
    assert _found(check_answered, f"## To ask\n\n- {item}\n", questions=questions) == []


def test_generic_research_holds_nothing_of_the_project():
    page = "Ovens last ten years. The north shop sells 140 loaves a day. Rye flour keeps six months. Buy one [F05]."
    worded, cited = _found(check_specific, page, facts=facts)
    assert worded.summary == "generic research holds F03, a fact of this project"
    assert "F05" in cited.summary
    public = parse_register("| Id | Fact | Status |\n|---|---|---|\n| F1 | Rye keeps for a year | superseded by F2 |\n"
                            "| F2 | Rye keeps for six months | public |\n")
    assert _found(check_specific, "Rye keeps for a year.", facts=public) == []


@pytest.mark.parametrize("text", [
    "Ask Vélia Loaf.", "# How Vélia Loaf bakes\n", "---\ntitle: vélia loaf\n---\n", "<!-- Vélia Loaf -->",
    "`Vélia Loaf`", "```\nVélia Loaf\n```", "https://example.org/vélia-loaf/x", "Ask Vélia\nLoaf.",
    "Ask Vélia\u00a0Loaf.", "_Vélia Loaf_", "Ask Ve\u0301lia Loaf.",
])
def test_a_private_term_is_found_wherever_it_is_in_the_file(text):
    [p] = _found(check_private, text, private_terms=["Vélia Loaf"])
    assert "private term 'Vélia Loaf'" in p.summary and not p.candidate


def test_private_terms_are_whole_words_and_the_file_name_counts():
    assert _found(check_private, "Adaptive ovens. A dome.", private_terms=["ada", "", " "]) == []
    [f] = check_private(Page("kb/research/ada/ovens.md", "Ovens.", name="ada/ovens.md"), private_terms=["Ada"])
    assert f.proposal.current == "kb/research/ada/ovens.md"
    two = _found(check_private, "Ada.\n\nAda.", private_terms=["Ada"])
    assert [p.place for p in two] == ["line 1", "line 3"] and two[0].key != two[1].key
    assert _found(check_private, "Vitamin C is fine.", private_terms=["C++"]) == []
    assert len(_found(check_private, "Written in C++.", private_terms=["C++"])) == 1
    a, b = _found(check_private, "Ada and Bram.", private_terms=["Ada", "Bram"])
    assert a.key != b.key


def test_unknown_ids_and_figures_no_row_holds():
    page = "Sales are up [F99]. See [the note](F98.md) and [F03]. The fryer costs €1,250. It sells 140 loaves."
    ids, figure = _found(check_unregistered, page, facts=facts)
    assert "F99" in ids.summary and "1250" in figure.summary
    [p] = _found(check_unregistered, "The café seats 32 and costs €99,000 a year [F05].", facts=facts)
    assert "99000" in p.summary and "32" not in p.summary
    [p] = _found(check_unregistered, "Buy it [F99](facts.md).", facts=facts)
    assert "F99" in p.summary
    [p] = _found(check_unregistered, "Asked twice [Q77], on [A4] paper.", facts=facts, questions=questions)
    assert "Q77" in p.summary
    for ok in ("On 2031-03-04 at 9:30 we met in room 4, since 2029. See https://example.org/5555 and `x 777`.",
               "12. Buy flour\n13. Bake it", "We met on 14 March 2031, on March 15, and on 03/04/2031.",
               "It meets ISO 9001; see section 4.12 and page 118.", "Sales rose [Q3 2031].", "Deliveries are set [Q01].",
               "It used to cost €77."):
        assert _found(check_unregistered, ok, facts=facts, questions=questions) == []


def test_a_fact_with_no_source_is_named_unless_it_is_an_estimate():
    [f] = check_unsourced(facts)
    assert f.proposal.place == "F05" and f.proposal.target == "facts.md"
    assert check_unsourced(parse_register("| Id | Fact | Status |\n|---|---|---|\n| F1 | a | superseded by F2 |")) == []
    table = "| Id | Fact | Status | Sources |\n|---|---|---|---|\n| F1 | a | stated | {} |\n"
    assert [len(check_unsourced(parse_register(table.format(s)))) for s in ("call-1", "–", "TODO", "n/a")] == [0, 1, 1, 1]


def test_the_register_is_behind_only_when_much_newer_material_waits():
    waiting = [{"id": "20310404__call", "sent": "2031-04-04T09:00:00Z"}, {"id": "old", "sent": "2031-03-01"}]
    [f] = check_behind(facts, pending=waiting)
    assert "20310404__call" in f.proposal.proposed and "old" not in f.proposal.proposed
    assert check_behind(facts, pending=waiting, stale_days=60) == []
    assert check_behind([], pending=waiting) == []
    old_mail = {"id": "mail", "sent": "2031-01-01", "captured": "2031-06-01T08:00:00Z"}
    [g] = check_behind(facts, pending=[*waiting, old_mail])
    assert "mail" in g.proposal.proposed and g.proposal.key == f.proposal.key  # one ask, whatever arrives next


def test_a_finding_keeps_its_key_when_lines_move_and_the_page_kind_picks_the_checks():
    text = "The new oven arrives on Monday."
    a, b = (_found(check_superseded, t, facts=facts)[0] for t in (text, "# New top\n\n" + text))
    assert a.key == b.key and a.place != b.place
    twice = _found(check_superseded, f"{text}\n\n{text}", facts=facts)
    assert len({p.key for p in twice}) == 2


def test_a_settled_answer_never_covers_another_claim_or_another_change():
    text = "The new oven arrives on Monday."
    [asked] = _found(check_superseded, text, facts=facts)
    moved = parse_register(FACTS.replace("arrives on Thursday", "arrives on Friday"))
    others = [
        _found(check_superseded, text, facts=moved)[0],
        _found(check_superseded, "Monday the new oven arrives.", facts=facts)[0],
        check_superseded(Page("brief.md", text), facts=facts)[0].proposal,
        _found(check_specific, text, facts=facts)[0],
    ]
    assert asked.key not in {p.key for p in others}


def test_the_surest_findings_of_a_check_come_first():
    text = "The oven arrives Monday.\n\nHire a van [F01]."
    assert [f.proposal.place for f in lint_pages([Page("p.md", text)], facts=facts[:2])] == ["line 3", "line 1"]


def test_the_page_kind_picks_the_checks():
    text = "The new oven arrives on Monday."
    assert [f.check for f in lint_pages([Page("r.md", text, kind="research")], facts=facts[:2])] == ["specific"]


def test_a_qna_record_is_a_question_row():
    row = parse_question_record("---\nid: q-001\nquestion: Is it: open?\nstatus: checked\nworking_answer: yes\n---\n")
    assert (row.id, row.text, row.is_answered, row.answer) == ("q-001", "Is it: open?", True, "yes")
    assert parse_question_record("# A page") is None
    quoted = parse_question_record('---\nid: "q-001"\nquestion: "Which day?"\nstatus: \'answered\'\n---\n')
    assert quoted.is_answered and (quoted.id, quoted.text) == ("q-001", "Which day?")


TABLE = "| Id | Fact | Status | Source |\n|---|---|---|---|\n"


@pytest.mark.parametrize("text", [
    "| **Id** | **Fact** | **Status** |\n|:--|:-:|--:|\n| F1 | a b | superseded by F2 |",
    "Id | Fact | Status\n---|---|---\nF1 | a b | superseded by F2",
    TABLE + "| F1 | a b | ~~stated~~ superseded by [F2](#f2) (not F9) | s |",
    TABLE + '| <a id="f1"></a>F1 | ~~a b~~ | superseded on 2031-05-02 by f2 | s |',
    TABLE + "| [F1](#f1) | a b | Superseded by F2, on 2031-05-02 | s |",
])
def test_the_ways_a_register_is_written(text):
    [row] = parse_register(text)
    assert (row.id, row.text, row.is_superseded, row.replaced_by) == ("F1", "a b", True, ["F2"])


@pytest.mark.parametrize("status, by", [
    ("stated (ada); superseded by F02 on 2031-03-05", ["F2"]), ("❌ superseded by F-02", ["F2"]),
    ("replaced by F02", ["F2"]), ("SUPERSEDED BY F02", ["F2"]), ("superseded → F02", ["F2"]),
    ("superseded: see F02 and F03", ["F2", "F3"]), ("superseded (see F09)", []),
    ("replaced on 2031-03-05", []), ("replaced 2031-03-05 by F02", ["F2"]), ("replaced -> F02", ["F2"]),
    ("replaced with F02", ["F2"]), ("replaced-by F02", ["F2"]), ("**replaced** by F02", ["F2"]),
    ("2031-03-05 superseded → F02", ["F2"]), ("stated 2031-03-01 superseded 2031-03-05", []),
    ("F01 superseded by F02", ["F2"]),
])
def test_the_ways_a_status_says_superseded(status, by):
    row = Row("F01", "x", status)
    assert row.is_superseded and row.replaced_by == by


def test_statuses_that_only_look_alike():
    for status in ("stated (it superseded F00)", "stated (ada), replaced F01 on 2031-03-05", "stated; superseded F01",
                   "stated (ada); F01 superseded", "not superseded", "to be superseded",
                   "stated; superseded the old F01", "stated; replaced the F-01"):
        assert not Row("F02", "x", status).is_superseded, status
    assert all(Row("F1", "x", s).is_estimate for s in ("our estimate", "rough estimate", "an assumption", "estimated"))
    for status in ("stated, not an estimate", "stated (ada); replaces the estimate E01", "stated, no longer an estimate",
                   "stated; confirms estimate E01", "documented, previously estimated", "not our estimate"):
        assert not Row("F1", "x", status).is_estimate, status
    assert [Row("Q1", "x", s).is_answered for s in ("Answered", "**answered**", "answered in part", "unanswered")] == [
        True, True, False, False]


def test_rows_after_a_blank_line_a_comment_or_a_wrapped_cell_are_read():
    text = TABLE + "| F1 | a | stated | s |\n\n| F2 | b | stated | s |\n<!-- later -->\n| F3 | c\nmore | stated | s |\n| F4 | d | stated | s |\n"
    assert [r.id for r in parse_register(text)] == ["F1", "F2", "F3", "F4"]
    assert parse_register(TABLE + "\nA paragraph.\n\n| F1 | a | stated | s |\n") == []


def test_a_text_with_no_register_and_a_register_with_no_rows():
    assert [(holds_facts(t), parse_register(t)) for t in ("", "\n", "Notes.", TABLE)] == [
        (False, [])] * 3 + [(True, [])]


def test_a_row_with_missing_cells_is_still_a_row():
    [row] = parse_register(TABLE + "| F1 | a b |\n| F2 |\n||\n|\n")[:1]
    assert (row.id, row.text, row.status) == ("F1", "a b", "")
    assert check_unsourced([row])


def test_an_example_table_in_a_code_block_is_no_register():
    assert parse_register(f"```\n{TABLE}| F1 | a | stated | s |\n```") == []


def test_a_candidate_is_told_until_someone_has_read_it():
    [p] = _found(check_superseded, "The new oven arrives on Monday.", facts=facts)
    shared = {**p.to_dict(), "audience": "shared"}
    assert [d.mode for d in decide([p, shared])] == ["digest", "digest"]
    assert [d.mode for d in decide([{**shared, "candidate": False}])] == ["ask"]
    assert [d.mode for d in decide([{**shared, "sends": True}])] == ["ask"]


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
        "kb/money.md": "A second oven would pay for itself in 18 months. The fryer costs €1,250.\n",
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
        ("superseded", "kb/brief.md"), ("superseded", "shared/plan.md"), ("estimate", "kb/money.md"),
        ("answered", "kb/brief.md"), ("specific", "kb/research/ovens.md"), ("unregistered", "kb/money.md"),
        ("unsourced", "kb/facts.md"),
    ]
    assert out["counts"]["superseded"] == 2 and "kb/brief.md line 3" in out["text"]
    assert {f: f.read_bytes() for f in bakery.rglob("*") if f.is_file()} == before

    def modes(proposals):
        gated = tools.gate(json.dumps(proposals), "bakery", write=False)
        return {(d["verb"], d["target"]): d["mode"] for d in gated["decisions"]}

    unread = modes(out["proposals"])
    assert {m for (_, target), m in unread.items() if target not in ("kb/facts.md", "kb/research/ovens.md")} == {"digest"}
    read = modes([{**p, "candidate": False} for p in out["proposals"]])
    assert read["supersedes", "kb/brief.md"] == "act" and read["supersedes", "shared/plan.md"] == "ask"


def test_waiting_records_and_every_setting_reach_the_checks(bakery):
    path = bakery / "bakery.toml"
    facts_md = bakery / "kb/facts.md"
    facts_md.write_text(facts_md.read_text().replace("2031-", "2021-"))
    filed = tools.file(str(bakery / "kb/log.md"), "bakery", title="Waiting")
    assert filed["ok"], filed
    out = tools.lint("bakery")
    assert set(out["counts"]) == set(CHECKS)
    path.write_text(path.read_text() + "min_overlap = 1.0\nstale_days = 100000\n")
    (bakery / "kb/brief.md").write_text("The new oven arrives, on a Monday, in a van.\n\nThe oven comes Monday, new.\n")
    out = tools.lint("bakery")
    assert "behind" not in out["counts"]
    assert [p["place"] for p in out["proposals"] if p["target"] == "kb/brief.md"] == ["line 1"]


def test_a_register_that_cannot_be_read_is_never_a_clean_result(bakery):
    path = bakery / "bakery.toml"
    good = path.read_text()
    path.write_text(good.replace('"kb/facts.md"', '"kb/fact.md"'))
    out = tools.lint("bakery")
    assert not out["ok"] and out["error_kind"] == "not_found" and "kb/fact.md" in out["summary"]
    path.write_text(good.replace('"kb/research"', '"kb/reserch"'))
    assert "kb/reserch" in tools.lint("bakery")["summary"]
    path.write_text(good.replace('kind = "research"', 'kind = "notes"'))
    out = tools.lint("bakery")
    assert not out["ok"] and "private_terms" in out["summary"]
    path.write_text(good + '[[knowledge]]\npath = "kb/log.md"\nkind = "facts"\n')
    out = tools.lint("bakery")  # one register of two is not enough
    assert not out["ok"] and "no fact read from kb/log.md" in out["summary"]
    path.write_text(good.replace('"kb/facts.md"', '"kb/log.md"'))
    out = tools.lint("bakery")
    assert not out["ok"] and "no fact read" in out["summary"]
    path.write_text(good)
    (bakery / "kb/facts.md").write_text("\ufeff" + FACTS[FACTS.index("| Id"):], encoding="utf-8")
    assert tools.lint("bakery")["ok"]
    (bakery / "kb/questions/q-001-day.md").write_text("nothing yet")
    assert "no question read" in tools.lint("bakery")["summary"]


def test_a_question_table_is_read_and_raw_records_are_not_pages(bakery):
    path = bakery / "bakery.toml"
    path.write_text(path.read_text().replace('"kb/questions"', '"kb/questions.md"').replace('"comms"', '"kb/comms"'))
    (bakery / "kb/questions.md").write_text(QUESTIONS)
    (bakery / "comms").rename(bakery / "kb/comms")
    out = tools.lint("bakery")
    assert "3 question(s)" in out["summary"] and out["counts"]["answered"] == 1
    assert not [p for p in out["proposals"] if "comms" in p["target"]]


def test_a_private_term_is_found_in_any_file_of_the_research_folder(bakery):
    research = bakery / "kb/research"
    files = {"log.md": b"Ada asked.", "a.txt": b"Ada", "b.csv": b"x,Ada", "c.MD": b"Ada", "ada/d.md": b"Ovens.",
             "e.md": "Ada".encode("utf-16"), "f.pdf": b"%PDF\xff\x00Ada", ".cache/g.md": b"Ada"}
    for name, data in files.items():
        (research / name).parent.mkdir(exist_ok=True)
        (research / name).write_bytes(data)
    out = tools.lint("bakery")
    found = {p["target"].removeprefix("kb/research/") for p in out["proposals"] if p["check"] == "specific"}
    assert found == {"log.md", "a.txt", "b.csv", "c.MD", "ada/d.md", "e.md", "ovens.md"}
    assert "1 file(s) are not text, so only their names were checked: kb/research/f.pdf" in out["summary"]
    for n in range(9):
        (research / f"ada-{n}.png").write_bytes(b"\xff\x00")
    out = tools.lint("bakery")
    assert sum(p["target"].endswith(".png") for p in out["proposals"]) == 9
    assert "10 file(s)" in out["summary"] and out["summary"].count(".png") == 3


def test_a_fresh_knowledge_base_is_linted(bakery):
    (bakery / "kb/facts.md").write_text("| Id | Fact | Status | Source |\n|---|---|---|---|\n")
    (bakery / "kb/research/note.md").write_text("Ada asked.")
    (bakery / "kb/research/empty.md").write_text("")
    path = bakery / "bakery.toml"
    path.write_text(path.read_text() + '[[knowledge]]\npath = "kbb"\nkind = "kb"\n')
    out = tools.lint("bakery")
    assert out["ok"] and out["counts"]["specific"] == 2
    assert "no fact read from kb/facts.md" in out["summary"] and "not there: kbb" in out["summary"]
    asked = "\n| Id | Question | Status |\n|---|---|---|\n| Q1 | Which day? | asked |\n"
    (bakery / "kb/facts.md").write_text("| Id | Facts | Status |\n|---|---|---|\n| F1 | x | stated |\n" + asked)
    assert tools.lint("bakery")["error_kind"] == "no_register"  # the questions beside it are no facts
    (bakery / "kb/facts.md").write_text("")
    assert tools.lint("bakery")["error_kind"] == "no_register"


def test_a_data_file_is_searched_for_private_terms_and_quoted_in_part(bakery):
    data = "The new oven arrives on Monday, " * 9000
    (bakery / "kb/research/data.csv").write_text(data + "Ada, " + data)
    [p] = [p for p in tools.lint("bakery")["proposals"] if p["target"].endswith("data.csv")]
    assert "Ada" in p["current"] and len(p["current"]) < 300
    [f] = _found(check_private, "Title\n\fIntro\n\fMore\nFor Ada.\nEnd.", private_terms=["Ada"])
    assert (f.place, f.current) == ("line 4", "For Ada.")


def test_what_is_no_fact_owes_no_source(bakery):
    facts_md = bakery / "kb/facts.md"
    before = tools.lint("bakery")["counts"].get("unsourced", 0)
    facts_md.write_text(facts_md.read_text() + "| **Money** | | | | |\n\n## Asked\n\n"
                        "| Id | Question | Status | Source |\n|---|---|---|---|\n| Q77 | Which day? | asked | |\n")
    out = tools.lint("bakery")
    assert out["counts"].get("unsourced", 0) == before and " 1 question(s)" not in out["summary"]
    facts_md.write_text("| Id | Fact | Status |\n|---|---|---|\n| F1 | The oven is red | stated (ada) |\n")
    out = tools.lint("bakery")
    assert "unsourced" not in out["counts"] and "no Source column" in out["summary"]


def test_a_long_transcript_is_read_in_time_proportional_to_its_length():
    page = Page("t.md", "\n".join(f"Ada: line {n} of it. Yes." for n in range(20000)))
    assert [s.line for s in page.sentences][-1] == 20000


def test_a_knowledge_base_inside_the_curated_folder_is_still_read(bakery):
    path = bakery / "bakery.toml"
    path.write_text(path.read_text() + '[distil]\npath = "kb"\n')
    assert tools.lint("bakery")["counts"]["superseded"] == 2


def test_two_rows_with_one_id_are_said(bakery):
    facts_md = bakery / "kb/facts.md"
    facts_md.write_text(facts_md.read_text() + "| F-1 | Another | stated | x | 2031-01-01 |\n")
    assert "more than one row has the id F1" in tools.lint("bakery")["summary"]


def test_the_digest_says_where_a_candidate_is_and_what_it_says(bakery):
    text = tools.gate(json.dumps(tools.lint("bakery")), "bakery", write=False)["text"]
    assert "line 3: The new oven arrives on Monday." in text


def test_folders_and_dangling_links_named_like_pages_are_passed_over(bakery):
    (bakery / "kb/old.md").mkdir()
    try:
        (bakery / "kb/gone.md").symlink_to(bakery / "nowhere.md")
    except OSError:
        pass  # Windows without the right to make links
    assert tools.lint("bakery")["ok"]


def test_lint_says_when_there_is_nothing_to_check_against(bakery):
    (bakery / "empty.toml").write_text('name = "empty"\n[raw]\npath = "comms"\n')
    out = tools.lint("empty")
    assert not out["ok"] and out["error_kind"] == "no_register" and "facts" in out["summary"]


def test_every_finding_about_a_sentence_waits_to_be_read():
    page = "Hire a van [F01]. Buy one [E01]. See [F99].\n\n## To ask\n\n- Q01: deliveries\n"
    found = lint_pages([Page("p.md", page), Page("r.md", "Ada sells 140 loaves [F03].", kind="research")],
                       facts=facts, questions=questions, settings={"private_terms": ["Ada"]})
    certain = {(f.check, f.proposal.target) for f in found if not f.proposal.candidate}
    assert certain == {("unsourced", "facts.md"), ("specific", "r.md")}
    assert {f.check for f in found if f.proposal.candidate} == {
        "superseded", "estimate", "unregistered", "answered", "specific"}


@pytest.mark.parametrize("line, named", [('min_overlap = "high"', "min_overlap"), ("private_term = ['Ada']", "private_term"),
                                         ("stale_days = true", "stale_days"), ("min_overlap = 60", "min_overlap"),
                                         ("min_overlap = nan", "min_overlap")])
def test_a_bad_lint_setting_is_refused_by_name(bakery, line, named):
    path = bakery / "bakery.toml"
    path.write_text(path.read_text() + line + "\n")
    out = tools.lint("bakery")
    assert not out["ok"] and "[lint]" in out["summary"] and named in out["summary"]


def test_the_command_prints_findings_and_exits_zero(bakery, capsys):
    from ingest.__main__ import main

    with pytest.raises(SystemExit) as e:
        main(["lint", "bakery", "--json"])
    assert not e.value.code and json.loads(capsys.readouterr().out)["proposals"]
