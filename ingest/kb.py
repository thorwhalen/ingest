# SPDX-License-Identifier: MIT
"""Read a knowledge base: the rows of its registers, and the sentences of the pages written from them.

A knowledge base laid out as the skill's ``references/knowledge-base.md`` says keeps one
row per fact in a **facts register** (a Markdown table with ``Id``, ``Fact``, ``Status``,
``Source`` and ``Date`` columns) and one row per question in a **question register** (the
same, or a folder of qna records). :func:`parse_register` and :func:`parse_question_record`
read them as :class:`Row` objects; :class:`Page` reads any other page as :class:`Sentence`
objects that know their line, the headings above them and the ids they cite. Nothing here
judges what it reads: :mod:`ingest.lint` does.

>>> page = Page("plan.md", "# Plan\\n\\nHire a van, the oven\\narrives on Monday [F01]. Then call Ada.")
>>> [(s.line, s.said, s.cited) for s in page.sentences]
[(3, 'Hire a van, the oven arrives on Monday .', ('F1',)), (4, 'Then call Ada.', ())]
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import accumulate

__all__ = [
    "PAGE_SUFFIXES",
    "Page",
    "Row",
    "Sentence",
    "content_words",
    "current_rows",
    "find_term",
    "holds_facts",
    "parse_day",
    "parse_question_record",
    "parse_register",
    "same_id",
]

_WORD = re.compile(r"\w+(?:[.,:]\d+)*")
_STOP = frozenset(
    "a an and are as at be been but by can did do does for from had has have how if in into is it its of on or "
    "our should so that the their them then there they this to was we were what when where which who why will "
    "with would you your".split()
)


def content_words(text: str) -> frozenset[str]:
    """The content words and numbers of a text, lower case, plural ``s`` and digit commas dropped.

    >>> sorted(content_words("The 2 ovens cost 1,200 euros."))
    ['1200', '2', 'cost', 'euro', 'oven']
    """
    out = set()
    for word in _WORD.findall(unicodedata.normalize("NFC", text.lower())):
        if word[0].isdigit():
            word = word.replace(",", "")
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word not in _STOP:
            out.add(word)
    return frozenset(out)


# ------------------------------------------------------------------ Markdown

#: An id as registers write them (F01, q-012, FACT-3), but not a quarter (Q3 2031).
_ID = r"\b[A-Za-z]{1,6}-?\d{1,4}\b(?!\s+(?:19|20)\d\d\b)"
_IDS = re.compile(_ID)
_LINK_TARGET = r"(?:\([^()\n]*\)|\[[^\[\]\n]*\])"
# [F01], [F01, F02], [F01](facts.md#f01), [F01][facts]; or [see F01], when it is not a link's text
_CITATION = re.compile(
    rf"\[(\s*{_ID}(?:[\s,;–-]+{_ID})*\s*)\]{_LINK_TARGET}?|(?<!\[)\[([^\[\]\n]*{_ID}[^\[\]\n]*)\](?![\[(\]])"
)
_LINK = re.compile(rf"!?\[([^\[\]\n]*)\]{_LINK_TARGET}")
_WIKI_LINK = re.compile(r"\[\[(?:[^\[\]\n|]*\|)?([^\[\]\n|]*)\]\]")
_STRUCK = re.compile(r"~~.*?~~|<(del|s|strike)>.*?</\1>", re.S | re.I)
_FENCE = re.compile(r"^[ \t]*(`{3,}(?=[^`\n]*$)|~{3,}(?!~)).*?^[ \t]*\1", re.S | re.M)
_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?=\n|\Z)", re.S)
_DEFINITION = re.compile(r"^ {0,3}\[[^\[\]\n]+\]:.*$", re.M)  # of a link or a footnote
_UNSAID = re.compile(r"`[^`\n]*`|https?://\S+")
_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,3}[.)])\s+")
_SENTENCE_END = re.compile(
    r"(?<=[.!?])(?<!\bapprox\.)(?<!\best\.)(?<!\bc\.)(?<!\bca\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bno\.)\s+(?=[^\s\[a-z])"
)


def same_id(text: str) -> str:
    """An id as compared with others: case, hyphen and leading zeros do not count.

    >>> same_id("q-012"), same_id("Q12"), same_id("F01")
    ('Q12', 'Q12', 'F1')
    """
    return re.sub(r"(?<=[A-Z])-?0*(?=\d+$)", "", text.strip().upper())


def _blank(m: re.Match) -> str:
    """As many line breaks as the match held, so line numbers stay right."""
    return "\n" * m[0].count("\n")


def _without_comments(text: str) -> str:
    out, at = [], 0
    while (start := text.find("<!--", at)) >= 0 and (end := text.find("-->", start)) >= 0:
        out += [text[at:start], "\n" * text.count("\n", start, end)]
        at = end + len("-->")
    return "".join(out) + text[at:]


def _prose(text: str) -> str:
    """A page without its front matter, code blocks and comments; every line keeps its number."""
    return _without_comments(_FENCE.sub(_blank, _FRONT_MATTER.sub(_blank, text)))


# ------------------------------------------------------------------ registers


_ID_LOWER = r"[a-z]{1,6}-?\d{1,4}\b"
#: Our own reasoning, said in the first words of a status: "our estimate", not "replaces the estimate E01".
_ESTIMATED = re.compile(
    rf"\W*(?!(?:not?|was)\b)(?:[\w’'-]+\s+){{0,2}}(?:estimate|assum)\w*\b(?!\s+{_ID_LOWER})"
)


def _supersession(state: str) -> str | None:
    """What a lower-case status says after "superseded" or "replaced", or ``None`` when the row holds.

    "Superseded F01" and "F01 superseded" are the status of the row that took over.

    >>> [_supersession(s) for s in ("superseded by f2", "replaced on 2031-03-05", "stated; superseded f1")]
    [' f2', ' on 2031-03-05', None]
    """
    for m in re.finditer(r"\b(?:superseded|replaced)\b", state):
        before, after = state[: m.start()], state[m.end() :]
        if re.search(r"\b(?:not|yet|be)\s+$", before):
            continue
        if by := re.match(r"\W{0,3}by\b(.*)", after):
            return by[1]
        took_over = re.match(rf"\s+(?:the\s+(?:\w+\s+)?)?{_ID_LOWER}", after)
        if not took_over and not re.search(rf"\b{_ID_LOWER}\s+$", before):
            return after
    return None


@dataclass(frozen=True)
class Row:
    """One register row: a fact or a question, with its status."""

    id: str
    text: str
    status: str = ""
    source: str | None = ""  # ``None``: its register has no such column
    date: str = ""
    answer: str = ""
    place: str = ""  # the register file it is in, as shown in evidence
    is_question: bool = False

    @cached_property
    def words(self) -> frozenset[str]:
        """The content words of the row's text."""
        return content_words(self.text)

    @cached_property
    def ref(self) -> str:
        """The id as compared with citations."""
        return same_id(self.id)

    @cached_property
    def _state(self) -> str:
        """The status without its remarks in brackets, lower case."""
        return re.sub(r"\(.*?\)", " ", self.status).lower().strip(" \t*_")

    @property
    def is_superseded(self) -> bool:
        """Whether the row is kept only as history."""
        return _supersession(self._state) is not None

    @property
    def is_estimate(self) -> bool:
        """Whether the row is our own reasoning: its status says so, or its id is an ``E`` one."""
        return not self.is_superseded and bool(_ESTIMATED.match(self._state) or re.match(r"E\d", self.ref))

    @property
    def is_general(self) -> bool:
        """Whether the fact is about the world (public, researched), not about this project."""
        return bool(re.match(r"\W*(?:public|research)", self._state))

    @property
    def is_answered(self) -> bool:
        """Whether a question needs no more asking."""
        partly = re.search(r"\b(?:part|partly|partially|half)\b", self._state)
        return bool(re.match(r"\W*(?:answered|checked)\b", self._state)) and not partly

    @property
    def is_sourced(self) -> bool:
        """Whether the source column names something."""
        return (self.source or "").strip(" -–—?.").lower() not in (
            "",
            "n/a",
            "na",
            "none",
            "todo",
            "tbc",
            "tbd",
            "unknown",
        )

    @property
    def replaced_by(self) -> list[str]:
        """The ids its status names as its replacements; what is in brackets does not count.

        >>> Row("F01", "x", "superseded by F02, F03 on 2031-03-05 (see F09)").replaced_by
        ['F2', 'F3']
        """
        return [same_id(i) for i in _IDS.findall(_supersession(self._state) or "")]

    def evidence(self) -> str:
        """The row as a finding quotes it."""
        return (
            f"{self.place + ' ' if self.place else ''}{self.id}: {self.text} ({self.status or 'no status'})"
        )


def current_rows(row: Row, by_ref: dict[str, Row]) -> list[Row]:
    """The rows that hold now in place of a superseded one, its replacements' own replacements followed.

    >>> rows = [Row("F1", "a", "superseded by F2"), Row("F2", "b", "superseded by F3"), Row("F3", "c", "stated")]
    >>> [r.id for r in current_rows(rows[0], {r.ref: r for r in rows})]
    ['F3']
    """
    out, seen, todo = [], {row.ref}, list(row.replaced_by)
    while todo:
        ref = todo.pop(0)
        if ref in seen or ref not in by_ref:
            continue
        seen.add(ref)
        if by_ref[ref].is_superseded:
            todo += by_ref[ref].replaced_by
        else:
            out.append(by_ref[ref])
    return out


_CELL = re.compile(r"(?<!\\)\|")
_DELIMITER = re.compile(r"\s*\|?(?:\s*:?-+:?\s*\|)*\s*:?-+:?\s*\|?\s*")
_TEXT_COLUMNS = ("fact", "question", "claim")


def _cells(line: str) -> list[str]:
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip().replace("\\|", "|") for c in _CELL.split(line)]


def _plain(cell: str) -> str:
    """A cell without struck-through marks around what still reads, links, tags or emphasis."""
    return re.sub(r"<[^<>]*>", "", _LINK.sub(r"\1", cell)).strip("*`~ ")


def _tables(text: str) -> Iterator[dict[str, str] | list[str]]:
    """Each table of a text: its lower-case column names as a list, then each row as ``{column: cell}``."""
    header: list[str] = []
    piped = False  # whether the table's rows start with a pipe: then a line that does not is no row
    lines = _prose(text).splitlines()
    for line, following in zip(lines, [*lines, ""][1:], strict=True):
        if not line.strip():
            continue  # a blank line (or a comment) between two rows
        if "|" not in line:
            header = []
        elif "|" in following and _DELIMITER.fullmatch(following):
            piped = line.lstrip().startswith("|")
            header = [_plain(c).lower().split("(")[0].strip() for c in _cells(line)]
            yield header
        elif header and not _DELIMITER.fullmatch(line) and (not piped or line.lstrip().startswith("|")):
            yield dict.fromkeys(header, "") | dict(zip(header, _cells(line), strict=False))


def _text_column(columns: Iterable[str]) -> str | None:
    """The column that holds a register's facts or questions, or ``None`` when the table is no register."""
    is_register = {"id", "status"} <= set(columns)
    return next((c for c in _TEXT_COLUMNS if c in columns), None) if is_register else None


def holds_facts(text: str) -> bool:
    """Whether a text holds a register of facts, with rows or none yet.

    >>> holds_facts("| Id | Fact | Status |\\n|---|---|---|\\n"), holds_facts("| Id | Fact |\\n|---|---|\\n")
    (True, False)
    """
    return any(isinstance(t, list) and _text_column(t) not in (None, "question") for t in _tables(text))


def parse_register(text: str, *, place: str = "") -> list[Row]:
    """The rows of every table in ``text`` that has an ``Id``, a ``Status`` and a fact or question column.

    >>> parse_register("| Id | Question | Status |\\n|---|---|---|\\n| **Q1** | Which day? | asked |")[0].text
    'Which day?'
    """
    rows = []
    for cells in _tables(text):
        column = _text_column(cells)
        if isinstance(cells, list) or column is None or not _plain(cells["id"]):
            continue
        rows.append(
            Row(
                id=_plain(cells["id"]),
                text=cells[column].replace("~~", "").strip(),
                status=_plain(_STRUCK.sub("", cells["status"])),
                source=cells.get("source", cells.get("sources")),
                date=cells.get("date", ""),
                answer=cells.get("answer", ""),
                place=place,
                is_question=column == "question",
            )
        )
    return rows


def parse_question_record(text: str, *, place: str = "") -> Row | None:
    """A qna record (flat ``key: value`` front matter with a ``question``) as a row, or ``None``.

    >>> parse_question_record("---\\nid: q-1\\nquestion: Which day?\\nstatus: answered\\n---\\n").is_answered
    True
    """
    m = _FRONT_MATTER.match(text)
    found = re.findall(r"^([A-Za-z_]\w*):[ \t]*(.*?)[ \t]*$", m[1], re.M) if m else []
    meta = {k: v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v for k, v in found}
    if not meta.get("question"):
        return None
    return Row(
        id=meta.get("id", ""),
        text=meta["question"],
        status=meta.get("status", "open"),
        answer=meta.get("working_answer", ""),
        place=place,
        is_question=True,
    )


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def parse_day(text: str) -> dt.date | None:
    """The first date in a text: ISO (the day may be missing), ``YYYYMMDD``, or ``2 May 2031``.

    >>> [str(parse_day(t)) for t in ("2031-03-05T10:00Z", "20310305", "2031-03", "5 March 2031", "soon")]
    ['2031-03-05', '2031-03-05', '2031-03-01', '2031-03-05', 'None']
    """
    if m := re.search(r"(?<!\d)(\d{4})-?(\d{2})(?:-?(\d{2}))?(?!\d)", text or ""):
        year, month, day = m[1], m[2], m[3] or 1
    elif (m := re.search(r"(?<!\d)(\d{1,2}) ([A-Za-z]{3})[a-z]*\.? (\d{4})", text or "")) and m[
        2
    ].lower() in _MONTHS:
        year, month, day = m[3], _MONTHS.index(m[2].lower()) + 1, m[1]
    else:
        return None
    try:
        return dt.date(int(year), int(month), int(day))
    except ValueError:
        return None


# ------------------------------------------------------------------ pages

_PAST = re.compile(
    r"\b(superseded|no longer|formerly|previously|(?<!\bis )(?<!\bare )used to|originally|at first)\b", re.I
)
_HISTORY = re.compile(
    r"\W*(?:[\w’'-]+\s)?(?:history|change ?log|log|archive)\W*|.*\bsuperseded\b.*|history of .*", re.I
)


@dataclass(frozen=True)
class Sentence:
    """One sentence of a page: where it starts, the headings above it, and the ids it cites."""

    text: str
    line: int
    headings: tuple[str, ...] = ()
    quoted: bool = False  # in a block quote: what someone said, not what the page says
    nth: int = 1  # counts the sentences of the page that read the same

    @cached_property
    def _kept(self) -> str:
        return _STRUCK.sub(" ", self.text)

    @cached_property
    def said(self) -> str:
        """The text as a claim: citations, struck-out words and link targets removed."""
        text = _WIKI_LINK.sub(r"\1", _CITATION.sub(" ", self._kept))
        return " ".join(re.sub(r"\[[ xX]\]", " ", _LINK.sub(r"\1", text)).split())

    @cached_property
    def words(self) -> frozenset[str]:
        """The content words of the claim."""
        return content_words(self.said)

    @cached_property
    def citations(self) -> str:
        """What the brackets that cite an id say, the id included."""
        return " ".join(a or b for a, b in _CITATION.findall(self._kept))

    @cached_property
    def cited(self) -> tuple[str, ...]:
        """The ids in square brackets, outside struck-out text, as :func:`same_id` writes them."""
        return tuple(dict.fromkeys(same_id(i) for i in _IDS.findall(self.citations)))

    @cached_property
    def is_history(self) -> bool:
        """Whether it is about the past: it says so, quotes someone, or sits under a history or log heading."""
        return (
            self.quoted or bool(_PAST.search(self.said)) or any(_HISTORY.fullmatch(h) for h in self.headings)
        )


PAGE_SUFFIXES = (".md", ".markdown")


@dataclass(frozen=True)
class Page:
    """One derived page: its path as shown, its text, and the kind its place has in the profile."""

    path: str
    text: str
    kind: str = "notes"
    audience: str = "private"
    name: str = ""  # its path within its knowledge target, folders included

    @property
    def is_prose(self) -> bool:
        """Whether it is a page to read; any other file is only searched for private terms."""
        return self.path.lower().endswith(PAGE_SUFFIXES)

    @cached_property
    def sentences(self) -> tuple[Sentence, ...]:
        """Its sentences; a paragraph is read whole. Front matter, code, comments and URLs are left out."""
        seen: Counter[str] = Counter()
        out = []
        for headings, quoted, block in self._blocks():
            text = " ".join(part for _, part in block)
            lines = [n for n, _ in block]
            offsets = [0, *accumulate(len(part) + 1 for _, part in block)][:-1]
            begin = 0
            for end, following in [(m.start(), m.end()) for m in _SENTENCE_END.finditer(text)] + [
                (len(text),) * 2
            ]:
                said = text[begin:end]
                if re.search(r"\w", said):
                    same = " ".join(_WORD.findall(said.lower()))
                    seen[same] += 1
                    line = lines[bisect_right(offsets, begin) - 1]
                    out.append(Sentence(said, line, headings, quoted, nth=seen[same]))
                begin = following
        return tuple(out)

    def _blocks(self) -> Iterator[tuple[tuple[str, ...], bool, list[tuple[int, str]]]]:
        """``(headings, quoted, [(line number, text)])`` of each paragraph, list item and table row."""
        headings: dict[int, str] = {}
        block: list[tuple[int, str]] = []
        was_quoted = was_row = False
        for n, line in enumerate(_UNSAID.sub(" ", _DEFINITION.sub("", _prose(self.text))).splitlines(), 1):
            heading = re.match(r"(#{1,6})\s+(.*)", line)
            quoted = line.lstrip().startswith(">")
            line = re.sub(r"^\s*(?:>\s?)+", "", line)
            is_row = line.lstrip().startswith("|")
            item = _ITEM.match(line)
            empty = not re.search(r"\w", line)
            if block and (heading or empty or item or is_row or was_row or quoted != was_quoted):
                yield tuple(headings.values()), was_quoted, block
                block = []
            if heading:
                level = len(heading[1])
                headings = {k: v for k, v in headings.items() if k < level} | {level: heading[2]}
            elif not empty:
                block.append((n, line[item.end() :].strip() if item else line.strip()))
            was_quoted, was_row = quoted, is_row
        if block:
            yield tuple(headings.values()), was_quoted, block


def find_term(term: str, text: str) -> Iterable[int]:
    """Where a name occurs in a raw text, however it is written there: case, line breaks, markup, a slug.

    >>> [len(list(find_term("Ada Loaf", t))) for t in ("ask _ada loaf_", "/ada-loaf/x", "Ada\\nLoaf", "Adaloafs")]
    [1, 1, 1, 0]
    """
    words = [w for w in re.split(r"[\s_-]+", term) if re.search(r"[^\W_]", w)]
    if not words:
        return []
    begins, ends = (r"[^\W_]" if re.match(r"[^\W_]", c) else "" for c in (words[0][0], words[-1][-1]))
    pattern = r"[\W_]+".join(map(re.escape, words))
    pattern = (f"(?<!{begins})" if begins else "") + pattern + (f"(?!{ends})" if ends else "")
    return [m.start() for m in re.finditer(pattern, text, re.I)]
