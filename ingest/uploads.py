# SPDX-License-Identifier: MIT
"""Uploads that wait for a job: what an app's users send is kept here until somebody files it.

A web request must not file anything itself: that reads the whole raw place, may ask GitHub
whether the place is private, and can take a while. So an upload is checked, stored once and
*waits* (:func:`accept`); a job that a person starts, ``ingest take-uploads``
(:func:`ingest.tools.take_uploads`), files what waits (:func:`waiting`, :func:`item_of`, :func:`settle`).
Nothing here starts that job, signs anyone in or speaks HTTP: the route is :mod:`ingest.web`.

**The queue** (seam ``queue=``) is a ``MutableMapping`` of bytes: a folder by default
(:func:`folder_queue`), a ``dict`` in tests, or another store that both the app and the job
reach. It has three kinds of key, so that no request reads more than a few of them:

- ``content/<person>/<sha256>``: the bytes. **An upload waits as long as its content is
  there**; the job takes that away, and changes nothing else. Taking it away by hand is how
  to settle an upload that is not to be filed: the same bytes do not wait again after that.
- ``people/<person>.json``: what that person sent, waiting or taken. It is how the same bytes
  are known again.
- ``days/<day>.json``: what came in on a day, which its caps are counted from.

One that cannot be read counts as empty. Two uploads at once must not both be the last one
allowed, nor write one of these over the other's: ``lock=`` keeps them apart. By default it
holds for every process of the machine when the queue is a folder, and for one process
otherwise: an app that runs as several processes over another store passes a lock of its own, one
that can be entered again and again.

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
import os
import re
import threading
import unicodedata
from collections.abc import Callable, Iterable, Mapping, MutableMapping
from contextlib import AbstractContextManager, suppress
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from ingest.intake import DayCount, Limits, check_size
from ingest.items import Item, now_iso
from ingest.record import folder_of, folder_store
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
    "unreadable",
    "uploads_of",
    "waiting",
]

_LONGEST_NAME = 120
_FIELDS = {
    "who": (str,),
    "name": (str,),
    "bytes": (int, float),
    "sha256": (str,),
    "at": (str,),
}  # of an entry
_LONGEST_SENT_NAME = 1000  # the name as it was sent is kept up to this many characters
_IN_THIS_PROCESS = threading.Lock()  # for a queue that is not a folder


class WrongUpload(ValueError):
    """A file that is not taken for what it is: its name, its type, or that it is empty."""


def _is_text(data: bytes) -> bool:
    """Whether the bytes are UTF-8 text, without the control characters that no text has."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not re.search(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]", text)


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
    """The default queue: a folder, made if need be, that its owner alone can open.

    What is taken from it is deleted, and does not go to the system's trash.
    """
    from dol.atomic import atomic_delete

    path = Path(path).expanduser()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder_store(path, delete_func=atomic_delete)


def check_name(name: str, *, types: Mapping[str, Callable[[bytes], bool]] = TYPES) -> str:
    """The name to show an upload by; :class:`WrongUpload` when its ending is not one of ``types``.

    Only the last part of a path is kept, in letters, digits and plain punctuation. It is a
    title, never the name of a file: whoever sent it chose it.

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
    return f"{kept[:_LONGEST_NAME].strip(' .') or 'upload'}.{ending}"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _person(who: str) -> str:
    """A person in a key: an app's id may hold anything."""
    return _digest(who.encode("utf-8"))[:32]


def _content(entry: Mapping[str, Any]) -> str:
    return f"content/{_person(entry['who'])}/{entry['sha256']}"


def _read(queue: Mapping[str, bytes], key: str, kind: type) -> Any:
    """What a JSON key holds; an empty ``kind`` when it is not there or cannot be read."""
    try:
        held = json.loads(queue[key])
    except (KeyError, ValueError):
        return kind()
    return held if isinstance(held, kind) else kind()


def _is_entry(key: str, entry: Any) -> bool:
    """Whether ``entry``, under ``key`` in a person's list, is one of ours: right fields, of the right kinds."""
    return (
        isinstance(entry, dict)
        and all(type(entry.get(name)) in kinds for name, kinds in _FIELDS.items())  # (a bool is no size)
        and entry["sha256"] == key
        and isinstance(entry.get("sent_as", ""), str)
    )


def _sent_by(person: str, queue: Mapping[str, bytes]) -> dict[str, dict[str, Any]]:
    """A person's list, by sha256; what is no entry of ours (a file edited by hand) is passed over."""
    held = _read(queue, f"people/{person}.json", dict)
    return {k: e for k, e in held.items() if _is_entry(k, e)}


def _sent_name(name: str) -> str:
    """The last part of a name as it was sent (``""`` when it is too long to keep)."""
    last = re.split(r"[/\\]", unicodedata.normalize("NFC", name))[-1]
    return last if len(last) <= _LONGEST_SENT_NAME else ""


def _write(queue: MutableMapping[str, bytes], key: str, held: Any) -> None:
    queue[key] = json.dumps(held, ensure_ascii=False).encode("utf-8")


def _with_state(entry: Mapping[str, Any], queue: Mapping[str, bytes]) -> dict[str, Any]:
    return {**entry, "state": "waiting" if _content(entry) in queue else "taken"}


def _alone(queue: MutableMapping[str, bytes]) -> AbstractContextManager:
    folder = folder_of(queue)
    return _IN_THIS_PROCESS if folder is None else one_at_a_time(folder)


def accept(
    data: bytes,
    *,
    name: str,
    who: str,
    queue: MutableMapping[str, bytes],
    limits: Limits = UPLOAD_LIMITS,
    types: Mapping[str, Callable[[bytes], bool]] = TYPES,
    lock: AbstractContextManager | None = None,
) -> tuple[dict[str, Any], bool]:
    """Store what ``who`` sent, to wait for a job: the upload, and whether it is new.

    ``who`` is the app's own id of a person it has signed in. Raises :class:`WrongUpload`,
    :class:`ingest.items.TooLarge` or :class:`ingest.items.OverQuota`, and stores nothing then.
    What the person sent before is returned as it is, whatever the caps; sent again while it
    waits, it mends a content that was damaged.
    """
    if not who:
        raise ValueError("an upload needs the id of whoever sent it")
    sent_as, name = _sent_name(name), check_name(name, types=types)
    check_size(len(data), limits)
    if not data:
        raise WrongUpload("the file is empty")
    if not types[ending := name.rpartition(".")[2]](data):
        raise WrongUpload(f"what is in the file is not what its name says (.{ending}; a text is UTF-8)")
    entry = {"who": who, "name": name, "bytes": len(data), "sha256": _digest(data), "at": now_iso()}
    if sent_as and sent_as != name:
        entry["sent_as"] = sent_as  # for a profile's ``never_commit``: never shown
    content, day = _content(entry), entry["at"][:10]
    with _alone(queue) if lock is None else lock:
        mine = _sent_by(_person(who), queue)
        if before := mine.get(entry["sha256"]):
            if queue.get(content, data) != data:  # (it may be taken out meanwhile)
                queue[content] = data
            return _with_state(before, queue), False
        today = [e for e in _read(queue, f"days/{day}.json", list) if isinstance(e, dict)]
        DayCount(({**e, "event": "received"} for e in today), limits, day=day).check(len(data), who=who)
        # the person's list last: an upload is there only once its content is, and is counted
        queue[content] = data
        _write(queue, f"days/{day}.json", [*today, {"at": entry["at"], "who": who, "bytes": len(data)}])
        _write(queue, f"people/{_person(who)}.json", {**mine, entry["sha256"]: entry})
    return {**entry, "state": "waiting"}, True


def _in_order(entries: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return sorted(entries, key=lambda e: (e["at"], e["sha256"]))


def uploads_of(who: str, *, queue: Mapping[str, bytes], last: int = 100) -> list[dict[str, Any]]:
    """The ``last`` files that one person sent, oldest first: each ``waiting``, or ``taken`` by the job."""
    mine = _in_order(_sent_by(_person(who), queue).values())
    return [_with_state(e, queue) for e in mine[-last:]]


def waiting(queue: Mapping[str, bytes]) -> tuple[list[dict[str, Any]], list[str]]:
    """What waits to be filed, of everybody, oldest first; and the keys of contents that nobody's list has.

    Such a content is one whose sender's list was damaged, or that was cut short as it came:
    when it is sent again, it is there.
    """
    lists: dict[str, dict[str, Any]] = {}
    found, unknown = [], []
    for key in sorted(queue):
        if match := re.fullmatch(r"content/([0-9a-f]{32})/([0-9a-f]{64})", key):
            person, sha256 = match.groups()
            if person not in lists:
                lists[person] = _sent_by(person, queue)
            entry = lists[person].get(sha256)
            found.append(entry) if entry else unknown.append(key)
    return [{**e, "state": "waiting"} for e in _in_order(found)], unknown


def unreadable(queue: Mapping[str, bytes]) -> list[str]:
    """The folders of a folder queue's contents that may not be listed, as keys (``content/<person>``).

    Its uploads are not seen, since a store passes over what it may not read: an app that runs
    as another user, with a strict umask, makes such folders. Nothing for a queue that is no folder.
    """
    folder = folder_of(queue)
    if folder is None:
        return []

    def cannot_list(key: str) -> bool:  # a file, or one gone meanwhile, is no folder that cannot be read
        try:
            with os.scandir(Path(folder) / key) as entries:
                next(entries, None)
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError:
            return True
        return False

    if cannot_list("content"):
        return ["content"]
    try:
        people = sorted(os.listdir(Path(folder) / "content"))
    except OSError:  # not there: nothing came yet
        return []
    return [f"content/{person}" for person in people if cannot_list(f"content/{person}")]


def item_of(entry: Mapping[str, Any], *, queue: Mapping[str, bytes]) -> Item | None:
    """An upload as the item to file; ``None`` when it waits no more.

    The file is ``upload.<ending>``, since the name was the sender's to choose: it is the title.
    A profile's ``never_commit`` looks at the name shown and at the name as it was sent.
    ``ValueError`` when the content is not what was sent.
    """
    try:
        data = queue[_content(entry)]
    except KeyError:
        return None
    if _digest(data) != entry["sha256"]:
        raise ValueError("its content is not what was sent: have it sent again")
    title, _, ending = entry["name"].rpartition(".")
    return Item(
        source=f"upload:{_person(entry['who'])}-{entry['sha256']}",
        parts={f"upload.{ending}": data},
        kind="document",
        title=title,
        sent=entry["at"],
        received=entry["at"],
        sent_as=entry["name"],
        sent_also_as=(entry["sent_as"],) if entry.get("sent_as") else (),
    )


def settle(entry: Mapping[str, Any], *, queue: MutableMapping[str, bytes]) -> None:
    """Take the content of an upload out of the queue: it is filed, or not to be. Twice is as once."""
    with suppress(KeyError, FileNotFoundError):  # another job took it
        del queue[_content(entry)]
