# SPDX-License-Identifier: MIT
"""Uploads that wait for a job: what an app's users send is kept here until somebody files it.

A web request must not file anything itself: that reads the whole raw place, may ask GitHub
whether the place is private, and can take a while. So an upload is checked, stored once and
*waits* (:func:`accept`); a job that a person starts, ``ingest take-uploads``
(:func:`ingest.tools.take_uploads`), files what waits (:func:`waiting`, :func:`settle`).
Nothing here starts that job, signs anyone in or speaks HTTP: the route is :mod:`ingest.web`.

**The queue** (seam ``queue=``) is a ``MutableMapping`` of bytes: a folder by default
(:func:`folder_queue`), a ``dict`` in tests, or another store that both the app and the job
reach. An upload has two keys, ``<day>/<person>-<content>/content`` and ``.../upload.json``.
The second is written last, and stays when the content has been filed and taken away: it says
that these bytes came already, and the caps of the day are counted from it.

**Stored once** means once for each person: the same bytes under any name, on any day, are
the upload that is there already. That another person sent them too is not said, since it
would tell what others have; filing finds that out.

**What may come in** is checked on the bytes, not on what the sender says of them. A file's
name must end in one of :data:`TYPES`, and its bytes must be of that type. The caps are the
profile's ``[limits]`` (:class:`ingest.intake.Limits`), and :data:`UPLOAD_LIMITS` for those it
does not give: an open door always has every cap. Those of a day are in UTC.

>>> queue = {}
>>> menu, is_new = accept(b"%PDF-1.7 menu", name="menu.pdf", who="ada", queue=queue)
>>> is_new, menu["state"], accept(b"%PDF-1.7 menu", name="again.pdf", who="ada", queue=queue)[1]
(True, 'waiting', False)
>>> [u["name"] for u in uploads_of("ada", queue=queue)], uploads_of("bob", queue=queue)
(['menu.pdf'], [])
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from collections.abc import Callable, Iterator, Mapping, MutableMapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from ingest.intake import DayCount, Limits, check_size
from ingest.items import Item, now_iso
from ingest.record import _folder_of, folder_store
from ingest.state import one_at_a_time

__all__ = [
    "TYPES",
    "UPLOAD_LIMITS",
    "WrongUpload",
    "accept",
    "check_name",
    "folder_queue",
    "item_of",
    "settle",
    "upload_limits",
    "uploads_of",
    "waiting",
]

_CONTENT, _ENTRY = "content", "upload.json"
_LONGEST_NAME = 120  # bytes: a file system takes 255, and a folder's path comes before it
_IN_THIS_PROCESS = threading.Lock()  # for a queue that is not a folder


class WrongUpload(ValueError):
    """A file that is not taken for what it is: its name, its type, or that it is empty."""


def _is_text(data: bytes) -> bool:
    """Whether the bytes are UTF-8 text, without the control characters that no text has."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not re.search(r"[\x00-\x08\x0e-\x1f\x7f]", text)


def _starts(*with_: bytes) -> Callable[[bytes], bool]:
    return lambda data: data.startswith(with_)


#: What may be sent: the ending of a file's name, and whether bytes are of that type. A check
#: tells what a file is, not that it is harmless. Pass another mapping as ``types=`` to take
#: other files.
TYPES: Mapping[str, Callable[[bytes], bool]] = {
    "pdf": _starts(b"%PDF-"),
    "png": _starts(b"\x89PNG\r\n\x1a\n"),
    "jpg": _starts(b"\xff\xd8\xff"),
    "jpeg": _starts(b"\xff\xd8\xff"),
    "webp": lambda data: data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    "txt": _is_text,
    "md": _is_text,
    "csv": _is_text,
}

#: The caps of an open door, for those that a profile's ``[limits]`` does not give.
UPLOAD_LIMITS = Limits(
    item_bytes=25_000_000,
    person_items_per_day=20,
    person_bytes_per_day=100_000_000,
    items_per_day=500,
    bytes_per_day=2_000_000_000,
)


def upload_limits(limits: Limits = Limits()) -> Limits:
    """The caps ``limits``, and those of :data:`UPLOAD_LIMITS` where it has none.

    >>> upload_limits(Limits(person_items_per_day=3)).person_items_per_day, upload_limits().item_bytes
    (3, 25000000)
    """
    return replace(UPLOAD_LIMITS, **{name: cap for name, cap in asdict(limits).items() if cap is not None})


def folder_queue(path: str | Path) -> MutableMapping[str, bytes]:
    """The default queue: a folder, made if need be, that its owner alone can open."""
    path = Path(path).expanduser()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder_store(path)


def check_name(name: str, *, types: Mapping[str, Callable[[bytes], bool]] = TYPES) -> str:
    """The name to file an upload under; :class:`WrongUpload` when its ending is not one of ``types``.

    Only the last part of a path is kept, and of that only what every file system takes.

    >>> check_name("../../C:/menus/Été 2031?.PDF"), check_name(".pdf")
    ('Été 2031_.pdf', 'upload.pdf')
    >>> check_name("menu.pdf.exe")
    Traceback (most recent call last):
    ...
    ingest.uploads.WrongUpload: a file's name must end in one of: .pdf, .png, .jpg, .jpeg, .webp, .txt, .md, .csv
    """
    last = re.split(r"[/\\]", unicodedata.normalize("NFC", name))[-1]
    stem, dot, ending = last.rpartition(".")
    ending = ending.strip().lower()
    if not dot or ending not in types:
        raise WrongUpload(f"a file's name must end in one of: {', '.join(f'.{t}' for t in types)}")
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" or c in " ._-()'" else "_" for c in stem)
    kept = kept.encode("utf-8")[: _LONGEST_NAME - len(ending) - 1].decode("utf-8", "ignore").strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", kept):  # Windows keeps these
        kept = f"_{kept}"
    return f"{kept or 'upload'}.{ending}"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _person(who: str) -> str:
    """A person in a key: an app's id may hold anything."""
    return _digest(who.encode("utf-8"))[:32]


def _entries(
    queue: Mapping[str, bytes], where: Callable[[str, str], bool] = lambda day, name: True
) -> Iterator[dict[str, Any]]:
    """The uploads whose day and folder ``where`` accepts: the others are not read."""
    for key in list(queue):
        day, _, rest = key.partition("/")
        name, _, last = rest.partition("/")
        if last == _ENTRY and where(day, name):
            yield json.loads(queue[key])


def _put(entry: Mapping[str, Any], queue: MutableMapping[str, bytes]) -> None:
    text = json.dumps(entry, ensure_ascii=False, indent=2)
    queue[f"{entry['key']}/{_ENTRY}"] = text.encode("utf-8")


def _alone(queue: MutableMapping[str, bytes]):
    """One upload at a time is counted and stored, so that two at once are not both the last allowed."""
    folder = _folder_of(queue)
    return _IN_THIS_PROCESS if folder is None else one_at_a_time(folder)


def accept(
    data: bytes,
    *,
    name: str,
    who: str,
    queue: MutableMapping[str, bytes],
    limits: Limits = UPLOAD_LIMITS,
    types: Mapping[str, Callable[[bytes], bool]] = TYPES,
) -> tuple[dict[str, Any], bool]:
    """Store what ``who`` sent, to wait for a job: the upload, and whether it is new.

    ``who`` is the app's own id of a person it has signed in. Raises :class:`WrongUpload`,
    :class:`ingest.items.TooLarge` or :class:`ingest.items.OverQuota`, and stores nothing then.
    What the person sent before is returned as it is, whatever the caps.
    """
    if not who:
        raise ValueError("an upload needs the id of whoever sent it")
    name = check_name(name, types=types)
    check_size(len(data), limits)
    if not data:
        raise WrongUpload("the file is empty")
    if not types[name.rpartition(".")[2]](data):
        raise WrongUpload(f"what is in the file is not what its name says (.{name.rpartition('.')[2]})")
    sha256 = _digest(data)
    folder = f"{_person(who)}-{sha256}"
    with _alone(queue):
        for entry in _entries(queue, lambda _, has: has == folder):
            return entry, False
        at = now_iso()
        today = _entries(queue, lambda day, _: day == at[:10])
        DayCount(({**e, "event": "received"} for e in today), limits, day=at[:10]).check(len(data), who=who)
        entry = {
            "key": f"{at[:10]}/{folder}",
            "id": folder,
            "who": who,
            "name": name,
            "bytes": len(data),
            "sha256": sha256,
            "at": at,
            "state": "waiting",
        }
        queue[f"{entry['key']}/{_CONTENT}"] = data
        _put(entry, queue)  # last: an upload is there only once its content is
    return entry, True


def _in_order(entries: Iterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda e: (e["at"], e["id"]))


def uploads_of(who: str, *, queue: Mapping[str, bytes]) -> list[dict[str, Any]]:
    """What one person sent, oldest first, filed or not."""
    mine = f"{_person(who)}-"
    return _in_order(e for e in _entries(queue, lambda _, name: name.startswith(mine)) if e["who"] == who)


def waiting(queue: Mapping[str, bytes]) -> list[dict[str, Any]]:
    """What waits to be filed, of everybody, oldest first."""
    return _in_order(e for e in _entries(queue) if e["state"] == "waiting")


def item_of(entry: Mapping[str, Any], *, queue: Mapping[str, bytes]) -> Item:
    """An upload as the item to file; ``ValueError`` when its content is not what was sent."""
    data = queue.get(f"{entry['key']}/{_CONTENT}")
    if data is None or _digest(data) != entry["sha256"]:
        raise ValueError("its content is gone from the queue, or is not what was sent")
    return Item(
        source=f"upload:{entry['id']}",
        parts={entry["name"]: data},
        kind="document",
        title=entry["name"].rpartition(".")[0],
        sent=entry["at"],
        received=entry["at"],
    )


def settle(entry: Mapping[str, Any], *, record: str, queue: MutableMapping[str, bytes]) -> None:
    """Note that an upload is filed, as ``record``, and take its content out of the queue."""
    _put({**entry, "state": "filed", "record": record, "filed_at": now_iso()}, queue)
    del queue[f"{entry['key']}/{_CONTENT}"]
