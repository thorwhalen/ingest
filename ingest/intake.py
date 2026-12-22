# SPDX-License-Identifier: MIT
"""Intake: how much one item may weigh, and the log of what came in.

Both sit where ``ingest file`` and ``ingest take`` (:mod:`ingest.tools`) let an item in,
whether a person ran it, a correspond rule, or an app for its users. Which user it was is
for that caller to say (``who=``); nothing here signs anyone in. Library code that calls
:func:`ingest.record.file_item` itself passes neither.

**The caps** are data, a profile's ``[limits]`` table (:class:`Limits`); without one there
is no cap. An item over its cap is refused whole, before anything of it is filed.

**The log** is append-only (:class:`JsonLines`, a file per profile in the state folder): one
event per thing that happened to an item (:data:`EVENTS`), with who sent it, where from, its
size and its record. The content of an item is never in it; the words of a title can be, as a
record's id is made of them, and a file's name is where it came from. So it is as private as
the index. :func:`usage` counts it, or any other events.

>>> log = []
>>> for size in (300, 500):
...     log.append(event("received", who="ada", source="upload:menu", bytes=size, now="2031-03-04T09:30:00Z"))
>>> log.append(event("refused", author="bob", source="mail:film", bytes=9_000, why="over 5,000 bytes"))
>>> counts = usage(log)
>>> counts["by_who"], counts["by_author"]
({'ada': {'received': 2, 'bytes': 800}}, {'bob': {'refused': 1}})
>>> counts["total"], [e["source"] for e in counts["refused"]]
({'received': 2, 'refused': 1, 'bytes': 800}, ['mail:film'])
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ingest.items import TooLarge, now_iso
from ingest.record import is_older

__all__ = ["EVENTS", "JsonLines", "Limits", "TooLarge", "check_size", "event", "usage"]

#: What can happen to an item. ``received``: a new record. ``duplicate``: what it holds was
#: filed already, by the same source or another. ``refused``: over a cap, nothing filed.
#: ``failed``: an error kept it out. ``integrated``: its record was marked so. ``dismissed``:
#: somebody saw that it was refused, and settled it otherwise.
EVENTS = ("received", "duplicate", "refused", "failed", "integrated", "dismissed")


@dataclass(frozen=True)
class Limits:
    """The caps of a profile, its ``[limits]`` table; ``None`` is no cap.

    A name or a value that is not understood is an error: a misspelt cap must not read as none.

    >>> Limits.from_dict({"item_bytes": 25_000_000})
    Limits(item_bytes=25000000)
    >>> Limits.from_dict({"items_bytes": 5})
    Traceback (most recent call last):
    ...
    ValueError: [limits] has no 'items_bytes' (there is: item_bytes)
    """

    item_bytes: int | None = None

    def __post_init__(self):
        for name, value in asdict(self).items():
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"[limits] {name} must be a whole number of bytes, not {value!r}")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Limits:
        """The caps from a parsed ``[limits]`` table."""
        known = [f.name for f in fields(cls)]
        for name in data:
            if name not in known:
                raise ValueError(f"[limits] has no {name!r} (there is: {', '.join(known)})")
        return cls(**data)


def check_size(size: int, limits: Limits) -> None:
    """:class:`TooLarge` when an item of ``size`` bytes, all its parts together, is over its cap."""
    if limits.item_bytes is not None and size > limits.item_bytes:
        raise TooLarge(size, limits.item_bytes)


def event(
    what: str,
    *,
    who: str = "",
    author: str = "",
    source: str = "",
    bytes: int | None = None,
    record: str = "",
    why: str = "",
    dated: str = "",
    now: str | None = None,
) -> dict[str, Any]:
    """One line of the log; what is not known is left out.

    ``who`` is the caller's word for who sent the item in, ``author`` the handle the item
    came with: anyone can choose a handle, so one never stands for the other. ``dated`` is
    the own date of an item that was refused: a record has its own.
    """
    if what not in EVENTS:
        raise ValueError(f"an event is one of {EVENTS}, not {what!r}")
    said = {
        "who": who,
        "author": author,
        "source": source,
        "bytes": bytes,
        "record": record,
        "why": why,
        "dated": dated,
    }
    known = {k: v if k == "bytes" else str(v) for k, v in said.items() if v not in ("", None)}
    return {"at": now or now_iso(), "event": what, **known}


_APPENDING = threading.Lock()  # threads; the append mode keeps processes apart, but on Windows


def _open_private(path: str, flags: int) -> int:
    """Open a file that its owner alone may read, also one that was there already."""
    fd = os.open(path, flags, 0o600)
    if hasattr(os, "fchmod"):
        with suppress(OSError):  # not every file system has modes
            os.fchmod(fd, 0o600)
    return fd


class JsonLines:
    """An append-only log in one file, a JSON object a line, readable by its owner only.

    Each event is one write at the end of the file. A line that cannot be read, such as one
    cut short when a machine went down, is passed over, and the next event starts a new line.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()

    def append(self, entry: Mapping[str, Any]) -> None:
        """Add one event; ``OSError`` when it could not be written whole."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry).encode("ascii") + b"\n"
        with _APPENDING, open(self.path, "a+b", buffering=0, opener=_open_private) as f:
            if f.seek(0, os.SEEK_END):
                f.seek(-1, os.SEEK_END)
                line = line if f.read(1) == b"\n" else b"\n" + line
            if f.write(line) != len(line):
                raise OSError("the event was written only in part")

    def __iter__(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with self.path.open("rb") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(entry, dict) and isinstance(entry.get("event"), str):
                    yield entry


def _utc(when: str) -> str:
    """A date or a time as the log writes them, in UTC, which is meant when no offset is given.

    >>> _utc("2031-03-04"), _utc("2031-03-04T10:30:00+02:00")
    ('2031-03-04T00:00:00Z', '2031-03-04T08:30:00Z')
    """
    try:
        at = datetime.fromisoformat(when)
        at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError(
            f"since is a date or a time (2031-03-04, 2031-03-04T09:30:00Z), not {when!r}"
        ) from None
    return at.replace(microsecond=0, tzinfo=None).isoformat() + "Z"


def usage(
    events: Iterable[Mapping[str, Any]], *, since: str = "", date_of: Callable[[str], str] = lambda _: ""
) -> dict[str, Any]:
    """How many events of each kind, and the bytes received, since a date or a time.

    In all (``total``), ``by_who`` sent them, and ``by_author`` for those whose caller did not
    say who. ``refused`` are the last refusals that are not settled: neither has that source
    come in since from the same sender, nor was it ``dismissed``. An older item of the source
    that is delivered again (a ``duplicate`` of another size), or whose record is dated
    before the refused one (``date_of`` gives the date of a record, by its id), settles nothing,
    unless it has the size of the refused one.
    """
    since = _utc(since) if since else ""
    counts: dict[str, dict[str, dict[str, int]]] = {"total": {}, "by_who": {}, "by_author": {}}
    refused: dict[tuple[str, ...], Mapping[str, Any]] = {}
    for e in events:
        if str(e.get("at", "")) < since:
            continue
        what = e["event"]
        # A file's name is no identity: two people send a `report.pdf` each
        sent = tuple(str(e.get(k, "")) for k in ("source", "who", "author"))
        whose = ("by_who", str(e["who"])) if e.get("who") else ("by_author", str(e.get("author", "")))
        for row in (counts["total"].setdefault("", {}), counts[whose[0]].setdefault(whose[1], {})):
            row[what] = row.get(what, 0) + 1
            if what == "received":
                size = e.get("bytes")
                row["bytes"] = row.get("bytes", 0) + (size if type(size) is int else 0)
        if (was := refused.get(sent)) and what in ("received", "duplicate"):
            settles = e.get("bytes") == was.get("bytes")
            if what == "received" and not settles:
                than = str(was.get("dated", ""))
                settles = not (than and is_older(date_of(str(e.get("record", ""))), than))
            if settles:
                del refused[sent]
        if what == "refused":
            refused.pop(sent, None)  # to the end: they are in the order of the last refusal
            refused[sent] = e
        if what == "dismissed":
            refused = {k: v for k, v in refused.items() if k[0] != sent[0]}

    def ordered(row: dict[str, int]) -> dict[str, int]:
        others = sorted(set(row) - {*EVENTS, "bytes"})
        return {k: row[k] for k in (*EVENTS, *others, "bytes") if k in row}

    return {
        "total": ordered(counts["total"].get("", {})),
        **{by: {k: ordered(row) for k, row in sorted(counts[by].items())} for by in ("by_who", "by_author")},
        "refused": list(refused.values()),
    }
