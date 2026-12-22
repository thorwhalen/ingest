# SPDX-License-Identifier: MIT
"""Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.

This module compares the pages of a knowledge base with its registers (:mod:`ingest.kb`
reads both) and returns :class:`~ingest.gate.Proposal` objects. The checks (:data:`CHECKS`):

- ``superseded``: a page states what the register has marked superseded;
- ``estimate``: a page states an estimate with nothing that says it is one;
- ``answered``: a page's "to ask" list holds a question the register marks answered;
- ``specific``: a page of generic research states a fact of this project, or a private term;
- ``unregistered``: a page cites an id the register lacks, or gives a figure no row holds;
- ``unsourced``: a register row with no source that is not marked an estimate;
- ``behind``: material kept arriving after the register's last change.

Code cannot tell what a sentence means: it matches wording by shared words, and even a
sentence that cites a superseded id may be telling the change. A finding about a sentence is
therefore a **candidate**: the gate tells it and changes nothing until someone has read it
and cleared the flag. Only a private term, a row with no source and a register that is
behind are found for certain.

>>> facts = parse_register('''
... | Id | Fact | Status | Source | Date |
... |---|---|---|---|---|
... | F01 | ~~The oven arrives on Monday~~ | superseded by F02 on 2031-03-05 | a | 2031-03-01 |
... | F02 | The oven arrives on Thursday | stated (ada) | b | 2031-03-05 |
... ''')
>>> [f] = check_superseded(Page("plan.md", "Hire a van: the oven arrives on Monday."), facts=facts)
>>> f.check, f.proposal.verb, f.proposal.place, f.proposal.proposed
('superseded', 'supersedes', 'line 1', 'The oven arrives on Thursday [F02]')
>>> f.proposal.candidate
True
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ingest.gate import Proposal
from ingest.kb import Page, Row, Sentence, content_words, current_rows, find_term, parse_day, parse_register

__all__ = [
    "CHECKS",
    "DEFAULT_SETTINGS",
    "Finding",
    "check_answered",
    "check_behind",
    "check_estimates",
    "check_private",
    "check_specific",
    "check_superseded",
    "check_unregistered",
    "check_unsourced",
    "lint_pages",
    "lint_settings",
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


def lint_settings(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The defaults with a profile's ``[lint]`` table over them; a wrong key or type is a ``ValueError``.

    >>> lint_settings({"private_terms": "Ada"})
    Traceback (most recent call last):
    ...
    ValueError: private_terms must be a list of names, not 'Ada'
    """
    given = dict(overrides or {})
    if unknown := sorted(given.keys() - DEFAULT_SETTINGS.keys()):
        raise ValueError(f"unknown key(s) {', '.join(unknown)}; it takes {', '.join(DEFAULT_SETTINGS)}")
    s = {**DEFAULT_SETTINGS, **given}
    terms = s["private_terms"]
    if not isinstance(terms, (list, tuple)) or not all(isinstance(t, str) for t in terms):
        raise ValueError(f"private_terms must be a list of names, not {terms!r}")
    for key, most in (("min_overlap", 1), ("stale_days", math.inf)):
        if isinstance(s[key], bool) or not isinstance(s[key], (int, float)) or not 0 < s[key] <= most:
            raise ValueError(
                f"{key} must be a number above 0{' and at most 1' if most == 1 else ''}, not {s[key]!r}"
            )
    return s


_NAMED = 0.95  # confidence when the page names the id, or the private term, itself
_FIGURE = 0.3  # a figure no row holds: often harmless

_AMOUNT = r"(?:[$€£~]?\s?\d|an?\b|half\b|one\b|two\b|three\b|four\b|five\b|six\b|ten\b)"
_HEDGE = re.compile(
    rf"[~≈]\s?\d|\babout\s+{_AMOUNT}|(?<!\bin )(?<!\bfrom )(?<!\bsince )(?<!\buntil )(?<!\bby )\bmay\b(?!\s+\d)"
    r"|\b(estimat\w*|around|roughly|approximately|approx|circa|rough|likely|probably|perhaps|maybe|might|could|assum\w*"
    r"|guess\w*|expect\w*|we think|we believe|up to|between|project(?:ed|ion)s?|forecast|or so)\b|\b(?:est|ca?)\.\s",
    re.I,
)
_NEGATION = re.compile(r"not|never|cannot|\w+n['’]t|instead|rather")
_REACH = 4  # how many words after a negation it may deny
_TO_ASK = re.compile(r"\b(to ask|open questions?|questions? (?:for|to)|still open)\b", re.I)
_ANSWERS = re.compile(r"\b(answers?|answered|closed|done|said|told|notes?|repl(?:y|ies|ied))\b", re.I)
_FIGURES = re.compile(
    r"[$€£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:%|percent\b|euros?\b|dollars?\b|pounds?\b)|\b\d[\d.,]*\d\b"
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_NOT_FIGURES = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s{_MONTH}(?:\s\d{{4}})?\b|\b{_MONTH}\s\d{{1,2}}(?:,?\s\d{{4}})?\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b(?:19|20)\d{2}(?:-\d{2}){0,2}\b|\b\d{1,2}[:h]\d{2}\b|\+\d[\d ]{6,}\d"
    r"|(?:\b(?:iso|section|version|page|step|chapter|figure|table|room|line|no)\.?|§|#)\s?\d[\d.]*",
    re.I,
)


def _overlap(words: frozenset[str], sentence: frozenset[str]) -> float:
    """The share of ``words`` the sentence holds; 0 when fewer than two are shared."""
    shared = len(words & sentence)
    return shared / len(words) if shared >= 2 else 0.0


@dataclass(frozen=True)
class Finding:
    """What a check found: its name and the change it proposes."""

    check: str
    proposal: Proposal

    def to_dict(self) -> dict[str, Any]:
        """A proposal as ``findings.json`` holds it, with the check's name added."""
        return {"check": self.check, **self.proposal.to_dict()}


def _finding(
    check: str, page: Page, s: Sentence, *, about: str, proposed: str, candidate: bool = True, **proposal: Any
) -> Finding:
    """A finding on one sentence: a candidate, unless the check is certain of it.

    Its key names the claim and the change proposed: an edit above the line does not reopen a
    settled ask, and an answer never settles a proposal the owner has not seen.
    """
    claim = " ".join(re.findall(r"\w+", s.said.lower()))
    basis = "|".join((check, page.path, about, proposed, claim, str(s.nth)))
    return Finding(
        check,
        Proposal(
            target=page.path,
            target_kind=page.kind,
            audience=page.audience,
            place=f"line {s.line}",
            current=s.text,
            proposed=proposed,
            key=hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16],
            candidate=candidate,
            **proposal,
        ),
    )


def _states(s: Sentence, row: Row, *, min_overlap: float) -> float:
    """How sure it is that the sentence states the row: cited, or enough of its words; else 0."""
    if row.ref in s.cited:
        return _NAMED
    share = _overlap(row.words, s.words)
    return round(share * 0.9, 2) if share >= min_overlap else 0.0


def _is_closer_to(others: Iterable[Row], s: Sentence, row: Row, words: frozenset[str]) -> bool:
    """Whether another row says ``words`` of the sentence too, and at least as much of the rest."""
    share = _overlap(row.words, s.words)
    said = words & s.words
    return any(said <= r.words and _overlap(r.words, s.words) >= share for r in others)


def _denies(s: Sentence, words: frozenset[str]) -> bool:
    """Whether a negation comes shortly before one of ``words`` ("not April", "won't arrive on Monday")."""
    said = re.findall(r"[\w'’.,:]+", s.said.lower())
    return any(
        _NEGATION.fullmatch(word)
        and not words.isdisjoint(content_words(" ".join(said[n + 1 : n + 1 + _REACH])))
        for n, word in enumerate(said)
    )


def check_superseded(
    page: Page, *, facts: Sequence[Row], min_overlap: float = DEFAULT_SETTINGS["min_overlap"]
) -> list[Finding]:
    """Sentences that cite a superseded row, or still say what its replacement changed."""
    by_ref = {r.ref: r for r in facts}
    holds = [r for r in facts if not r.is_superseded]
    out = []
    for row in (r for r in facts if r.is_superseded):
        new = current_rows(row, by_ref)
        # The old wording is stale only in what changed.
        dropped = row.words.difference(*(r.words for r in new))
        proposed = "; ".join(f"{r.text} [{r.id}]" for r in new)
        for s in page.sentences:
            sure = _states(s, row, min_overlap=min_overlap)
            if not sure or s.is_history:
                continue
            if any(r.ref in s.cited for r in new) or _denies(s, dropped):  # it tells the change itself
                continue
            if row.ref not in s.cited and (
                dropped.isdisjoint(s.words)
                or _is_closer_to(new, s, row, frozenset())
                or _is_closer_to(holds, s, row, dropped)
            ):
                continue
            out.append(
                _finding(
                    "superseded",
                    page,
                    s,
                    about=row.id,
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
    known = [r for r in facts if not r.is_estimate and not r.is_superseded]
    out = []
    for row in (r for r in facts if r.is_estimate):
        for s in page.sentences:
            sure = _states(s, row, min_overlap=min_overlap)
            if not sure or s.is_history or _HEDGE.search(" ".join((s.said, s.citations, *s.headings))):
                continue
            if row.ref not in s.cited and _is_closer_to(known, s, row, row.words):
                continue
            out.append(
                _finding(
                    "estimate",
                    page,
                    s,
                    about=row.id,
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

    def leads(row: Row, s: Sentence) -> bool:
        """Whether the item is headed by the question's id, as in ``Q1: which day?``."""
        lead = rf"[\W_]*{re.escape(row.id)}(?:[*_`\]]|\s*(?:$|[:.)–—]|-\s))"
        return bool(row.id) and bool(re.match(lead, s.text, re.I)) and bool(s.words)

    def closeness(row: Row, s: Sentence) -> float:
        if leads(row, s) or row.ref in s.cited:
            return _NAMED
        return round(min(_overlap(row.words, s.words), _overlap(s.words, row.words)) * 0.9, 2)

    out = []
    for s in page.sentences:
        # Under "To ask", by topic or by person; but "What she said" below it holds answers.
        listed = any(_TO_ASK.search(h) for h in s.headings) and not _ANSWERS.search(s.headings[-1])
        if not listed or re.match(r"\W*\[x\]", s.text, re.I):
            continue
        # The best match only, over every question: an open one worded alike must win over an answered one.
        best = max(questions, key=lambda row: closeness(row, s), default=None)
        if best is None or not best.is_answered or closeness(best, s) < min_overlap * 0.9:
            continue
        out.append(
            _finding(
                "answered",
                page,
                s,
                about=best.id,
                verb="supersedes",
                summary=f"lists {best.id} as to ask, but it is answered",
                proposed=f"drop it from the list: {best.answer or 'see ' + best.id}",
                why="asking again what someone answered costs their goodwill",
                evidence=(best.evidence(),),
                confidence=closeness(best, s),
                weight="high",
            )
        )
    return out


def _misplaced(page: Page, s: Sentence, what: str, **proposal: Any) -> Finding:
    return _finding(
        "specific",
        page,
        s,
        about=what,
        verb="refines",
        summary=f"generic research holds {what}",
        proposed="move it to a page about this project, or word it so that it names nobody",
        why="this folder may be reused or published",
        weight="high",
        **proposal,
    )


def check_specific(
    page: Page, *, facts: Sequence[Row], min_overlap: float = DEFAULT_SETTINGS["min_overlap"]
) -> list[Finding]:
    """Sentences of a generic research page that hold a fact of this project."""
    by_ref = {r.ref: r for r in facts}
    ours = [r for r in facts if not any(x.is_general for x in (r, *current_rows(r, by_ref)))]
    out = []
    for s in page.sentences:
        row = max(ours, key=lambda r: _states(s, r, min_overlap=min_overlap), default=None)
        if row is None or not (sure := _states(s, row, min_overlap=min_overlap)):
            continue
        what = f"{row.id}, a fact of this project"
        out.append(_misplaced(page, s, what, evidence=(row.evidence(),), confidence=sure))
    return out


def _excerpt(line: str, column: int, *, room: int = 120) -> str:
    """The part of a line around a column: a data file can be one line of a megabyte."""
    start, end = max(column - room, 0), column + room
    return f"{'…' if start else ''}{line[start:end].strip()}{'…' if end < len(line) else ''}"


def check_private(page: Page, *, private_terms: Iterable[str]) -> list[Finding]:
    """Every line of a generic research page, or its path, that holds a private term.

    It reads the raw text, headings, comments, code and links included: whatever is in the
    file is published with it.
    """
    text = unicodedata.normalize("NFC", page.text)
    lines = text.split("\n")
    out = []
    for term in (unicodedata.normalize("NFC", t) for t in private_terms):
        what = f"the private term {term!r}"
        at: dict[int, int] = {}  # line number: where the term is in it
        for start in find_term(term, text):
            at.setdefault(text.count("\n", 0, start) + 1, start - text.rfind("\n", 0, start) - 1)
        for nth, (n, column) in enumerate(at.items(), 1):
            s = Sentence(_excerpt(lines[n - 1], column), n, nth=nth)
            out.append(_misplaced(page, s, what, evidence=(term,), confidence=_NAMED, candidate=False))
        if find_term(term, unicodedata.normalize("NFC", page.name or page.path.rsplit("/", 1)[-1])):
            out.append(
                _misplaced(
                    page, Sentence(page.path, 0), what, evidence=(term,), confidence=_NAMED, candidate=False
                )
            )
    return out


def _figures(text: str) -> frozenset[str]:
    """The figures of a text (money, shares, numbers of two digits or more), without dates, times or references.

    >>> sorted(_figures("On 4 March 2031 at 9:30 we paid €1,200, or 5%, for 3 trays of 24 (see page 118)."))
    ['1200', '24', '5']
    """
    found = _FIGURES.findall(_NOT_FIGURES.sub(" ", text))
    return frozenset(re.sub(r"[^\d.]", "", f).strip(".") for f in found) - {""}


def check_unregistered(page: Page, *, facts: Sequence[Row], questions: Sequence[Row] = ()) -> list[Finding]:
    """Cited ids no register has, and figures that no row holds."""
    known = {r.ref for r in (*facts, *questions)}
    prefixes = {_prefix(ref) for ref in known} - {""}
    held = frozenset().union(*(_figures(f"{r.text} {r.answer}") for r in (*facts, *questions)))
    out = []
    for s in page.sentences:
        unknown = [i for i in s.cited if i not in known and _prefix(i) in prefixes]
        for i in unknown:
            out.append(
                _finding(
                    "unregistered",
                    page,
                    s,
                    about=i,
                    verb="refines",
                    summary=f"cites {i}, which no register has",
                    proposed="cite the right row, or add the missing one",
                    why="a reader cannot check it",
                    confidence=_NAMED,
                )
            )
        missing = sorted(_figures(s.said) - held)
        if missing and not unknown and not s.is_history:
            out.append(
                _finding(
                    "unregistered",
                    page,
                    s,
                    about="figure",
                    verb="refines",
                    summary=f"gives a figure no register row holds ({', '.join(missing)})",
                    proposed="add the fact to the register with its source, and cite the row",
                    why="a figure in a page alone has no source and is missed when it changes",
                    confidence=_FIGURE,
                    weight="low",
                )
            )
    return out


def _prefix(ref: str) -> str:
    return re.match(r"[A-Z]*", ref)[0]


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
                confidence=_NAMED,
            ),
        )
        for r in facts
        if r.text and r.source is not None and not (r.is_sourced or r.is_estimate or r.is_superseded)
    ]


def check_behind(
    facts: Sequence[Row],
    *,
    pending: Iterable[Mapping[str, Any]],
    stale_days: float = DEFAULT_SETTINGS["stale_days"],
) -> list[Finding]:
    """One finding when unintegrated records came in ``stale_days`` or more after the register's newest row.

    ``pending`` is what :func:`ingest.report.pending` returns: the records not yet integrated.
    """
    changed = max(filter(None, (parse_day(r.date) for r in facts)), default=None)
    if changed is None:
        return []
    arrived = {r["id"]: parse_day(str(r.get("captured") or r.get("sent") or "")) for r in pending}
    late = {rid: day for rid, day in arrived.items() if day and day > changed}
    if not late or (max(late.values()) - changed).days < stale_days:
        return []
    place = facts[0].place
    return [
        Finding(
            "behind",
            Proposal(
                verb="extends",
                target=place,
                target_kind="facts",
                summary=f"{len(late)} record(s) arrived since the register last changed ({changed})",
                proposed="integrate them: " + ", ".join(sorted(late)),
                why="the register may no longer say what we know",
                confidence=_NAMED,
                key=hashlib.sha256(f"behind|{place}|{changed}".encode()).hexdigest()[:16],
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
) -> list[Finding]:
    """Every check over the registers and pages, in :data:`CHECKS` order, surest first within a check.

    A page of kind ``research`` is generic: it is checked for what does not belong there, and
    not for what a derived page owes the registers. ``settings`` is as :func:`lint_settings` takes.
    """
    s = lint_settings(settings)
    share = {"min_overlap": s["min_overlap"]}
    found = check_unsourced(facts) + check_behind(facts, pending=pending, stale_days=s["stale_days"])
    for page in pages:
        if page.kind == "research":
            found += check_private(page, private_terms=s["private_terms"])
            found += check_specific(page, facts=facts, **share) if page.is_prose else []
            continue
        found += check_superseded(page, facts=facts, **share)
        found += check_estimates(page, facts=facts, **share)
        found += check_answered(page, questions=questions, **share)
        if facts:
            found += check_unregistered(page, facts=facts, questions=questions)
    return sorted(found, key=lambda f: (CHECKS.index(f.check), -f.proposal.confidence))
