# SPDX-License-Identifier: MIT
"""Accession: file an item verbatim, once, with its provenance and fixity.

The **record** of an item is a folder, ``<YYYYMMDD>__<slug>/``, holding the item's parts
exactly as they came and a ``record.yaml`` (schema ``ingest.record/1``) that says where it
came from, when, a sha256 for every file (fixity, in the manner of BagIt's
``manifest-sha256``), every edit made to the copy, and how far it has been integrated:

.. code-block:: yaml

    schema: ingest.record/1
    id: 20310304__menu-notes
    integration: {status: none, into: [], outstanding: ""}

Filing is idempotent: the ``key`` of a record is the hash of its source and its content,
so filing the same item twice changes nothing but the note of when it came, and a changed item (an edited message, a
fuller transcript) becomes a new record that ``supersedes`` the old one. The record is
never edited after the fact except through :func:`set_status`, :func:`add_edit`,
:func:`reopen` and a second arrival, which keep a dated trail.

A source may also **go back** to what it said before. The record of that content is then
put back among those to integrate, with a line in its ``returned`` (when, and ``over``
which record), and the other one is superseded. An old payload sent again looks the same,
so only a date later than what the source said last decides it; when the dates cannot
tell, :attr:`Filed.in_doubt` is set and nothing changes (:func:`go_back` acts on a yes).
``last_said`` keeps the dates of the last time the source said what a record holds, when
that was not the first time; ``repeated``, when it last came again without a date.

The same bytes are filed once per place. An item from another source whose every file is
already held by one record adds a line to that record's ``received_again`` and creates
nothing: whether to integrate it a second time is a question for the gate.

Records of another schema are read too when the profile lists it
(``[raw] also_read_schemas``), so a project's older records share the index.

The store is a ``MutableMapping`` of ``"<record id>/<file name>"`` to bytes (seam
``store=``): by default a folder at the profile's raw path; a ``dict`` in tests; any other
``MutableMapping`` later, without touching this module.

>>> store = {}
>>> from ingest.items import Item
>>> item = Item(source="fake:demo#1", parts={"note.md": "hello"}, title="Hello", sent="2031-03-04T10:00:00Z")
>>> r = file_item(item, store=store)
>>> r.created, r.record["id"], r.record["integration"]["status"]
(True, '20310304__hello', 'none')
>>> file_item(item, store=store).created   # idempotent
False
>>> sorted(store)
['20310304__hello/note.md', '20310304__hello/record.yaml']
"""

from __future__ import annotations

import hashlib
import os
import re
import weakref
from collections.abc import Callable, Iterator, Mapping, MutableMapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from ingest.items import Item, now_iso, slugify

__all__ = [
    "RECORD_FILE",
    "SCHEMA",
    "STATUSES",
    "Filed",
    "add_edit",
    "damaged",
    "date_of",
    "dated",
    "file_item",
    "folder_store",
    "go_back",
    "is_older",
    "iter_records",
    "read_record",
    "reopen",
    "said_last",
    "set_status",
    "taken_for_older",
    "verify",
]

SCHEMA = "ingest.record/1"
RECORD_FILE = "record.yaml"
#: In the folder of a record while it is being filed, with the record's key.
_FILING = ".ingest-filing"
#: none: filed, nothing done yet; partial: takeaways written, or tie-back incomplete;
#: integrated: takeaways and tie-back done (``outstanding`` says what is left to act on).
STATUSES = ("none", "partial", "integrated")
#: How the history of a record says that it was put back among those to integrate.
REOPENED = "reopened"


def folder_store(
    path: str | Path, *, delete_func: Callable[[str], Any] | None = None
) -> MutableMapping[str, bytes]:
    """The default store: files under ``path``, keys ``"<record id>/<file>"``, folders made as needed.

    ``delete_func`` deletes a file; by default it goes to the system's trash.
    """
    from dol import Files, mk_dirs_if_missing

    path = Path(path).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    # atomic: a run that is killed leaves a record as it was, never cut short
    store = mk_dirs_if_missing(Files(str(path), atomic=True, delete_func=delete_func))
    if os.sep != "/":
        from dol import wrap_kvs  # keys stay "<id>/<file>" on every platform

        store = wrap_kvs(
            store, key_decoder=lambda k: k.replace(os.sep, "/"), key_encoder=lambda k: k.replace("/", os.sep)
        )
    # So that a record can claim its folder. A store that wraps this one has the attribute
    # too, but may name its records otherwise: hence whose it is.
    store._ingest_folder = (weakref.ref(store), path)
    return store


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(record: Mapping[str, Any]) -> bytes:
    return yaml.safe_dump(dict(record), sort_keys=False, allow_unicode=True, width=1000).encode("utf-8")


def _record_ids(store: Mapping[str, bytes]) -> list[str]:
    return sorted({k.rsplit("/", 1)[0] for k in store if k.endswith("/" + RECORD_FILE)})


def read_record(record_id: str, *, store: Mapping[str, bytes]) -> dict[str, Any]:
    """The parsed ``record.yaml`` of one record."""
    return yaml.safe_load(store[f"{record_id}/{RECORD_FILE}"]) or {}


def read_if_there(record_id: str, *, store: Mapping[str, bytes]) -> dict[str, Any]:
    """The parsed ``record.yaml`` of one record; ``{}`` when there is none that can be read."""
    try:
        record = read_record(record_id, store=store)
    except (KeyError, yaml.YAMLError, UnicodeDecodeError):
        return {}
    return record if isinstance(record, dict) else {}


def iter_records(*, store: Mapping[str, bytes], also_read: tuple[str, ...] = ()) -> Iterator[dict[str, Any]]:
    """Every readable record in the store, oldest id first: this schema, plus those named in ``also_read``."""
    for record_id in _record_ids(store):
        try:
            record = read_record(record_id, store=store)
        except (yaml.YAMLError, UnicodeDecodeError):
            continue
        if record and isinstance(record, dict) and record.get("schema", SCHEMA) in (SCHEMA, *also_read):
            record.setdefault("id", record_id)
            yield record


def damaged(*, store: Mapping[str, bytes]) -> dict[str, str]:
    """The folders of records that cannot be read, or that were not filed to the end, with what is wrong.

    >>> store = {"20310304__a/record.yaml": b"", "20310304__b/a.md": b"x", "notes/a.md": b"y"}
    >>> damaged(store=store)
    {'20310304__a': 'its record.yaml is empty', '20310304__b': 'it has no record.yaml'}
    """
    wrong = {}
    for record_id in _record_ids(store):
        try:
            record = read_record(record_id, store=store)
        except (yaml.YAMLError, UnicodeDecodeError):
            wrong[record_id] = f"its {RECORD_FILE} cannot be read"
        else:
            if not record:
                wrong[record_id] = f"its {RECORD_FILE} is empty"
            elif not isinstance(record, dict):
                wrong[record_id] = f"its {RECORD_FILE} is no record"
    has_one = {record_id.split("/")[0] for record_id in _record_ids(store)}
    for folder in {k.split("/")[0] for k in store if "/" in k} - has_one:
        # named as a record's is, or marked as one: any other is not ours
        if re.match(r"\d\w*?__\w", folder) or f"{folder}/{_FILING}" in store:
            wrong[folder] = f"it has no {RECORD_FILE}"
    return dict(sorted(wrong.items()))


@dataclass(frozen=True)
class Filed:
    """The result of filing one item: the record, and whether this call created it.

    ``again`` is set when the item is a second copy of what ``record`` already holds: the
    line of the record's ``received_again`` that says where and when it came.

    ``superseded`` is the record this one took the place of: with ``created``, a change; without,
    the source went back to what ``record`` holds. ``in_doubt`` is the record the source said
    last, when the dates cannot tell going back from an old payload sent again, or from one that
    was refused when it first came.

    ``older_than`` is the record that stands, when this one was created from an older version
    that came after it: it is superseded from the start.
    """

    record: Mapping[str, Any]
    created: bool
    superseded: str | None = None
    again: Mapping[str, Any] | None = None
    in_doubt: Mapping[str, Any] | None = None
    older_than: str | None = None
    #: with ``older_than``: it was refused when it first came, before that one; no date says so
    kept_out: bool = False
    #: with ``in_doubt``: the date the item has, for :func:`go_back`
    sent: str = ""

    @property
    def id(self) -> str:
        """The record's id (its folder name)."""
        return self.record["id"]


def key_of(item: Item, parts: Mapping[str, bytes]) -> str:
    """What tells an item from any other: its source and what its parts hold."""
    return _key(item.source, {name: _sha256(data) for name, data in parts.items()})


def _key(source: str, hashes: Mapping[str, str]) -> str:
    h = hashlib.sha256(source.encode("utf-8"))
    for name in sorted(hashes):
        h.update(name.encode("utf-8") + b"\0" + hashes[name].encode("ascii"))
    return h.hexdigest()[:24]


#: The parts that hold what a channel says about a message beside its text: reactions, a read
#: mark. They change while the message says the same.
_ENVELOPES = ("message.json", "messages.json")


def _text_key(source: str, hashes: Mapping[str, str]) -> str:
    """The key of a message by its source and text alone; ``""`` for one without a text, and for a file."""
    text = {name: h for name, h in hashes.items() if name not in _ENVELOPES}
    return _key(source, text) if len(text) < len(hashes) and set(text.values()) - {_sha256(b"")} else ""


def _unread_key(source: str, size: Any, date: str) -> str:
    return f"{source} {size} {date}"


def names_of(item: Item) -> dict[str, str]:
    """What a refusal of ``item`` may be known by: its ``key``, ``text_key``, and ``unread`` when it was not read.

    >>> said = {"message.json": "{}", "message.md": "Rye costs 4"}
    >>> a, b = (names_of(Item(source="fake:d#1", parts={**said, "message.json": j})) for j in ("{}", '{"likes": 1}'))
    >>> a["key"] == b["key"], a["text_key"] == b["text_key"]
    (False, True)
    """
    parts = item.part_bytes()
    hashes = {name: _sha256(data) for name, data in parts.items()}
    size = sum(map(len, parts.values()))
    return _names(item.source, hashes, size, dated(item))


def names_of_record(record: Mapping[str, Any]) -> dict[str, str]:
    """:func:`names_of` the item that ``record`` was filed from; its key alone when its files are not listed."""
    try:
        hashes = {f["name"]: f["sha256"] for f in record["files"]}
        size = sum(f["bytes"] for f in record["files"])
        names = _names(
            str(_ref_of(record)), hashes, size, _last_date(record.get("sent"), record.get("native"))
        )
    except (KeyError, TypeError, AttributeError, ValueError):  # another schema, or written by hand
        names = {}
    return {**names, "key": str(record.get("key", ""))}


def names_of_refusal(e: Mapping[str, Any]) -> dict[str, str]:
    """What a ``refused`` line of the event log says of the item, in the terms of :func:`names_of`."""
    if e.get("key"):
        return {k: str(e[k]) for k in ("key", "text_key") if e.get(k)}
    return {"unread": _unread_key(str(e.get("source", "")), e.get("bytes"), str(e.get("dated", "")))}


def _names(source: str, hashes: Mapping[str, str], size: int, date: str) -> dict[str, str]:
    return {
        "key": _key(source, hashes),
        "text_key": _text_key(source, hashes),
        "unread": _unread_key(source, size, date),
    }


def _integrated(record: Mapping[str, Any]) -> bool:
    return (record.get("integration") or {}).get("status", "none") == "integrated"


def _to_integrate(record: Mapping[str, Any]) -> bool:
    return not _integrated(record) and not record.get("superseded_by")


def _of_source(ref: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The records of one source (none when it is only a file name, which identifies nothing)."""
    if ref.startswith("file:"):
        return []
    return [r for r in records if r.get("schema") == SCHEMA and _ref_of(r) == ref]


def _ref_of(said: Any) -> str | None:
    """The source a record or a line names, or ``None``: somebody may have written it by hand."""
    source = said.get("source") if isinstance(said, Mapping) else None
    return source.get("ref") if isinstance(source, Mapping) else None


def _live(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Of the records of one source, those it came to more often than it left.

    ``superseded_by`` does not say it: a record that another source sent too loses that mark,
    to be integrated.
    """
    left = [r.get("supersedes") for r in records]
    left += [line.get("over") for r in records for line in r.get("returned") or ()]
    left += [r["id"] for r in records if r.get("older_than")]  # it had moved on when this one came
    return [r for r in records if 1 + len(r.get("returned") or ()) > left.count(r["id"])]


def _noted(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The ``received_again`` lines of a record; what somebody wrote there by hand is passed over."""
    lines = record.get("received_again")
    return [line for line in lines if isinstance(line, Mapping)] if isinstance(lines, list) else []


def _lines_of(ref: str, records: list[dict[str, Any]]) -> list[tuple[dict[str, Any], Mapping[str, Any]]]:
    """What the source ``ref`` said that another one's record holds: that record, and its line for it."""
    if ref.startswith("file:"):
        return []
    return [
        (r, line) for r in records if r.get("schema") == SCHEMA for line in _noted(r) if _ref_of(line) == ref
    ]


def _last_line(
    lines: list[tuple[dict[str, Any], Mapping[str, Any]]],
) -> tuple[dict[str, Any] | None, Mapping[str, Any] | None]:
    """Of ``(record, line)`` pairs of one source, the one it said last."""
    last, last_line = None, None
    for record, line in sorted(lines, key=lambda pair: str(pair[1].get("at") or "")):
        if last_line is None or _is_later(_dates_of_line(line), _dates_of_line(last_line)) is not False:
            last, last_line = record, line
    return last, last_line


def _dates_of_line(line: Mapping[str, Any]) -> dict[str, str]:
    return _as_text(line.get("dates")) or _dates(line.get("sent"), None)


def _as_text(dates: Any) -> dict[str, str]:
    """``dates`` as they are written: one corrected by hand, without quotes, is read as a date."""
    return {k: str(v) for k, v in dates.items() if v} if isinstance(dates, Mapping) else {}


def _arrived(record: Mapping[str, Any]) -> str:
    """When the source last said what ``record`` holds, by this machine's clock."""
    return str(_last_said(record).get("at") or record.get("captured") or "")


def _last_said(record: Mapping[str, Any]) -> Mapping[str, Any]:
    last = record.get("last_said")
    return last if isinstance(last, Mapping) else {}  # somebody may have written something else there


def said_last(ref: str, records: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Which of ``records`` holds what the source ``ref`` said last (``None`` for an unknown source).

    That is another source's record when that one had said the same, and what this one has a
    record for is all older.
    """
    of_source = _of_source(ref, records)
    if live := _live(of_source):
        return max(live, key=_arrived)
    last, _ = _last_line(_lines_of(ref, records))
    return last or max(of_source, key=_arrived, default=None)


def _dates(sent: Any, native: Any) -> dict[str, str]:
    """The dates an item or a record carries of its own: sent, last edited, last message of a thread."""
    native = native if isinstance(native, Mapping) else {}  # a record of another schema may differ
    dates = {"sent": sent, "edited": native.get("edited"), "last_sent": native.get("last_sent")}
    return {k: str(v) for k, v in dates.items() if v}


def _last_date(sent: Any, native: Any) -> str:
    dates = _dates(sent, native)
    return next((dates[k] for k in ("last_sent", "edited", "sent") if k in dates), "")


def dated(item: Item) -> str:
    """The last of the dates that ``item`` carries, as it is written there (``""``: none)."""
    return _last_date(item.sent, item.native)


def date_of(record_id: str, *, store: Mapping[str, bytes]) -> str:
    """The last of the dates that a record carries (``""``: none, or no record that can be read)."""
    record = read_if_there(record_id, store=store)
    return _last_date(record.get("sent"), record.get("native"))


def is_older(date: str, than: str) -> bool:
    """Whether ``date`` is surely before ``than``; not when either is missing or cannot be read.

    >>> is_older("2031-03-01", "2031-03-04T10:00:00Z"), is_older("2031-03-04", "2031-03-04T10:00:00Z")
    (True, False)
    """
    return _is_later({"sent": date}, {"sent": than}) is False


def _dates_of(record: Mapping[str, Any]) -> dict[str, str]:
    """The dates at which its source last said what ``record`` holds."""
    if last := _last_said(record):
        return _as_text(last.get("dates"))
    return _dates(record.get("sent"), record.get("native"))


#: How far the clock of an unknown time zone can be from UTC.
_ANY_ZONE = timedelta(hours=14)


def _span(dates: Mapping[str, str]) -> tuple[datetime, datetime, bool] | None:
    """The first and last moment the latest of ``dates`` can mean, and whether it names its time zone.

    ``None`` when one of them is not a date.

    >>> [str(t)[:19] for t in _span({"sent": "2031-03-05"})]
    ['2031-03-05 00:00:00', '2031-03-05 23:59:59', 'False']
    >>> _span({"sent": "last week"}) is _span({}) is None
    True
    """
    spans = []
    for text in dates.values():
        try:
            start = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        zoned = start.tzinfo is not None
        start = start if zoned else start.replace(tzinfo=timezone.utc)
        whole_day = (
            timedelta(days=1, microseconds=-1) if len(text.strip()) <= len("2031-03-05") else timedelta()
        )
        spans.append((start, start + whole_day, zoned))
    return max(spans, default=None)


def _is_later(dates: Mapping[str, str], than: Mapping[str, str]) -> bool | None:
    """Whether the first dates come after the others; ``None`` when they cannot tell.

    >>> _is_later({"sent": "2031-03-06"}, {"sent": "2031-03-05T09:00:00Z"})
    True
    >>> _is_later({"sent": "2031-03-05"}, {"sent": "2031-03-05T09:00:00Z"}) is None
    True
    >>> _is_later({"sent": "2031-03-05T10:00:00"}, {"sent": "2031-03-05T09:00:00Z"}) is None  # where?
    True
    """
    a, b = _span(dates), _span(than)
    if not a or not b:
        return None
    unsure = _ANY_ZONE if a[2] != b[2] else timedelta()
    if a[1] + unsure < b[0]:
        return False
    if "edited" in dates and "edited" not in than:
        return None  # a record filed before edit times were kept may have been edited later still
    return True if a[0] - unsure > b[1] else None


def _latest(*said: Mapping[str, str]) -> dict[str, str]:
    """Of dates that each belong to one thing said, those that come last (``{}``: none can be read)."""
    last: Mapping[str, str] = {}
    for dates in said:
        one, other = ({"sent": _last_date(d.get("sent"), d)} for d in (dates, last))
        if _span(dates) and (not last or _is_later(one, other)):
            last = dates
    return dict(last)


def _is_newer(dates: Mapping[str, str], record: Mapping[str, Any], *, ref: str = "") -> bool | None:
    """Whether an item of these dates came after its source last said what ``record`` holds.

    When it said that without a date, all that is known is that it had by the time it arrived.
    ``ref`` is that source when the record may be another one's, which said it at dates of its own.
    """
    if ref and _ref_of(record) != ref:
        _, line = _last_line(_lines_of(ref, [record]))
        return _is_after_line(dates, line) if line else None
    later = _comes_after(dates, _dates_of(record), arrived=_arrived(record))
    if later and (repeated := record.get("repeated")):
        return _is_later(dates, {"sent": str(repeated)}) or None
    return later


def _comes_after(dates: Mapping[str, str], held: Mapping[str, str], *, arrived: str) -> bool | None:
    if _span(held):
        return _is_later(dates, held)
    return _is_later(dates, {"sent": arrived}) or None


def _is_after_line(dates: Mapping[str, str], line: Mapping[str, Any]) -> bool | None:
    return _comes_after(dates, _dates_of_line(line), arrived=str(line.get("at") or ""))


def _comes_late(ref: str, dates: Mapping[str, str], records: list[dict[str, Any]]) -> bool:
    """Whether an item of these dates is older than anything its source ``ref`` said.

    Anything, not only the last: that may have no date.
    """
    return any(_is_newer(dates, r) is False for r in _of_source(ref, records)) or any(
        _is_after_line(dates, line) is False for _, line in _lines_of(ref, records)
    )


def taken_for_older(records: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The records with a date that cannot be right, each with what may have been taken for older because of it.

    A date well after the moment it came is a mistake (2301 for 2031), and until then every
    change of that source is taken for an older version, whatever that source says last by now.
    Left out are those that somebody has integrated all the same, and those of a source that
    has moved on since.
    """
    wrong = _wrongly_dated(records)
    if not wrong:
        return {}
    last = {ref: said_last(ref, records) for ref in wrong}
    found: dict[str, list[str]] = {}

    def hidden_by(ref, r):
        for by in wrong[ref]:
            if by != r["id"] and r["id"] not in found.get(by, ()):
                found.setdefault(by, []).append(r["id"])

    for r in records:
        if not (stands := r.get("superseded_by")):
            continue
        ref = _ref_of(r)
        if ref in wrong and r.get("older_than") == stands and not _integrated(r):
            if (last[ref] or {}).get("id") == stands:
                hidden_by(ref, r)
        for line in _noted(r):  # what a source said again of a record that had been replaced by then
            ref = _ref_of(line)
            if ref in wrong and (last[ref] or r)["id"] != r["id"]:
                hidden_by(ref, r)
    return found


def _wrongly_dated(records: list[dict[str, Any]]) -> dict[str, list[str]]:
    """By source, the records that keep a date of it well after the moment it came."""
    found: dict[str, dict[str, None]] = {}
    for r in records:
        if r.get("schema") != SCHEMA:
            continue
        said = [
            (_ref_of(r), _dates(r.get("sent"), r.get("native")), _arrived(r)),
            (_ref_of(r), _dates_of(r), str(_last_said(r).get("at") or "")),
            *((_ref_of(line), _dates_of_line(line), str(line.get("at") or "")) for line in _noted(r)),
        ]
        for ref, dates, came in said:
            if not ref or ref.startswith("file:"):
                continue
            if any(_is_later({"sent": date}, {"sent": came}) for date in dates.values()):
                found.setdefault(ref, {})[r["id"]] = None
    return {ref: list(ids) for ref, ids in found.items()}


def _line_of(record: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    """The ``received_again`` line of one arrival, if ``record`` has it."""
    return next((a for a in _noted(record) if a.get("key") == key), None)


def _holder(
    parts: Mapping[str, bytes], key: str, existing: list[dict[str, Any]], *, store: Mapping[str, bytes]
) -> dict[str, Any] | None:
    """The record that already holds every one of these files, under any name, or ``None``.

    The stored bytes are hashed again: a copy that was changed, or is missing here (kept out
    of git on another machine), must never be the reason a new one is not filed. Of several
    records, the one that already noted this arrival (``key``), else one still to be
    integrated, else the one the owner was asked about before (so that a no holds), else an
    integrated one, else one that nothing superseded.
    """
    wanted = {_sha256(data) for data in parts.values() if data}
    if not wanted:
        return None  # empty files are identical and say nothing
    empty = {name for name, data in parts.items() if not data}  # all an empty file says is its name

    def holds(record):
        files = {f.get("sha256"): f.get("name") for f in record.get("files", []) if isinstance(f, Mapping)}
        blank = {
            f.get("name")
            for f in record.get("files", [])
            if isinstance(f, Mapping) and f.get("sha256") == _sha256(b"")
        }
        return (
            wanted <= set(files)
            and empty <= blank
            and all(_sha256(store.get(f"{record['id']}/{files[d]}") or b"") == d for d in wanted)
        )

    return min(
        (r for r in existing if r.get("schema") == SCHEMA and holds(r)),
        key=lambda r: (
            _line_of(r, key) is None,
            not _to_integrate(r),
            not any("round" in line for line in _noted(r)),
            not _integrated(r),
            bool(r.get("superseded_by")),
        ),
        default=None,
    )


def _receive_again(
    item: Item,
    key: str,
    record: dict[str, Any],
    *,
    store: MutableMapping[str, bytes],
    title: str,
    comes_late: bool = False,
    goes_back: bool = False,
    before: Mapping[str, str] | None = None,
) -> Mapping[str, Any]:
    """Note on ``record`` that the same material came again; once per arrival, with its last dates.

    ``round`` counts how often the record had been reopened by then. It is there only when
    the record was integrated, so that there is something to ask. A record superseded before
    anybody integrated it waits to be integrated again: another source still says it. Unless
    that one has said something else since (``comes_late``). When it had, and now says this
    again, not at an earlier date (``goes_back``), it is as if it had not said it before: the line is then the last thing that
    source said, dated no earlier than what it said ``before``. A line noted when it came late
    is marked so (``late``), until its source says the same again and it is not.
    """
    dates = _dates(item.sent, item.native)

    def reopen(r, line):
        if _integrated(r):
            events = (str(h.get("event", "")) for h in r.get("history") or ())
            line["round"] = sum(event.startswith(REOPENED) for event in events)
        elif was := r.pop("superseded_by", None):
            event = f"still to integrate: {item.source} sent it too (it was superseded by {was})"
            r.setdefault("history", []).append({"at": now_iso(), "event": event})

    if line := _line_of(record, key):
        later, reopens = _is_after_line(dates, line), not comes_late and (goes_back or bool(line.get("late")))

        def say_later(r):
            line = _line_of(r, key)
            if later:
                line["dates"] = dates
            if reopens:
                line.pop("late", None)
                line.update(at=now_iso(), dates=_latest(_dates_of_line(line), before or {}))
                reopen(r, line)

        # when the dates cannot tell, it may have gone back: one look too many costs least
        if later or (later is None and reopens):
            _update_in_place(record, say_later, store=store)
        return _line_of(record, key)
    entry = {
        "key": key,
        "at": now_iso(),
        "source": {"ref": item.source, "url": item.url},
        "title": title,
        "files": sorted(item.parts),
        "sent": item.sent,
        "authors": list(item.authors),
    }
    if dates.keys() - {"sent"}:
        entry["dates"] = dates

    def note(r):
        if comes_late:
            entry["late"] = True
        else:
            reopen(r, entry)
        r["received_again"] = [*_noted(r), entry]

    _update_in_place(record, note, store=store)
    return entry


def _is_gone(record_id: Any, existing: list[dict[str, Any]], *, store: Mapping[str, bytes]) -> bool:
    """Whether this names a record that was deleted: not one that cannot be read, nor somebody's own words."""
    if not isinstance(record_id, str) or "__" not in record_id or any(r["id"] == record_id for r in existing):
        return False
    return not any(k.startswith(f"{record_id}/") for k in store)


def _plain_title(kind: str | None, key: str) -> str:
    """The title of a record whose own words must stay out of git."""
    return f"{kind} {key[:8]}"


def folder_of(store: Mapping[str, bytes]) -> Path | None:
    """The folder of a :func:`folder_store`; ``None`` for any other, one that wraps it included."""
    made, path = getattr(store, "_ingest_folder", (None, None))
    return path if made is not None and made() is store else None


def _claim(record_id: str, key: str, *, store: MutableMapping[str, bytes]) -> bool:
    """Whether the new record of ``key`` may be written as ``record_id``: nothing is ever written over.

    What is there may be a record that cannot be read, one of another schema, or one that
    another run is writing now. Only what a run that was cut short began for this same key,
    as its :data:`_FILING` says, is taken up again. In a folder store the claim makes the
    folder, which one run alone can do.
    """
    mark, begun = f"{record_id}/{_FILING}", key.encode("ascii")
    if (root := folder_of(store)) is not None:
        folder = root / record_id
        try:
            folder.mkdir()
        except FileExistsError:
            # by the folder, not by the store's keys: on some systems two spellings are one folder
            try:
                is_mine = (folder / _FILING).read_bytes() == begun
            except OSError:  # no mark, or its run has just filed it
                return False
            return is_mine and not (folder / RECORD_FILE).exists()
    elif any(k.startswith(f"{record_id}/") for k in store):
        return store.get(mark) == begun and f"{record_id}/{RECORD_FILE}" not in store
    store[mark] = begun
    return True


def _is_filed(record_id: str, *, store: MutableMapping[str, bytes]) -> None:
    """Take away the mark that ``record_id`` is being filed. Nothing else is ever deleted here.

    A mark that cannot be taken away does no harm beside a record.
    """
    if (root := folder_of(store)) is not None:
        from dol.atomic import atomic_delete

        with suppress(OSError):
            atomic_delete(root / record_id / _FILING)
    else:
        with suppress(Exception):  # a store may refuse to delete, in its own words
            del store[f"{record_id}/{_FILING}"]


def _write_part(record_id: str, name: str, data: bytes, *, store: MutableMapping[str, bytes]) -> None:
    """Write a file of a record that is being filed, under its own name from the first byte.

    An atomic write would do nothing for it, since the record comes last, and one that is
    killed leaves the text under a name that the record's ``.gitignore`` does not have.
    """
    if (root := folder_of(store)) is not None:
        path = root / record_id / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    else:
        store[f"{record_id}/{name}"] = data


def _new_id(item: Item, key: str, *, taken: set[str], title: str, store: MutableMapping[str, bytes]) -> str:
    """The id of a new record, its folder claimed."""
    date = re.sub(r"\W", "", (item.sent or item.received)[:10])  # any text can be given as a date
    base = f"{date}__{slugify(title or item.kind)}"
    candidate, n = base, 2
    while candidate in taken or not _claim(candidate, key, store=store):
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def _superseding(new_id: str, source: str) -> tuple[str, str]:
    """What the history of a record says when another took its place: usually, and when others sent it."""
    return (
        f"superseded by {new_id}",
        f"{source} now says {new_id}; still to integrate, as others sent it",
    )


def _supersede(old: dict[str, Any], new_id: str, *, source: str, store: MutableMapping[str, bytes]) -> None:
    """Note on ``old`` that ``source`` now says what ``new_id`` holds.

    Not on another source's record, which that one still says.
    """
    if old["source"]["ref"] != source:
        return

    def mark(old):
        event, event_if_others = _superseding(new_id, source)
        if old.get("received_again") and _to_integrate(old):
            # another source sent it too, and nobody has integrated what that one said
            event = event_if_others
        else:
            old["superseded_by"] = new_id
        old.setdefault("history", []).append({"at": now_iso(), "event": event})

    _update_in_place(old, mark, store=store)


def _finish(
    record: dict[str, Any],
    existing: list[dict[str, Any]],
    *,
    latest: Mapping[str, Any] | None,
    store: MutableMapping[str, bytes],
) -> None:
    """Finish what the run that filed ``record``, or one that went back from it, left undone.

    The record it replaced may not say so. And the one its source said last can be marked as
    superseded only by a going back that was cut short: that source now says it again.
    """
    _is_filed(record["id"], store=store)
    if not latest or record.get("schema") != SCHEMA:
        return
    source = record["source"]["ref"]
    old = next((r for r in existing if r["id"] == record.get("supersedes")), None)
    if old is not None and old.get("schema") == SCHEMA:
        if not {h.get("event") for h in old.get("history") or ()} & {*_superseding(record["id"], source)}:
            _supersede(old, record["id"], source=source, store=store)
    if latest["id"] == record["id"] and (by := record.get("superseded_by")):

        def stands(r):
            del r["superseded_by"]
            event = f"{source} still says it: going back to {by} was not finished"
            r.setdefault("history", []).append({"at": now_iso(), "event": event})

        _update_in_place(record, stands, store=store)


def _go_back(
    record: dict[str, Any],
    over: dict[str, Any],
    dates: Mapping[str, str],
    *,
    store: MutableMapping[str, bytes],
) -> None:
    source = record["source"]["ref"]

    def back(r):
        r.setdefault("returned", []).append({"at": now_iso(), "over": over["id"]})
        r["last_said"] = {"at": now_iso(), "dates": dict(dates)}
        r.pop("repeated", None)
        _reopened(r, f"{source} says it again, in place of {over['id']}")

    _supersede(over, record["id"], source=source, store=store)  # first: a run cut short here is done again
    _update_in_place(record, back, store=store)


def go_back(record_id: str, *, store: MutableMapping[str, bytes], sent: str = "") -> dict[str, Any]:
    """Take it that the source of a record says again what that record holds, whatever it said last.

    It did after what it said before, so the date kept is the last of three: that one's, the
    record's own, and ``sent``, the date of the item that says it again.
    """
    record = read_record(record_id, store=store)
    ref = record["source"]["ref"]
    latest = said_last(ref, list(iter_records(store=store)))
    if latest and latest["id"] != record_id:
        _, line = _last_line(_lines_of(ref, [latest]))
        before = _dates_of(latest) if _ref_of(latest) == ref else _dates_of_line(line or {})
        dates = _latest(before, _dates_of(record), {"sent": sent})
        _go_back(record, latest, dates, store=store)
    return record


def _say_again(
    record: dict[str, Any], dates: Mapping[str, str], *, store: MutableMapping[str, bytes]
) -> None:
    """Keep the dates of an item its source had already said, when they come after those held.

    Without them an older payload that arrives late would look newer than what the source says.
    When the record has dates and the item none, the time it came is kept (``repeated``): what
    is dated before that may be older or not. So it stays until a date comes after it.
    """
    first_dated = _span(dates) and not _span(_dates_of(record))
    if first_dated or _comes_after(dates, _dates_of(record), arrived=_arrived(record)):

        def said(r):
            if first_dated:  # it had said so without a date, by then
                r["repeated"] = r.get("repeated") or _arrived(r)
            r["last_said"] = {"at": now_iso(), "dates": dict(dates)}
            if _is_later(dates, {"sent": str(r.get("repeated") or "")}):
                del r["repeated"]

        _update_in_place(record, said, store=store)
    elif not dates and _span(_dates_of(record)):
        _update_in_place(record, lambda r: r.update(repeated=now_iso()), store=store)


def file_item(
    item: Item,
    *,
    store: MutableMapping[str, bytes],
    profile: str = "",
    absorbed_by: str = "",
    title_visible: bool = True,
    retention: str = "",
    also_read: tuple[str, ...] = (),
    existing: list[dict[str, Any]] | None = None,
    beside: Mapping[str, bytes] | None = None,
    before_new: Callable[[], None] = lambda: None,
    came_first: Callable[[str, str, Mapping[str, Any], str], bool] = lambda key, source, record, again: False,
) -> Filed:
    """File ``item`` verbatim with its ``record.yaml``; a no-op when the same content is already filed.

    ``title_visible=False`` keeps the item's own words out of the record's id and title (used
    when some of its parts must stay out of git: a first line is content too). ``retention``
    names the profile's retention class, recorded with the record. ``existing`` is the list of
    records already in the store, when the caller files a batch (read once, appended to here).
    ``beside`` are files that a new record's folder must have before any of the item's own is
    there (a ``.gitignore``); the record does not list them. ``before_new`` is called when the
    item is to be a new record, before anything of it is written: what it raises keeps it out.
    ``came_first`` says whether the item, by its key and its source, was kept out before that
    source last said what a record holds, given when it said that again (``""``: it did not).

    A changed item supersedes the earlier record of the same source, unless the source is
    only a file name (``file:...``), which says nothing about identity.

    Unless it is dated before what the source said last: an older version that came late is
    filed as superseded already (:attr:`Filed.older_than`), as is one that was kept out when it
    first came, before what the source said last: that one is in doubt too, since the source may
    have gone back to it. Otherwise, when the dates cannot tell, what
    came last is what the source says now.

    An item from another source whose files one record already holds is not filed again: that
    record is returned, with :attr:`Filed.again` set. (A known source that now holds what
    another one does is a change to that source, so it is filed.)

    An item that holds what its source said before, and not what it said last, is the source
    going back when it is dated later, an old payload when it is dated earlier, and in doubt
    otherwise (see :class:`Filed`).

    No record is ever written over, whatever is in the store, and no file is deleted: what a
    run that was cut short began is taken up when the same item is filed again. But two runs
    at once can each miss what the other files: let one at a time read ``existing`` and file,
    as :mod:`ingest.tools` does.
    """
    parts = item.part_bytes()
    for name in parts:
        *folders, last = name.split("/")
        if last in (RECORD_FILE, _FILING) or {"", ".", ".."} & {*folders, last}:
            raise ValueError(f"an item may not carry a part named {name}")
        if name in (beside or {}):
            raise ValueError(f"the item has a {name} of its own, where its folder needs another")
    key = key_of(item, parts)
    if existing is None:
        existing = list(iter_records(store=store, also_read=also_read))
    latest = said_last(item.source, existing)
    dates = _dates(item.sent, item.native)
    has_own = latest is not None and (latest.get("source") or {}).get("ref") == item.source
    comes_late = _comes_late(item.source, dates, existing)
    for record in existing:
        if record.get("key") == key:
            _finish(record, existing, latest=latest, store=store)
            if latest is None or latest["id"] == record["id"]:
                if latest:
                    _say_again(record, dates, store=store)
                return Filed(record=record, created=False)
            later = False if comes_late else _is_newer(dates, latest, ref=item.source)
            if later:
                _go_back(record, latest, dates, store=store)
            return Filed(
                record=record,
                created=False,
                superseded=latest["id"] if later else None,
                in_doubt=latest if later is None else None,
                sent=dated(item) if later is None else "",
            )
    kept_out = False
    if latest is not None and not comes_late:
        if has_own:
            said, again = _dates_of(latest), str(_last_said(latest).get("at") or "")
        else:
            _, line = _last_line(_lines_of(item.source, [latest]))
            said, again = _dates_of_line(line or {}), str((line or {}).get("at") or "")
        kept_out = came_first(key, item.source, latest, again) and not is_older(
            _last_date(said.get("sent"), said), dated(item)
        )
    comes_late = comes_late or kept_out
    if not has_own and (held := _holder(parts, key, existing, store=store)):
        # the same content under another name is as private as the copy already held
        # somebody deleted the record that had replaced it
        is_orphan = _is_gone(held.get("superseded_by"), existing, store=store)
        shown = title_visible and held.get("title") != _plain_title(held.get("kind"), held.get("key", ""))
        again = _receive_again(
            item,
            key,
            held,
            store=store,
            title=item.title if shown else "",
            comes_late=comes_late,
            goes_back=(latest is not None and latest["id"] != held["id"]) or is_orphan,
            before=_dates_of_line(_last_line(_lines_of(item.source, existing))[1] or {}),
        )
        return Filed(record=held, created=False, again=again)
    if comes_late and (held := _holder(parts, key, existing, store=store)) and (line := _line_of(held, key)):
        # its source once sent what another one's record holds, and has moved on: noted then
        return Filed(record=held, created=False, again=line)
    before_new()
    stands = latest["id"] if comes_late else None
    supersedes = latest["id"] if has_own and not comes_late else None
    title = item.title if title_visible else _plain_title(item.kind, key)
    record_id = _new_id(item, key, taken={r["id"] for r in existing}, title=title, store=store)
    record = {
        "schema": SCHEMA,
        "id": record_id,
        "key": key,
        "title": title,
        "kind": item.kind,
        "profile": profile,
        "source": {"ref": item.source, "url": item.url},
        "sent": item.sent,
        "received": item.received,
        "captured": now_iso(),
        "authors": list(item.authors),
        "files": [
            {"name": name, "sha256": _sha256(data), "bytes": len(data)}
            for name, data in sorted(parts.items())
        ],
        "edits": [],
        "supersedes": supersedes,
        "integration": {"status": "none", "into": [], "outstanding": ""},
        "absorbed_by": absorbed_by,
        "retention": retention,
        "history": [{"at": now_iso(), "event": "filed"}],
    }
    if stands:
        record.update(older_than=stands, superseded_by=stands)
        record["history"][0]["event"] = f"filed; {item.source} had said {stands} since"
    native = {k: v for k, v in (item.native or {}).items() if v not in (None, "")}
    if native:
        record["native"] = native
    for name, data in {**(beside or {}), **parts}.items():
        _write_part(record_id, name, data, store=store)
    store[f"{record_id}/{RECORD_FILE}"] = _dump(record)  # last: a record exists only once its files do
    _is_filed(record_id, store=store)
    existing.append(record)
    if supersedes:
        _supersede(latest, record_id, source=item.source, store=store)
    return Filed(
        record=record,
        created=True,
        superseded=supersedes,
        older_than=stands,
        kept_out=kept_out,
        in_doubt=latest if kept_out else None,
        sent=dated(item) if kept_out else "",
    )


def _update(record_id: str, change, *, store: MutableMapping[str, bytes]) -> dict[str, Any]:
    record = read_record(record_id, store=store)
    if record.get("schema", SCHEMA) != SCHEMA:
        raise ValueError(f"{record_id} is a {record.get('schema')} record: update it with its own procedure")
    change(record)
    store[f"{record_id}/{RECORD_FILE}"] = _dump(record)
    return record


def _update_in_place(record: dict[str, Any], change, *, store: MutableMapping[str, bytes]) -> None:
    """Update a stored record, and the caller's copy of it with it."""
    updated = _update(record["id"], change, store=store)
    record.clear()  # an update alone would leave a key that was taken out
    record.update(updated)


def set_status(
    record_id: str,
    status: str,
    *,
    store: MutableMapping[str, bytes],
    into: list[str] | tuple[str, ...] = (),
    outstanding: str | None = None,
) -> dict[str, Any]:
    """Move a record's integration status, adding where it went and what is still outstanding."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}, not {status!r}")

    def change(record):
        integration = record.setdefault("integration", {"status": "none", "into": [], "outstanding": ""})
        integration["status"] = status
        integration["into"] = list(dict.fromkeys([*integration.get("into", []), *into]))
        if outstanding is not None:
            integration["outstanding"] = outstanding
        record.setdefault("history", []).append({"at": now_iso(), "event": f"status {status}"})

    return _update(record_id, change, store=store)


def _reopened(record: dict[str, Any], why: str) -> None:
    record.setdefault("integration", {"into": []}).update(status="none")
    was = record.pop("superseded_by", None)
    event = f"{REOPENED}: {why}" + (f" (it was superseded by {was})" if was else "")
    record.setdefault("history", []).append({"at": now_iso(), "event": event})


def reopen(record_id: str, why: str, *, store: MutableMapping[str, bytes]) -> dict[str, Any]:
    """Put a record back among those to integrate, whatever became of it.

    Where it went and what was outstanding are kept; ``why`` goes in its history.
    """
    return _update(record_id, lambda record: _reopened(record, why), store=store)


def add_edit(record_id: str, what: str, *, store: MutableMapping[str, bytes]) -> dict[str, Any]:
    """Record a deviation of the copy from what was captured (a redaction, a display-name fix)."""

    def change(record):
        record.setdefault("edits", []).append({"at": now_iso(), "what": what})

    return _update(record_id, change, store=store)


def verify(record_id: str, *, store: Mapping[str, bytes]) -> list[str]:
    """Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).

    An edit recorded with :func:`add_edit` does not excuse a mismatch: an edited copy is
    filed again, so the original's hash keeps meaning the original.
    """
    record = read_record(record_id, store=store)
    bad = []
    for f in record.get("files", []):
        if not isinstance(f, Mapping) or "sha256" not in f:
            continue
        data = store.get(f"{record_id}/{f['name']}")
        if data is None or _sha256(data) != f["sha256"]:
            bad.append(f["name"])
    return bad
