# SPDX-License-Identifier: MIT
"""Intake: how much one item may weigh, and the log of what came in.

Both sit at the door every item passes, whatever brought it: a person's ``ingest file``, a
correspond rule's ``ingest take``, or an app that calls :func:`ingest.tools.file` for its
users. Which user it was is for that caller to say (``who=``); nothing here signs anyone in.

**The caps** are data, a profile's ``[limits]`` table (:class:`Limits`); without one there
is no cap. An item over its cap is refused whole, before anything of it is filed.

**The log** is append-only: one event per item and per thing that happened to it
(:data:`EVENTS`), with who sent it, where from and its size, never its content or title.
:func:`usage` counts it. It is any object with ``append`` that can be iterated (seam
``events=``): a file of JSON lines per profile (:class:`JsonLines`), a list in tests.

>>> log = []
>>> for size in (300, 500):
...     log.append(event("received", who="ada", source="upload:menu", bytes=size, now="2031-03-04T09:30:00Z"))
>>> log.append(event("refused", who="bob", source="upload:film", bytes=9_000, why="over 5,000 bytes"))
>>> usage(log)["by_who"]["ada"]
{'received': 2, 'bytes': 800}
>>> usage(log)["total"]
{'received': 2, 'refused': 1, 'bytes': 800}
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from ingest.items import now_iso

__all__ = ["EVENTS", "JsonLines", "Limits", "TooLarge", "check_size", "event", "usage"]

#: What can happen to an item. ``received``: a new record. ``duplicate``: what it holds was
#: filed already, by the same source or another. ``refused``: over a cap, nothing filed.
#: ``failed``: an error kept it out. ``integrated``: its record was marked so.
EVENTS = ("received", "duplicate", "refused", "failed", "integrated")


class TooLarge(ValueError):
    """An item over a cap. ``size`` is what it weighs, in bytes."""

    def __init__(self, size: int, cap: int):
        super().__init__(f"{size:,} bytes is over the cap of {cap:,} bytes an item ([limits] item_bytes)")
        self.size = size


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
    source: str = "",
    bytes: int | None = None,
    record: str = "",
    why: str = "",
    now: str | None = None,
) -> dict[str, Any]:
    """One line of the log; what is not known is left out."""
    if what not in EVENTS:
        raise ValueError(f"an event is one of {EVENTS}, not {what!r}")
    said = {"who": who, "source": source, "bytes": bytes, "record": record, "why": why}
    return {"at": now or now_iso(), "event": what, **{k: v for k, v in said.items() if v not in ("", None)}}


_APPENDING = threading.Lock()  # threads; two processes are kept apart by the append mode


class JsonLines:
    """An append-only log in one file, a JSON object a line, readable by its owner only.

    Each event is one write at the end of the file. A line that cannot be read, such as one
    cut short when a machine went down, is passed over, and the next event starts a new line.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()

    def append(self, entry: Mapping[str, Any]) -> None:
        """Add one event."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(entry).encode("ascii") + b"\n"
        with (
            _APPENDING,
            open(self.path, "a+b", buffering=0, opener=lambda p, flags: os.open(p, flags, 0o600)) as f,
        ):
            if f.seek(0, os.SEEK_END):
                f.seek(-1, os.SEEK_END)
                line = line if f.read(1) == b"\n" else b"\n" + line
            f.write(line)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with self.path.open("rb") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and "event" in entry:
                    yield entry


def usage(events: Iterable[Mapping[str, Any]], *, since: str = "") -> dict[str, Any]:
    """How many events of each kind, and the bytes received: in all, and ``by_who`` sent them.

    ``since`` is a date or a UTC time as the log writes them (``2031-03-04``,
    ``2031-03-04T09:30:00Z``).
    """
    total: dict[str, int] = {}
    by_who: dict[str, dict[str, int]] = {}
    for e in events:
        if str(e.get("at", "")) < since:
            continue
        for counts in (total, by_who.setdefault(str(e.get("who", "")), {})):
            counts[e["event"]] = counts.get(e["event"], 0) + 1
            if e["event"] == "received":
                counts["bytes"] = counts.get("bytes", 0) + int(e.get("bytes", 0))
    order = (*EVENTS, "bytes")
    return {
        "total": {k: total[k] for k in order if k in total},
        "by_who": {
            who: {k: counts[k] for k in order if k in counts} for who, counts in sorted(by_who.items())
        },
    }
