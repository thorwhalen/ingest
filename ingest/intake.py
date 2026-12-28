# SPDX-License-Identifier: MIT
"""Intake: how much one item may weigh, how much may come in a day, and the log of what came in.

Both sit where ``ingest file`` and ``ingest take`` (:mod:`ingest.tools`) let an item in,
whether a person ran it, a correspond rule, or an app for its users. Which user it was is
for that caller to say (``who=``); nothing here signs anyone in. Library code that calls
:func:`ingest.record.file_item` itself passes neither.

**The caps** are data, a profile's ``[limits]`` table (:class:`Limits`); without one there
is no cap. An item over its cap is refused whole, before anything of it is filed. Those of a
day (:class:`DayCount`) count, from the log, the new records of that day, in UTC: what was
filed already takes nothing. A person is the one that ``who=`` names; an item that names
nobody (the owner's own) counts only in the day's total. An author is not a person here:
anyone can choose a handle. The name is compared as it is given: an app passes its own id of
the person, not what they typed. A refusal says how much came in, of everybody when that is
the cap: an app words its own for its users.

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
from operator import itemgetter
from pathlib import Path
from typing import Any

from ingest.items import OverQuota, TooLarge, now_iso
from ingest.record import is_older, names_of_record, names_of_refusal

__all__ = [
    "EVENTS",
    "DayCount",
    "JsonLines",
    "Limits",
    "OverQuota",
    "TooLarge",
    "check_size",
    "event",
    "usage",
]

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
    Limits(item_bytes=25000000, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None)
    >>> Limits.from_dict({"items_bytes": 5})
    Traceback (most recent call last):
    ...
    ValueError: [limits] has no 'items_bytes' (there is: item_bytes, person_items_per_day, ...)
    """

    item_bytes: int | None = None
    person_items_per_day: int | None = None
    person_bytes_per_day: int | None = None
    items_per_day: int | None = None
    bytes_per_day: int | None = None

    @property
    def of_a_day(self) -> bool:
        """Whether any of them is about a whole day."""
        return any(value is not None for name, value in asdict(self).items() if name.endswith("_per_day"))

    def __post_init__(self):
        for name, value in asdict(self).items():
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(
                    f"[limits] {name} must be a whole number{' of bytes' if 'bytes' in name else ''}, not {value!r}"
                )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Limits:
        """The caps from a parsed ``[limits]`` table."""
        known_keys(data, [f.name for f in fields(cls)], "[limits]")
        return cls(**data)


def known_keys(table: Mapping[str, Any], known: Iterable[str], where: str) -> None:
    """Refuse a key of a settings table that is not ``known``, naming those that are: a misspelt key is never passed over."""
    known = list(known)
    for name in table:
        if name not in known:
            raise ValueError(f"{where} has no {name!r} (there is: {', '.join(known)})")


def check_size(size: int, limits: Limits) -> None:
    """:class:`TooLarge` when an item of ``size`` bytes, all its parts together, is over its cap."""
    if limits.item_bytes is not None and size > limits.item_bytes:
        raise TooLarge(size, limits.item_bytes)


class DayCount:
    """What came in on one day, and whether one more item may.

    Give it what was filed as it is filed (:meth:`add`): the log is read once.

    >>> log = [event("received", who="ada", bytes=300, now="2031-03-04T09:30:00Z")]
    >>> day = DayCount(log, Limits(person_items_per_day=2, bytes_per_day=1000), day="2031-03-04")
    >>> day.check(500, who="ada")
    >>> day.add(500, who="ada")
    >>> day.check(1, who="ada")
    Traceback (most recent call last):
    ...
    ingest.items.OverQuota: ada has sent 2 items on 2031-03-04 (UTC), and may send 2 a day ([limits] person_items_per_day)
    >>> day.check(200, who="bob")
    >>> day.check(300, who="bob")
    Traceback (most recent call last):
    ...
    ingest.items.OverQuota: 300 bytes more than the 800 of 2031-03-04 (UTC) is over 1,000 bytes a day ([limits] bytes_per_day)
    """

    def __init__(self, events: Iterable[Mapping[str, Any]], limits: Limits, *, day: str = ""):
        self.limits, self.day = limits, day or now_iso()[:10]
        self._of: dict[str, list[int]] = {}  # items and bytes: of all under "", of a person by name
        for e in events if limits.of_a_day else ():
            if e.get("event") == "received" and str(e.get("at", ""))[:10] == self.day:
                size = e.get("bytes")
                self.add(size if type(size) is int else 0, who=str(e.get("who", "")))

    def add(self, size: int, *, who: str = "") -> None:
        """Count one new record."""
        for name in {"", who}:
            count = self._of.setdefault(name, [0, 0])
            count[0] += 1
            count[1] += size

    def check(self, size: int, *, who: str = "") -> None:
        """:class:`OverQuota` when one more item, of ``size`` bytes, would be over a cap of the day."""
        rows = [(who, "person_"), ("", "")] if who else [("", "")]
        a_day = {
            (whose, k): getattr(self.limits, f"{whose}{k}_per_day")
            for _, whose in rows
            for k in ("bytes", "items")
        }
        for (whose, k), most in a_day.items():
            if most is not None and most < (size if k == "bytes" else 1):  # an empty day would not do
                what = f"{size:,} bytes are" if k == "bytes" else "one item is"
                why = f"{what} over the {most:,} of any day ([limits] {whose}{k}_per_day)"
                raise OverQuota(why, size=size, ever=False)
        for name, whose in rows:
            items, held = self._of.get(name, (0, 0))
            most = {k: a_day[whose, k] for k in ("items", "bytes")}
            on, sender = f"{self.day} (UTC)", f"{name} has sent" if name else "there came in"
            if most["bytes"] is not None and held + size > most["bytes"]:
                said = f"{size:,} bytes more than the {held:,}{f' of {name}' if name else ''} of {on} is over"
                cap = f"{most['bytes']:,} bytes a day ([limits] {whose}bytes_per_day)"
                raise OverQuota(f"{said} {cap}", size=size)
            if most["items"] is not None and items >= most["items"]:
                may = "may send" if name else "the cap is"
                cap = f"{may} {most['items']:,} a day ([limits] {whose}items_per_day)"
                raise OverQuota(f"{sender} {items:,} items on {on}, and {cap}", size=size)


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
    key: str = "",
    text_key: str = "",
    now: str | None = None,
) -> dict[str, Any]:
    """One line of the log; what is not known is left out.

    ``who`` is the caller's word for who sent the item in, ``author`` the handle the item
    came with: anyone can choose a handle, so one never stands for the other. ``dated``,
    ``key`` and ``text_key`` are the own date and the keys of an item that was refused, whole and
    by its text alone (:func:`ingest.record.names_of`): a record has its own.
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
        "key": key,
        "text_key": text_key,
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

    def check_writable(self) -> None:
        """``OSError`` when an event could not be added now."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "ab", opener=_open_private):
            pass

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


def came_first(events: Iterable[Mapping[str, Any]]) -> Callable[..., bool]:
    """Whether an item that was refused then came before its source last said what a record holds.

    It is asked with the item's key and source, the record, and the time (``""``: only when it
    was filed) at which the source said that again. A record that had been refused itself came
    when that was first, or when the log says that it came again since, and the item was not
    refused again after that. Otherwise the log says when, or else the record: its own line may
    be missing, or not be there yet. ``also`` are other names the refusal may be under, when the
    item is not to the byte what was refused, or that was not read
    (:func:`ingest.record.names_of`).

    A refusal that was not read is known by its source, size and date alone, so a new version of
    the very same size and date passes for it: it is kept as an older one, and what stood stands
    until the question is answered, also when what the record holds has that size and date too.
    That happens once for each: when two of that size have come in, one is taken for it, and a
    further one is a new version of a record of that size.

    >>> log = [event("refused", key="v1", source="s"), event("received", record="r2", source="s"), event("refused", key="v3")]
    >>> before = came_first(log)
    >>> [before(key, "s", {"id": "r2", "key": "v2"}, "") for key in ("v1", "v3", "never refused")]
    [True, False, False]
    """
    refused: dict[str, tuple[int, str]] = {}  # when an item was refused first
    refused_last: dict[str, int] = {}
    came: dict[tuple[str, str], int] = {}
    repeated: dict[tuple[str, str], int] = {}  # what was filed already, and came again
    unread: dict[tuple[str, str], dict[str, int]] = {}  # by source and size: how many came in since
    spent: set[str] = set()  # names of what was not read, of whose size two came in since
    for n, e in enumerate(events):
        same_size = unread.setdefault((str(e.get("source", "")), str(e.get("bytes", ""))), {})
        if e["event"] == "refused":
            for kind, name in names_of_refusal(e).items():
                refused.setdefault(name, (n, str(e.get("at", ""))))
                refused_last[name] = n
                if kind == "unread":
                    same_size[name] = 0
                    spent.discard(name)
        if e["event"] == "received":
            for name in [*same_size]:
                same_size[name] += 1
                if same_size[name] == 2:
                    spent.add(name)
        if e["event"] in ("received", "duplicate"):
            what = str(e.get("source", "")), str(e.get("record", ""))
            came[what] = n
            if e["event"] == "duplicate":
                repeated[what] = n

    def before(
        key: str, source: str, record: Mapping[str, Any], again: str, also: Iterable[str] = ()
    ) -> bool:
        # the text of the record itself says that the item is a further change of it, not older
        its_own = names_of_record(record)
        others = {*also} - {its_own.get("text_key", ""), ""} - ({its_own.get("unread", "")} & spent)
        if not (names := [name for name in {key, *others} if name in refused]):
            return False
        n, at = min(refused[name] for name in names)
        if again and at < again:
            return True
        this = source, str(record.get("id", ""))
        if first := refused.get(str(record.get("key", ""))):
            return n < first[0] or max(refused_last[name] for name in names) < repeated.get(this, -1)
        return n < came.get(this, -1) or at < str(record.get("captured", ""))

    return before


def _is_a_name(source: str) -> bool:
    """Whether a source is only the name of a file: two people send a ``report.pdf`` each."""
    return source.startswith("file:")


def usage(
    events: Iterable[Mapping[str, Any]],
    *,
    since: str = "",
    date_of: Callable[[str], str] = lambda _: "",
    record_of: Callable[[str], Mapping[str, Any]] = lambda _: {},
) -> dict[str, Any]:
    """How many events of each kind, and the bytes received, since a date or a time.

    In all (``total``), ``by_who`` sent them, and ``by_author`` for those whose caller did not
    say who. An item refused each time it is sent counts as one ``refused``. The row ``refused``
    are the last refusals that are not settled: neither has that source come in since from the
    same sender, nor was it ``dismissed``. An older item of the source that is delivered again
    (a ``duplicate`` of another size), or whose record is dated before the refused one
    (``date_of`` gives the date of a record, by its id), or that was filed as an older one and
    that the source did not go back to, settles nothing, unless it is the refused one
    (``record_of`` gives a record by its id, which tells; else its size does). A source that is a
    file's name says little: files of one name refused from one sender are each named until they
    come in themselves, but for those that were not read and have the same size, which nothing
    tells apart. (A single one that was not read is settled by the next file of that name.) One
    refused before it was read, and then one of its size and date that was read, are one item.
    """
    since = _utc(since) if since else ""
    counts: dict[str, dict[str, dict[str, int]]] = {"total": {}, "by_who": {}, "by_author": {}}
    # by source and sender, then by item when the source is only a file's name
    refused: dict[tuple[str, ...], dict[str, tuple[int, Mapping[str, Any]]]] = {}
    earlier: dict[tuple[str, ...], set[str]] = {}  # names of what another source said before that
    seen: set[tuple[str, ...]] = set()
    several: set[tuple[str, ...]] = set()

    def settled(e: Mapping[str, Any], sent: tuple[str, ...]) -> list[str]:
        """Which of the refused items of a sender are settled by what came in."""
        waiting = {item: was for item, (_, was) in refused.get(sent, {}).items()}
        if not waiting:
            return []
        record = record_of(str(e.get("record", "")))
        source = record.get("source")
        is_its_own = isinstance(source, Mapping) and source.get("ref") == e.get("source")
        came = {*names_of_record(record).values()} - {""} if is_its_own else set()
        unread = [item for item, was in waiting.items() if not was.get("key")]
        same_size = [item for item, was in waiting.items() if e.get("bytes") == was.get("bytes")]
        if came:
            same = [i for i, was in waiting.items() if came & {str(was.get(k)) for k in ("key", "text_key")}]
            same_size = [item for item in same_size if item in unread]
            # the same file may have been refused unread, then once it was read
            if same or same_size:
                return same + (same_size if len(unread) == 1 or not same and len(same_size) == 1 else [])
        elif same_size:
            return same_size if len(same_size) == 1 else []
        is_older_one = record.get("older_than") and not record.get("returned")
        if e["event"] != "received" or is_older_one or sent in several or came & earlier.get(sent, set()):
            return []
        # else a later version of it, unless it is dated before. A file's name does not say so much
        waiting = {i: was for i, was in waiting.items() if i in unread or not (came and _is_a_name(sent[0]))}
        dates = {item: str(was.get("dated", "")) for item, was in waiting.items()}
        dated = date_of(str(e.get("record", ""))) if any(dates.values()) else ""
        return [item for item, than in dates.items() if not (than and is_older(dated, than))]

    def count(e: Mapping[str, Any]) -> None:
        what = e["event"]
        whose = ("by_who", str(e["who"])) if e.get("who") else ("by_author", str(e.get("author", "")))
        for row in (counts["total"].setdefault("", {}), counts[whose[0]].setdefault(whose[1], {})):
            row[what] = row.get(what, 0) + 1
            if what == "received":
                size = e.get("bytes")
                row["bytes"] = row.get("bytes", 0) + (size if type(size) is int else 0)

    for n, e in enumerate(events):  # what settles a refusal may come before ``since``
        what, is_counted = e["event"], str(e.get("at", "")) >= since
        # A file's name is no identity: two people send a `report.pdf` each
        sent = tuple(str(e.get(k, "")) for k in ("source", "who", "author"))
        if what in ("received", "duplicate"):
            for item in settled(e, sent):
                del refused[sent][item]
        if what == "refused":
            names = names_of_refusal(e)
            item = names.get("text_key") or next(iter(names.values()))
            waiting = refused.setdefault(sent, {})
            # it may have been refused before it was read, and wait under the name it had then
            unread = names_of_refusal({**e, "key": ""})["unread"]
            called = {item, unread} if unread in waiting else {item}
            if is_counted:
                is_counted = not any((*sent, name) in seen for name in called)
                seen.add((*sent, item))
            if _is_a_name(sent[0]) and unread != item:
                waiting.pop(unread, None)
            if others := waiting.keys() - {item}:
                if _is_a_name(sent[0]):
                    several.add(sent)
                else:  # one thing: what it said last stands for what it said before
                    before = earlier.setdefault(sent, set())
                    for other in others:
                        before.update(names_of_refusal(waiting.pop(other)[1]).values())
                    before.difference_update(names.values())
            waiting[item] = (n, e)
        if what == "dismissed":
            refused = {k: v for k, v in refused.items() if k[0] != sent[0]}
        if is_counted:
            count(e)

    def ordered(row: dict[str, int]) -> dict[str, int]:
        others = sorted(set(row) - {*EVENTS, "bytes"})
        return {k: row[k] for k in (*EVENTS, *others, "bytes") if k in row}

    return {
        "total": ordered(counts["total"].get("", {})),
        **{by: {k: ordered(row) for k, row in sorted(counts[by].items())} for by in ("by_who", "by_author")},
        "refused": [
            e
            for _, e in sorted((said for of in refused.values() for said in of.values()), key=itemgetter(0))
            if str(e.get("at", "")) >= since
        ],
    }
