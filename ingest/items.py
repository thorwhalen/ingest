# SPDX-License-Identifier: MIT
"""Items: whatever arrives, normalised before it is filed.

An :class:`Item` is one incoming object (a message, a thread, a meeting's files, an
email, a document) with its parts kept as they came: ``parts`` maps a file name to the
exact bytes or text to file. Nothing here interprets the content; the item only says
where it came from (``source``), when (``sent``, ``received``) and by whom (``authors``,
handles as the platform gives them: people are acquaint's business, not this package's).

Three ways in:

- :meth:`Item.from_correspond`: one work item of a correspond processing rule (the JSON a
  rule's ``command`` receives on stdin, or one entry of ``correspond pending --json``).
  The message record is filed whole, as ``message.json``, so the copy loses nothing.
- :meth:`Item.from_path`: a file or a folder dropped somewhere (a transcript, a PDF, a
  meeting's notes), each file's bytes filed as they are.
- :func:`items_from_payload`: a rule command's whole payload, a list, or one item.

>>> item = Item.from_correspond({
...     "key": "notes/demo/m1", "context": "demo",
...     "message": {"id": "m1", "conversation": {"ref": "fake:example/demo"},
...                 "author": {"handle": "ada"}, "sent_at": "2031-03-02T09:30:00Z",
...                 "text": "Here are the menu notes.", "url": "https://example.org/m1"}})
>>> item.source, item.kind, item.authors, sorted(item.parts)
('fake:example/demo#m1', 'message', ('ada',), ['message.json', 'message.md'])
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

__all__ = ["KINDS", "Item", "TooLarge", "items_from_payload", "now_iso", "one_item", "slugify", "sub_folders"]

#: What an item can be. ``other`` when nothing fits; the kind only guides the skill.
KINDS = ("message", "thread", "email", "meeting", "document", "issue", "other")


_READ_AT_ONCE = 1 << 20


class TooLarge(ValueError):
    """An item over a cap. ``size`` is what it weighs, in bytes (at least, when it was not read to its end)."""

    def __init__(self, size: int, cap: int):
        super().__init__(f"{size:,} bytes is over the cap of {cap:,} bytes an item ([limits] item_bytes)")
        self.size = size


class OverQuota(ValueError):
    """An item over what may come in on one day. ``ever`` is false when no other day would take it either."""

    def __init__(self, why: str, *, size: int, ever: bool = True):
        super().__init__(why)
        self.size, self.ever = size, ever


def now_iso() -> str:
    """The current UTC time, to the second, ISO 8601 with a ``Z``."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(text: str, *, max_len: int = 48) -> str:
    """A short lowercase slug for a record id.

    >>> slugify("Ada's Wed 2 Dec notes — part 1/4!")
    'ada-s-wed-2-dec-notes-part-1-4'
    """
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].rstrip("-") or "item"


def sub_folders(folder: str | Path) -> list[str]:
    """The names of a folder's sub-folders that filing it leaves out (hidden ones aside), sorted."""
    return sorted(p.name for p in Path(folder).iterdir() if p.is_dir() and not p.name.startswith("."))


@dataclass(frozen=True)
class Item:
    """One incoming object, its parts verbatim."""

    source: str
    parts: Mapping[str, bytes | str]
    kind: str = "other"
    title: str = ""
    sent: str | None = None
    received: str = field(default_factory=now_iso)
    authors: tuple[str, ...] = ()
    url: str | None = None
    native: Mapping[str, Any] = field(default_factory=dict)
    #: The name its sender gave it, when no part has it: a profile's ``never_commit`` is about it too.
    sent_as: str = ""
    #: Other spellings of that name (as it was sent, before it was cleaned): ``never_commit`` is about them too.
    sent_also_as: tuple[str, ...] = ()

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}, not {self.kind!r}")
        if not self.parts:
            raise ValueError(f"an item needs at least one part (source {self.source!r})")
        object.__setattr__(self, "authors", tuple(self.authors))

    def part_bytes(self) -> dict[str, bytes]:
        """The parts as bytes (text is encoded as UTF-8)."""
        return {
            name: value.encode("utf-8") if isinstance(value, str) else bytes(value)
            for name, value in self.parts.items()
        }

    @classmethod
    def from_correspond(cls, work_item: Mapping[str, Any], *, kind: str | None = None) -> Item:
        """An item from one correspond work item (or a bare message record)."""
        message = work_item.get("message", work_item)
        conversation = message.get("conversation") or {}
        ref = conversation.get("ref") if isinstance(conversation, Mapping) else conversation
        message_id = str(message.get("id", ""))
        author = message.get("author") or {}
        if isinstance(author, Mapping):
            handle = author.get("handle") or author.get("id") or ""
        else:
            handle = str(author)
        text = message.get("body") or message.get("text") or ""
        first_line = text.strip().splitlines()[0] if text.strip() else message_id
        return cls(
            source=f"{ref}#{message_id}" if ref else message_id,
            parts={
                "message.json": json.dumps(message, indent=2, ensure_ascii=False, sort_keys=True),
                "message.md": text,
            },
            kind=kind or ("email" if str(ref).startswith(("email", "mail")) else "message"),
            title=first_line[:80],
            sent=message.get("sent_at"),
            authors=(handle,) if handle else (),
            url=message.get("url"),
            native={
                "context": work_item.get("context"),
                "subscription": work_item.get("subscription"),
                "rule": work_item.get("rule"),
                "work_item_key": work_item.get("key"),
                "edited": message.get("edited_at"),
            },
        )

    @classmethod
    def from_path(
        cls,
        path: str | Path,
        *,
        kind: str = "document",
        title: str | None = None,
        source: str | None = None,
        sent: str | None = None,
        authors: Iterable[str] = (),
        url: str | None = None,
        max_bytes: int | None = None,
    ) -> Item:
        """An item from a file, or from every file of a folder (one level: its sub-folders, named by
        :func:`sub_folders`, are not read; hidden files skipped).

        :class:`TooLarge` when they weigh more than ``max_bytes`` together, before any is read;
        a file that grows meanwhile is not read further than that.
        """
        path = Path(path).expanduser()
        if path.is_dir():
            files = sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith("."))
        elif path.is_file():
            files = [path]
        else:
            raise FileNotFoundError(f"nothing to ingest at {path}")
        if not files:
            inside = sub_folders(path) if path.is_dir() else []
            raise ValueError(
                f"the folder {path} holds no files"
                + (f" of its own; its sub-folders are not read: {', '.join(inside)}" if inside else "")
            )
        parts, left = {}, max_bytes
        if max_bytes is not None and (size := sum(p.stat().st_size for p in files)) > max_bytes:
            raise TooLarge(size, max_bytes)
        for p in files:
            with p.open("rb") as f:
                if left is None:
                    parts[p.name] = f.read()
                    continue
                read = bytearray()
                while more := f.read(min(_READ_AT_ONCE, left + 1)):
                    read += more
                    left -= len(more)
                    if left < 0:
                        raise TooLarge(max_bytes - left, max_bytes)
                parts[p.name] = bytes(read)
        return cls(
            source=source or f"file:{path.name}",
            parts=parts,
            kind=kind,
            title=title or path.stem.replace("_", " "),
            sent=sent,
            authors=tuple(authors),
            url=url,
        )


def items_from_payload(payload: Any) -> Iterator[Item]:
    """Items from a correspond rule command's payload (``{"rule", "items"}``), ``correspond read --json``
    (``{"messages"}``), a list of work items or messages, or one."""
    if isinstance(payload, Mapping):
        for key in ("items", "messages"):  # a rule command's payload; `correspond read --json`
            if key in payload:
                payload = payload[key]
                break
    if isinstance(payload, Mapping):
        payload = [payload]
    for work_item in payload:
        yield Item.from_correspond(work_item)


def one_item(items: Iterable[Item], *, title: str = "", kind: str = "thread") -> Item:
    """Several messages filed as one record (a thread, a multi-part message): all of them verbatim, in order.

    >>> a = Item(source="fake:d#1", parts={"message.json": "{}", "message.md": "one"}, sent="2031-03-02T09:30:00Z", authors=("ada",))
    >>> b = Item(source="fake:d#2", parts={"message.json": "{}", "message.md": "two"}, sent="2031-03-02T09:35:00Z", authors=("ada",))
    >>> t = one_item([a, b], title="Oven delivery")
    >>> t.source, t.sent, sorted(t.parts)
    ('fake:d#1+thread', '2031-03-02T09:30:00Z', ['messages.json', 'thread.md'])
    """
    items = sorted(items, key=lambda i: i.sent or i.received)
    if not items:
        raise ValueError("no items to combine")
    records = [json.loads(i.parts.get("message.json", "{}") or "{}") for i in items]
    text = "\n\n".join(
        f"## {i.sent or i.received} {', '.join(i.authors)}\n\n{i.parts.get('message.md', '')}" for i in items
    )
    source = f"{items[0].source}+thread"  # stable as the thread grows, so a fuller copy supersedes
    return Item(
        source=source,
        parts={
            "messages.json": json.dumps(records, indent=2, ensure_ascii=False, sort_keys=True),
            "thread.md": text,
        },
        kind=kind,
        title=title or items[0].title,
        sent=items[0].sent,
        authors=tuple(dict.fromkeys(a for i in items for a in i.authors)),
        url=items[0].url,
        native={"messages": len(items), "last_sent": items[-1].sent},
    )
