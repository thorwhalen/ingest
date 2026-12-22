# SPDX-License-Identifier: MIT
"""Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.

A knowledge base laid out as the skill's ``references/knowledge-base.md`` says keeps one
row per fact in a **facts register** (a Markdown table with ``Id``, ``Fact``, ``Status``,
``Source`` and ``Date`` columns) and one row per question in a **question register** (the
same, or a folder of qna records). The pages written from them are **derived**. This module
compares the pages with the registers and returns :class:`~ingest.gate.Proposal` objects.

A finding is a *candidate*. Code can match a cited id exactly, but it matches wording only
by shared words, so each finding carries a confidence and the text it rests on, for an
agent to read before anything is changed. The checks (:data:`CHECKS`):

- ``superseded``: a page states what the register has marked superseded;
- ``estimate``: a page states an estimate with nothing that says it is one;
- ``answered``: a page's "to ask" list holds a question the register marks answered;
- ``specific``: a page of generic research states a fact of this project, or a private term;
- ``unregistered``: a page cites an id the register lacks, or gives a figure no row holds;
- ``unsourced``: a register row with no source that is not marked an estimate;
- ``behind``: material kept arriving after the register's last change.

>>> facts = parse_register('''
... | Id | Fact | Status | Source | Date |
... |---|---|---|---|---|
... | F01 | ~~The oven arrives on Monday~~ | superseded by F02 on 2031-03-05 | a | 2031-03-01 |
... | F02 | The oven arrives on Thursday | stated (ada) | b | 2031-03-05 |
... ''')
>>> [f] = check_superseded(Page("plan.md", "Hire a van: the oven arrives on Monday."), facts=facts)
>>> f.check, f.proposal.verb, f.proposal.place, f.proposal.proposed
('superseded', 'supersedes', 'line 1', 'The oven arrives on Thursday [F02]')
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from ingest.gate import Proposal

__all__ = [
    "CHECKS",
    "DEFAULT_SETTINGS",
    "Finding",
    "Page",
    "Row",
    "check_answered",
    "check_behind",
    "check_estimates",
    "check_specific",
    "check_superseded",
    "check_unregistered",
    "check_unsourced",
    "lint_pages",
    "parse_question_record",
    "parse_register",
]

CHECKS = ("superseded", "estimate", "answered", "specific", "unregistered", "unsourced", "behind")

#: The defaults; a profile's ``[lint]`` table overrides any key.
DEFAULT_SETTINGS: Mapping[str, Any] = {
    # the share of a row's words a sentence must hold to count as stating it
    "min_overlap": 0.6,
    # material this many days newer than the facts register means integration is behind
    "stale_days": 14,
    # names that must never appear in generic research (the client, its people, its products)
    "private_terms": [],
}

_CITED = 0.95  # confidence when the page names the id itself
_FIGURE = 0.3  # a figure no row holds: often harmless, so told rather than asked

_WORD = re.compile(r"\w+(?:[.,:]\d+)*")
_STOP = frozenset(
    "a an and are as at be been but by can did do does for from had has have how if in into is it its of on or "
    "our should so that the their them then there they this to was we were what when where which who why will "
    "with would you your".split()
)
_ID = re.compile(r"\b[A-Z]{1,3}\d{1,4}\b")
_CITATION = re.compile(r"\[([^\[\]]*)\](?!\()")
_STRUCK = re.compile(r"~~.*?~~")
_PAST = re.compile(r"\b(superseded|no longer|formerly|previously|used to|originally|at first)\b", re.I)
_HEDGE = re.compile(
    r"~\s?\d|\b(estimat\w*|about|around|roughly|approximately|approx|circa|likely|probably|perhaps|maybe|may|might"
    r"|could|assum\w*|guess\w*|expect\w*|we think|we believe|up to|between|projected|forecast)\b",
    re.I,
)
_HISTORY = re.compile(r"\b(history|superseded|changelog|change log|log|archive)\b", re.I)
_TO_ASK = re.compile(r"\b(to ask|open questions?|questions? (?:for|to)|still open)\b", re.I)
_FIGURES = re.compile(r"[$€£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:%|percent\b|euros?\b|dollars?\b|pounds?\b)|\b\d[\d.,]*\d\b")
_DATES = re.compile(r"\b(?:19|20)\d{2}(?:-\d{2}){0,2}\b|\b\d{1,2}[:h]\d{2}\b")
_UNSAID = re.compile(r"`[^`\n]*`|<!--.*?-->|https?://\S+")


def _tokens(text: str) -> frozenset[str]:
    """The content words and numbers of a text, lower case, plural ``s`` and digit commas dropped.

    >>> sorted(_tokens("The 2 ovens cost 1,200 euros."))
    ['1200', '2', 'cost', 'euro', 'oven']
    """
    out = set()
    for word in _WORD.findall(text.lower()):
        if word[0].isdigit():
            word = word.replace(",", "")
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word not in _STOP:
            out.add(word)
    return frozenset(out)


def _overlap(words: frozenset[str], sentence: frozenset[str]) -> float:
    """The share of ``words`` the sentence holds; 0 when fewer than two are shared."""
    shared = len(words & sentence)
    return shared / len(words) if shared >= 2 else 0.0


@dataclass(frozen=True)
class Row:
    """One register row: a fact or a question, with its status."""

    id: str
    text: str
    status: str = ""
    source: str = ""
    date: str = ""
    answer: str = ""
    place: str = ""  # the register file it is in, as shown in evidence

    @cached_property
    def tokens(self) -> frozenset[str]:
        """The content words of the row's text."""
        return _tokens(self.text)

    @property
    def is_superseded(self) -> bool:
        """Whether the row is kept only as history."""
        return self.status.lower().startswith("superseded")

    @property
    def is_estimate(self) -> bool:
        """Whether the row is our own reasoning: its status says so, or its id is an ``E`` one."""
        return not self.is_superseded and (
            self.status.lower().startswith("estimate") or bool(re.match(r"E\d", self.id))
        )

    @property
    def is_general(self) -> bool:
        """Whether the fact is about the world (public, researched), not about this project."""
        return self.status.lower().startswith(("public", "research"))

    @property
    def is_answered(self) -> bool:
        """Whether a question needs no more asking."""
        return self.status.lower().startswith(("answered", "checked"))

    @property
    def replaced_by(self) -> list[str]:
        """The ids named in a ``superseded by F02, F03 on <date> (why)`` status."""
        return _ID.findall(re.split(r"\bon\b|\(", self.status)[0]) if self.is_superseded else []

    def evidence(self) -> str:
        """The row as a finding quotes it."""
        return f"{self.place + ' ' if self.place else ''}{self.id}: {self.text} ({self.status or 'no status'})"


_CELL = re.compile(r"(?<!\\)\|")
_TEXT_COLUMNS = ("fact", "question", "claim")


def _cells(line: str) -> list[str]:
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip().replace("\\|", "|") for c in _CELL.split(line)]


def parse_register(text: str, *, place: str = "") -> list[Row]:
    """The rows of every table in ``text`` that has an ``Id``, a ``Status`` and a fact or question column.

    >>> parse_register("| Id | Question | Status |\\n|---|---|---|\\n| **Q1** | Which day? | asked |")[0].text
    'Which day?'
    """
    rows: list[Row] = []
    header: list[str] = []
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            header = []
            continue
        cells = _cells(line)
        if not header:
            header = [c.lower().split("(")[0].strip() for c in cells]
            continue
        named = dict(zip(header, cells, strict=False))
        column = next((c for c in _TEXT_COLUMNS if c in named), None)
        rid = named.get("id", "").strip("*`~ ")
        if column is None or "status" not in header or not rid or set(rid) <= set("-: "):
            continue
        rows.append(
            Row(
                id=rid,
                text=named[column].replace("~~", "").strip(),
                status=named.get("status", "").strip("*` "),
                source=named.get("source", ""),
                date=named.get("date", ""),
                answer=named.get("answer", ""),
                place=place,
            )
        )
    return rows


def parse_question_record(text: str, *, place: str = "") -> Row | None:
    """A qna record (flat ``key: value`` front matter with a ``question``) as a row, or ``None``.

    >>> parse_question_record("---\\nid: q-1\\nquestion: Which day?\\nstatus: answered\\n---\\n").is_answered
    True
    """
    m = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", text, re.S)
    meta = dict(re.findall(r"^([A-Za-z_]\w*):[ \t]*(.*)$", m[1], re.M)) if m else {}
    if not meta.get("question"):
        return None
    return Row(
        id=meta.get("id", ""),
        text=meta["question"],
        status=meta.get("status", "open"),
        answer=meta.get("working_answer", ""),
        place=place,
    )


@dataclass(frozen=True)
class Sentence:
    """One sentence of a page: where it is, the headings above it, and the ids it cites."""

    text: str
    line: int
    headings: tuple[str, ...] = ()

    @cached_property
    def said(self) -> str:
        """The text as a claim: citations, struck-out words and link targets removed."""
        text = _CITATION.sub(" ", _STRUCK.sub(" ", self.text))
        return " ".join(re.sub(r"!?\[([^\[\]]*)\]\([^)]*\)", r"\1", text).split())

    @cached_property
    def tokens(self) -> frozenset[str]:
        """The content words of the claim."""
        return _tokens(self.said)

    @cached_property
    def cited(self) -> tuple[str, ...]:
        """The ids in square brackets, outside struck-out text."""
        return tuple(i for c in _CITATION.findall(_STRUCK.sub(" ", self.text)) for i in _ID.findall(c))

    @property
    def is_history(self) -> bool:
        """Whether it says it is about the past, or sits under a history or log heading."""
        return bool(_PAST.search(self.said)) or any(_HISTORY.search(h) for h in self.headings)


@dataclass(frozen=True)
class Page:
    """One derived page: its path as shown, its text, and the kind its place has in the profile."""

    path: str
    text: str
    kind: str = "notes"
    audience: str = "private"

    @cached_property
    def sentences(self) -> tuple[Sentence, ...]:
        """Its sentences, code blocks and front matter left out."""
        return tuple(self._sentences())

    def _sentences(self) -> Iterator[Sentence]:
        text = re.sub(r"\A---\s*\n.*?\n---\s*(?=\n|\Z)", _blank, self.text, flags=re.S)
        text = _UNSAID.sub(_blank, re.sub(r"^(```|~~~).*?^\1", _blank, text, flags=re.S | re.M))
        headings: dict[int, str] = {}
        for n, line in enumerate(text.splitlines(), 1):
            if m := re.match(r"(#{1,6})\s+(.*)", line):
                level = len(m[1])
                headings = {k: v for k, v in headings.items() if k < level} | {level: m[2]}
                continue
            for part in re.split(r"(?<=[.!?])\s+(?=[^\s\[a-z])", line.strip()):
                if part.strip("|-: "):
                    yield Sentence(part, n, tuple(headings.values()))


def _blank(m: re.Match) -> str:
    """As many line breaks as the match held, so line numbers stay right."""
    return "\n" * m[0].count("\n")


@dataclass(frozen=True)
class Finding:
    """What a check found: its name and the change it proposes."""

    check: str
    proposal: Proposal

    def to_dict(self) -> dict[str, Any]:
        """A proposal as ``findings.json`` holds it, with the check's name added."""
        return {"check": self.check, **self.proposal.to_dict()}


def _finding(check: str, page: Page, s: Sentence, about: str, **proposal: Any) -> Finding:
    """A finding on one sentence. Its key names the claim, not its line, so an edit above does not reopen it."""
    basis = "|".join((check, page.path, about, " ".join(sorted(s.tokens))))
    return Finding(
        check,
        Proposal(
            target=page.path,
            target_kind=page.kind,
            audience=page.audience,
            place=f"line {s.line}",
            current=s.text,
            key=hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16],
            **proposal,
        ),
    )


def _states(s: Sentence, row: Row, *, min_overlap: float) -> float:
    """How sure it is that the sentence states the row: cited, or enough of its words; else 0."""
    if row.id in s.cited:
        return _CITED
    share = _overlap(row.tokens, s.tokens)
    return round(share * 0.9, 2) if share >= min_overlap else 0.0


def check_superseded(
    page: Page, *, facts: Sequence[Row], min_overlap: float = DEFAULT_SETTINGS["min_overlap"]
) -> list[Finding]:
    """Sentences that cite a superseded row, or still say what its replacement changed."""
    by_id = {r.id: r for r in facts}
    out = []
    for row in (r for r in facts if r.is_superseded):
        new = [by_id[i] for i in row.replaced_by if i in by_id]
        new_tokens = frozenset().union(*(r.tokens for r in new))
        dropped = row.tokens - new_tokens
        for s in page.sentences:
            if s.is_history:
                continue
            sure = _states(s, row, min_overlap=min_overlap)
            if row.id not in s.cited:
                # The old wording is stale only in what changed: a sentence with none of that is
                # true of both rows, and one closer to a new row already states it.
                if not (dropped & s.tokens) or any(
                    _overlap(r.tokens, s.tokens) >= _overlap(row.tokens, s.tokens) for r in new
                ):
                    continue
            if sure:
                proposed = "; ".join(f"{r.text} [{r.id}]" for r in new)
                out.append(
                    _finding(
                        "superseded",
                        page,
                        s,
                        row.id,
                        verb="supersedes",
                        summary=f"states {row.id}, which is superseded",
                        proposed=proposed or f"remove it, or say it is no longer so ({row.status})",
                        why="the facts register marks it superseded",
                        evidence=(row.evidence(),),
                        confidence=sure,
                        weight="high",
                    )
                )
    return out


def check_estimates(
    page: Page, *, facts: Sequence[Row], min_overlap: float = DEFAULT_SETTINGS["min_overlap"]
) -> list[Finding]:
    """Sentences that state an estimate as if it were known."""
    out = []
    for row in (r for r in facts if r.is_estimate):
        for s in page.sentences:
            sure = _states(s, row, min_overlap=min_overlap)
            if sure and not s.is_history and not _HEDGE.search(s.said + " " + " ".join(_CITATION.findall(s.text))):
                out.append(
                    _finding(
                        "estimate",
                        page,
                        s,
                        row.id,
                        verb="refines",
                        summary=f"states {row.id}, an estimate, as a fact",
                        proposed=f"say it is an estimate, and cite [{row.id}]",
                        why="a reader cannot tell it from something we were told",
                        evidence=(row.evidence(),),
                        confidence=sure,
                    )
                )
    return out


def check_answered(
    page: Page, *, questions: Sequence[Row], min_overlap: float = DEFAULT_SETTINGS["min_overlap"]
) -> list[Finding]:
    """Items of a "to ask" or "open questions" list that the question register marks answered."""
    out = []
    asked = [
        s
        for s in page.sentences
        if any(_TO_ASK.search(h) for h in s.headings) and not re.search(r"\[x\]", s.text, re.I) and s.tokens
    ]
    for s in asked:
        # The best match only, over every question: an open one worded alike must win over an answered one.
        def closeness(row: Row, s: Sentence = s) -> float:
            if row.id and re.search(rf"(?<![\w-]){re.escape(row.id)}(?![\w-])", s.text):
                return _CITED
            return round(min(_overlap(row.tokens, s.tokens), _overlap(s.tokens, row.tokens)) * 0.9, 2)

        best = max(questions, key=closeness, default=None)
        if best is None or not best.is_answered or closeness(best) < min_overlap * 0.9:
            continue
        out.append(
            _finding(
                "answered",
                page,
                s,
                best.id,
                verb="supersedes",
                summary=f"lists {best.id} as to ask, but it is answered",
                proposed=f"drop it from the list: {best.answer or 'see ' + best.id}",
                why="asking again what someone answered costs their goodwill",
                evidence=(best.evidence(),),
                confidence=closeness(best),
                weight="high",
            )
        )
    return out


def check_specific(
    page: Page,
    *,
    facts: Sequence[Row] = (),
    private_terms: Iterable[str] = (),
    min_overlap: float = DEFAULT_SETTINGS["min_overlap"],
) -> list[Finding]:
    """Sentences of a generic research page that hold a fact of this project, or one of its names."""
    terms = [(t, re.compile(rf"(?<!\w){re.escape(t)}(?!\w)", re.I)) for t in private_terms if t.strip()]
    ours = [r for r in facts if not r.is_general]
    out = []
    for s in page.sentences:
        found = next(((f"the private term {t!r}", t, _CITED) for t, rx in terms if rx.search(s.text)), None)
        if found is None:
            sure, row = max(
                ((_states(s, r, min_overlap=min_overlap), r) for r in ours), key=lambda x: x[0], default=(0, None)
            )
            if not sure:
                continue
            found = (f"{row.id}, a fact of this project", row.evidence(), sure)
        what, evidence, sure = found
        out.append(
            _finding(
                "specific",
                page,
                s,
                what,
                verb="refines",
                summary=f"generic research holds {what}",
                proposed="move it to a page about this project, or word it so that it names nobody",
                why="this folder may be reused or published",
                evidence=(evidence,),
                confidence=sure,
                weight="high",
            )
        )
    return out


def check_unregistered(page: Page, *, facts: Sequence[Row], questions: Sequence[Row] = ()) -> list[Finding]:
    """Cited ids no register has, and uncited figures that no fact row holds."""
    known = {r.id for r in (*facts, *questions)}
    prefixes = {re.match(r"[A-Z]*", i)[0] for i in known} - {""}
    held = frozenset().union(*(_tokens(_figures_text(r.text)) for r in facts))
    out = []
    for s in page.sentences:
        for i in dict.fromkeys(s.cited):
            if i not in known and re.match(r"[A-Z]*", i)[0] in prefixes:
                out.append(
                    _finding(
                        "unregistered",
                        page,
                        s,
                        i,
                        verb="refines",
                        summary=f"cites {i}, which no register has",
                        proposed="cite the right row, or add the missing one",
                        why="a reader cannot check it",
                        confidence=_CITED,
                    )
                )
        if s.cited or s.is_history:
            continue
        missing = sorted(_tokens(_figures_text(s.said)) - held)
        if missing:
            out.append(
                _finding(
                    "unregistered",
                    page,
                    s,
                    "figure",
                    verb="contradicts",  # with this confidence the gate tells it: nothing is written
                    summary=f"gives a figure no fact row holds ({', '.join(missing)})",
                    proposed="add the fact to the register with its source, and cite the row",
                    why="a figure in a page alone has no source and is missed when it changes",
                    confidence=_FIGURE,
                    weight="low",
                )
            )
    return out


def _figures_text(text: str) -> str:
    """The figures of a text (money, shares, numbers of two digits or more), without dates, times or units.

    >>> _figures_text("On 2031-03-04 at 9:30 we paid €1,200, or 5%, for 3 trays of 24.")
    '1,200 5 24'
    """
    found = _FIGURES.findall(_DATES.sub(" ", text))
    return " ".join(re.sub(r"[^\d.,]", "", f).strip(".,") for f in found)


def check_unsourced(facts: Iterable[Row]) -> list[Finding]:
    """Fact rows with an empty source that nothing marks as our own estimate."""
    return [
        Finding(
            "unsourced",
            Proposal(
                verb="refines",
                target=r.place,
                target_kind="facts",
                place=r.id,
                summary=f"{r.id} has no source",
                current=r.text,
                proposed=f"{r.id}: name its source, or mark it an estimate",
                why="a fact with no source is an estimate",
                evidence=(r.evidence(),),
                confidence=_CITED,
            ),
        )
        for r in facts
        if not r.source.strip(" -–—?") and not r.is_estimate and not r.is_superseded
    ]


def _day(text: str) -> dt.date | None:
    """The first ISO date (or ``YYYYMMDD``) in a text."""
    m = re.search(r"(?<!\d)(\d{4})-?(\d{2})-?(\d{2})(?!\d)", text or "")
    try:
        return dt.date(*map(int, m.groups())) if m else None
    except ValueError:
        return None


def check_behind(
    facts: Sequence[Row],
    *,
    pending: Iterable[Mapping[str, Any]],
    stale_days: float = DEFAULT_SETTINGS["stale_days"],
) -> list[Finding]:
    """One finding when unintegrated records are ``stale_days`` newer than the register's newest row.

    ``pending`` is what :func:`ingest.report.pending` returns: the records not yet integrated.
    """
    changed = max(filter(None, (_day(r.date) for r in facts)), default=None)
    if changed is None:
        return []
    late = {r["id"]: d for r in pending if (d := _day(str(r.get("sent") or r.get("captured") or ""))) and d > changed}
    if not late or (max(late.values()) - changed).days < stale_days:
        return []
    return [
        Finding(
            "behind",
            Proposal(
                verb="extends",
                target=facts[0].place,
                target_kind="facts",
                summary=f"{len(late)} record(s) arrived since the register last changed ({changed})",
                proposed="integrate them: " + ", ".join(sorted(late)),
                why="the register may no longer say what we know",
                confidence=_CITED,
            ),
        )
    ]


def lint_pages(
    pages: Iterable[Page],
    *,
    facts: Sequence[Row] = (),
    questions: Sequence[Row] = (),
    pending: Iterable[Mapping[str, Any]] = (),
    settings: Mapping[str, Any] | None = None,
    skip: Callable[[Finding], bool] | None = None,
) -> list[Finding]:
    """Every check over the registers and pages, in :data:`CHECKS` order, surest first within a check.

    A page of kind ``research`` is generic: it is checked for what does not belong there, and
    not for what a derived page owes the registers. ``skip`` drops a finding (one already settled).
    """
    s = {**DEFAULT_SETTINGS, **(settings or {})}
    share = {"min_overlap": float(s["min_overlap"])}
    found = check_unsourced(facts) + check_behind(facts, pending=pending, stale_days=float(s["stale_days"]))
    for page in pages:
        if page.kind == "research":
            found += check_specific(page, facts=facts, private_terms=s["private_terms"], **share)
            continue
        found += check_superseded(page, facts=facts, **share)
        found += check_estimates(page, facts=facts, **share)
        found += check_answered(page, questions=questions, **share)
        if facts:
            found += check_unregistered(page, facts=facts, questions=questions)
    return sorted(
        (f for f in found if not (skip and skip(f))),
        key=lambda f: (CHECKS.index(f.check), -f.proposal.confidence),
    )
