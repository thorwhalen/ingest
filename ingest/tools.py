# SPDX-License-Identifier: MIT
"""The single source of truth for every surface: plain functions, flat arguments in, JSON-ready dicts out.

The CLI is ``cw`` over :data:`TOOLS`; the shipped skill describes these verbs. Each result
carries ``ok`` and a one-line ``summary``; longer output is in ``text``. Library code that
wants objects uses :mod:`ingest.record`, :mod:`ingest.gate` and :mod:`ingest.report`.

The deterministic half of ingesting lives here: filing (``file``, ``take``), the guide
(``index``, ``pending``, ``status``, ``verify``), the count of what came in (``usage``), what an
app's users sent (``uploads``, ``take_uploads``), the gate (``gate``, ``asks``,
``answer``), the knowledge base's lint (``lint``) and the plan for watching channels
(``watch_plan``). The other half, reading the material and tying it back, is an agent's,
following the shipped ``ingest`` skill.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shlex
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, MutableMapping
from functools import cache, partial
from itertools import count
from pathlib import Path
from typing import Any

from ingest import guard
from ingest import kb as _kb
from ingest import lint as _lint
from ingest import record as _record
from ingest import uploads as _uploads
from ingest.gate import Decision, Proposal, decide, read_answer, said_yes_or_no
from ingest.intake import DayCount, JsonLines, Limits, came_first, check_size, event
from ingest.intake import usage as _usage
from ingest.items import (
    Item,
    OverQuota,
    TooLarge,
    items_from_payload,
    now_iso,
    one_item,
    slugify,
    sub_folders,
)
from ingest.profile import Knowledge, Profile, load_profile, profiles_dir
from ingest.report import filing_state, render_digest, render_index
from ingest.report import pending as _pending
from ingest.state import JsonFile, data_root, expire_asks, one_at_a_time, open_ask, open_keys
from ingest.state import answer_ask as _answer_ask

__all__ = [
    "TOOLS",
    "answer",
    "asks",
    "edit",
    "file",
    "gate",
    "index",
    "lint",
    "pending",
    "profiles",
    "show",
    "status",
    "take",
    "take_uploads",
    "upload_queue",
    "uploads",
    "usage",
    "verify",
    "watch_plan",
]

INDEX_FILE = "INDEX.md"
_MOST_REFUSED = 20  # how many refusals `usage` prints; its JSON has them all


def _store(profile: Profile) -> MutableMapping[str, bytes]:
    return _record.folder_store(profile.raw_path)


def _state_dir(profile: Profile) -> Path:
    return data_root() / slugify(profile.name)


def _asks(profile: Profile) -> MutableMapping[str, Any]:
    return JsonFile(_state_dir(profile) / "asks.json")


def _events(profile: Profile) -> JsonLines:
    return JsonLines(_state_dir(profile) / "events.jsonl")


def upload_queue(
    profile: Profile, queue: str | Path | MutableMapping[str, bytes] = ""
) -> MutableMapping[str, bytes]:
    """Where the uploads for a profile wait: ``queue`` (a folder, or a store), else a folder in its state folder."""
    if not isinstance(queue, (str, Path)):
        return queue
    return _uploads.folder_queue(queue or _state_dir(profile) / "uploads")


def _log(profile: Profile, what: str, **said: Any) -> str:
    """Note an event. The log never costs the work: the reason it could not be written is returned."""
    try:
        _events(profile).append(event(what, **said))
    except Exception as e:  # noqa: BLE001 -- whatever it is, the item is filed
        return f"not noted in the event log: {type(e).__name__}: {e}"
    return ""


def _counts(profile: Profile, *, since: str = "") -> dict[str, Any]:
    """What came in, from the event log and, for the dates and the contents, the records."""

    @cache
    def date_of(record_id: str) -> str:
        return _record.date_of(record_id, store=_store(profile))

    @cache
    def record_of(record_id: str) -> dict[str, Any]:
        return _record.read_if_there(record_id, store=_store(profile))

    return _usage(_events(profile), since=since, date_of=date_of, record_of=record_of)


def _sender_of(record: dict[str, Any], profile: Profile) -> dict[str, str]:
    """Who sent a record in, as the log has it, else its authors."""
    try:
        came = [e for e in _events(profile) if e.get("record") == record["id"] and e["event"] == "received"]
    except OSError:
        came = []
    if came:
        return {k: came[-1][k] for k in ("who", "author") if k in came[-1]}
    return {"author": _names(record.get("authors") or ())}


def _names(authors: Any) -> str:
    return ", ".join(map(str, authors))


def _plain(text: str) -> str:
    """``text`` on one line, with nothing a terminal would act on."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text)


def _fail(kind: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error_kind": kind, "summary": message}


def _records(profile: Profile, store: MutableMapping[str, bytes]):
    return _record.iter_records(store=store, also_read=profile.raw.also_read_schemas)


def _excluded(item: Item, profile: Profile) -> list[str]:
    """The parts of an item that must stay out of git (none when the place is not committed)."""
    if not profile.raw.commit:
        return []
    is_private = any(n and not profile.raw.may_commit(n) for n in (item.sent_as, *item.sent_also_as))
    return [name for name in item.parts if is_private or not profile.raw.may_commit(name)]


def _guard_place(profile: Profile) -> None:
    """Make the raw place safe before anything is filed there (see :mod:`ingest.guard`)."""
    root = profile.raw_path
    if profile.raw.commit:
        guard.check_commit_place(root)
    else:
        root.mkdir(parents=True, exist_ok=True)
        guard.ignore_all(root)


def _guard_file(names: list[str]) -> dict[str, bytes]:
    """The file that keeps the parts ``names`` of a record out of git, by its name."""
    lines = "".join(guard.gitignore_line(n) + "\n" for n in sorted(names))
    return {".gitignore": lines.encode("utf-8")} if names else {}


def _write_index(profile: Profile, store: MutableMapping[str, bytes]) -> Path:
    text = render_index(_records(profile, store), profile=profile.name)
    path = profile.raw_path / INDEX_FILE
    path.write_text(text, encoding="utf-8")
    return path


def _display_path(profile: Profile, target: str) -> str:
    """A target as the digest shows it: relative to the profile's root, else with ``~`` for home.

    Digests and asks are often committed with the project's records, and an absolute local
    path there says whose machine it was.
    """
    path = Path(target).expanduser()
    if not path.is_absolute():
        return target
    root = profile.resolve(".")
    if path.is_relative_to(root):
        return path.relative_to(root).as_posix() or "."
    home = Path.home()
    return "~/" + path.relative_to(home).as_posix() if path.is_relative_to(home) else target


#: Knowledge kinds whose kind wins over the proposal's own (only the owner changes them when contradicted).
_FIRM_KINDS = ("decision", "spec")

#: The note on a change whose target no knowledge place of the profile holds.
_NO_PLACE = "no knowledge place of the profile holds this target: taken as private"


def _completer(profile: Profile, *, unplaced: set[str] | None = None):
    """Fill a proposal with what the profile knows about its target, keeping the stricter value.

    The completed proposals whose target (a path) no knowledge entry holds are added to ``unplaced`` (by ``id``).
    """
    strict = {"private": 0, "shared": 1, "public": 2}

    def complete(p: Proposal) -> Proposal:
        places = profile.places_of(str(Path(p.target).expanduser()))
        k = profile.knowledge_of(str(Path(p.target).expanduser()))
        p = dataclasses.replace(p, target=_display_path(profile, p.target))
        if k is None:
            if unplaced is not None and p.target_kind not in ("record", _SOURCE):
                unplaced.add(id(p))
            return p
        firm = next((e for e in places if e.kind in _FIRM_KINDS), None)  # one way in is a decision: it is one
        kind = (
            firm.kind
            if firm
            else k.kind
            if p.target_kind == "notes" or k.kind in _FIRM_KINDS
            else p.target_kind
        )
        audience = max(p.audience, k.audience, key=lambda a: strict.get(a, 2))
        return dataclasses.replace(
            p,
            target_kind=kind,
            audience=audience,
            entrenched=p.entrenched or any(e.entrenched for e in places),
        )

    return complete


def _again_proposal(record: dict[str, Any], again: dict[str, Any]) -> Proposal:
    """Whether to integrate, a second time, material that came again. One question per round.

    The key holds how often the record had been reopened when the copy came: a no stands for
    later copies too, and a yes, once done, does not answer for the next copy.
    """
    first = str(record.get("sent") or record.get("received") or "")[:10]
    status = (record.get("integration") or {}).get("status", "none")
    named = f' ("{again["title"]}")' if again.get("title") not in ("", None, record.get("title")) else ""
    return Proposal(
        verb="noop",
        target=record["id"],
        target_kind="record",
        summary=(
            f'{again["source"]["ref"]}{named} is identical to "{record.get("title") or record["id"]}" '
            f"of {first}: integrate it again?"
        ),
        proposed="integrate the same material a second time",
        why=(
            f"no: nothing in it is new, and the first copy was integrated, then superseded by {record['superseded_by']}"
            if record.get("superseded_by")
            else f"no: nothing in it is new, and the first copy is {status}"
        ),
        default="do not integrate it again",
        duplicate=True,
        key=hashlib.sha256(f"duplicate|{record['id']}|{again['round']}".encode()).hexdigest()[:16],
    )


#: The target kind of a question about what a source says now: a yes to it is :func:`_record.go_back`.
_SOURCE = "source"


def _back_proposal(record: dict[str, Any], latest: dict[str, Any], *, sent: str = "") -> Proposal:
    """Whether a source went back to what ``record`` holds, from ``latest``, which it said last.

    One question each time the source comes to ``latest``: the key holds how often it went
    back there, so that a no does not answer for a later turn, nor a late yes act on one.
    """
    said = str(record.get("sent") or record.get("received") or "")[:10]
    over, turn = latest["id"], len(latest.get("returned") or ())
    return Proposal(
        verb="noop",
        target=record["id"],
        target_kind=_SOURCE,
        summary=(
            f'{record["source"]["ref"]} sent "{record.get("title") or record["id"]}" of {said} again, '
            f"after it had said {over}: did it change back?"
        ),
        proposed=f"integrate {record['id']} again, in place of {over}",
        why="no: the dates cannot tell a change back from an old copy sent again",
        default=f"{over} stands",
        duplicate=True,
        sent=sent,
        key=hashlib.sha256(f"back|{record['id']}|{over}|{turn}".encode()).hexdigest()[:16],
    )


def _still_in_doubt(filed: _record.Filed, existing: list[dict[str, Any]]) -> bool:
    """Whether the source still stands where the item left it, now that its whole batch is filed."""
    if not filed.in_doubt:
        return False
    return _record.said_last(filed.record["source"]["ref"], existing)["id"] == filed.in_doubt["id"]


def _ask_of_duplicates(
    filed: list[_record.Filed], profile: Profile, existing: list[dict[str, Any]]
) -> list[Decision]:
    """Gate what came again: a source that may have gone back, and the copies already integrated."""
    proposals = {}
    for f in filed:
        if _still_in_doubt(f, existing):
            p = _back_proposal(f.record, f.in_doubt, sent=f.sent)
            proposals.setdefault(p.key, p)
        if f.again and "round" in f.again and not _pending([f.record]):
            p = _again_proposal(f.record, f.again)
            proposals.setdefault(p.key, p)
    if not proposals:
        return []
    ledger = _asks(profile)
    for key, p in proposals.items():
        _note_later_date(key, p.sent, ledger)
    decisions = decide(proposals.values(), overrides=profile.gate, asked=dict(ledger))
    # even over the cap: the items are settled now, so nothing would bring a question back
    _open_asks(decisions, ledger, profile, over_cap=True)
    return decisions


def _note_later_date(key: str, sent: str, ledger: MutableMapping[str, Any]) -> None:
    """Keep the last date at which the item of a question came: a yes takes that one."""
    if sent and (asked := ledger.get(key)):
        before = str(asked["proposal"].get("sent") or "")
        if not before or _record.is_older(before, sent):
            ledger[key] = {**asked, "proposal": {**asked["proposal"], "sent": sent}}


def _open_asks(
    decisions: list[Decision],
    ledger: MutableMapping[str, Any],
    profile: Profile,
    *,
    record: str = "",
    over_cap: bool = False,
) -> None:
    for d in decisions:
        if (d.mode == "ask" or over_cap) and d.proposal.key not in ledger:
            open_ask(
                d.proposal,
                record_id=record or d.proposal.target,
                asks=ledger,
                expiry_days=float(profile.gate.get("ask_expiry_days", 7)),
            )


def _save_digest(digest: str, profile: Profile, *, when: str, record: str = "") -> Path:
    """Save a digest in a file of its own: two saved in the same second never overwrite each other."""
    stem = f"{when.replace(':', '')}{'-' + slugify(record) if record else ''}"
    folder = _state_dir(profile) / "digests"
    folder.mkdir(parents=True, exist_ok=True)
    for n in count(1):
        path = folder / f"{stem}{'' if n == 1 else f'-{n}'}.md"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(digest)
        return path
    raise AssertionError("unreachable")  # count() never ends


def _file_items(items: list[Item], profile: Profile, absorbed_by: str, who: str = "") -> dict[str, Any]:
    who = str(who)  # as the log has it: an app's id may be a number
    with one_at_a_time(profile.raw_path):
        return _file_items_alone(items, profile, absorbed_by, lambda item: who)


def _file_items_alone(
    items: Iterable[Item],
    profile: Profile,
    absorbed_by: str,
    who_sent: Callable[[Item], str],
    *,
    failed: MutableMapping[str, str] | None = None,
) -> dict[str, Any]:
    """File items, read one by one as they are filed.

    With ``failed``, their caller keeps what is not filed: an item that cannot be is noted there,
    by its source, and does not stop the others.
    """
    unlogged, refused = [], []

    def note(what: str, item: Item, **said: Any) -> str:
        sizes = (
            len(p) if isinstance(p, bytes) else len(p.encode("utf-8", "replace")) for p in item.parts.values()
        )
        said = {"author": _names(item.authors), "source": item.source, "bytes": sum(sizes), **said}
        if what == "refused":
            names = _record.names_of(item)
            said.update(dated=_record.dated(item), key=names["key"], text_key=names["text_key"])
        unlogged.append(_log(profile, what, who=who_sent(item), **said))
        return unlogged[-1]

    try:
        _guard_place(profile)
        store = _store(profile)
        existing = list(_records(profile, store))  # read once per batch
    except Exception as e:
        is_unsafe = isinstance(e, guard.UnsafePlace)
        for item in items if failed is None else ():
            note("failed", item, why="unsafe_place" if is_unsafe else type(e).__name__)
        if is_unsafe:
            return _fail("unsafe_place", str(e))
        raise
    results, kept_out, all_filed = [], {}, []
    try:
        log = _events(profile)
        if profile.limits.of_a_day:
            log.check_writable()
        today = DayCount(log, profile.limits)
    except OSError as e:  # nobody could say what the day holds
        why = f"{profile.name}: nothing filed, the event log that a cap of a day counts from cannot be read or written: {e}"
        return _fail("unreadable", why)
    try:
        refused_first = came_first(log)
    except OSError:  # without a cap of a day, a log that cannot be read costs no work
        refused_first = came_first(())

    def let_in(size: int, who: str) -> None:
        """Raise when a new record of ``size`` bytes is over a cap; what is filed already adds nothing."""
        check_size(size, profile.limits)
        today.check(size, who=who)

    for item in items:
        names = _excluded(item, profile)
        try:
            size = sum(map(len, item.part_bytes().values()))
            filed = _record.file_item(
                item,
                store=store,
                profile=profile.name,
                absorbed_by=absorbed_by,
                title_visible=not names,
                retention=profile.raw.retention,
                also_read=profile.raw.also_read_schemas,
                existing=existing,
                beside=_guard_file(names),
                before_new=partial(let_in, size, who_sent(item)),
                came_first=partial(refused_first, also=tuple(_record.names_of(item).values())),
            )
            if not filed.created and not filed.again:  # (a copy received again adds no file)
                store.update({f"{filed.id}/{name}": data for name, data in _guard_file(names).items()})
        except (TooLarge, OverQuota) as e:
            why = _plain(str(e))  # it can name whoever sent it
            is_unknown = bool(note("refused", item, why=why))
            again = isinstance(e, OverQuota) and e.ever
            refused.append(
                {
                    "source": item.source,
                    "bytes": e.size,
                    "why": why,
                    "logged": not is_unknown,
                    "another_day": again,
                }
            )
            continue
        except Exception as e:
            note("failed", item, why=type(e).__name__)
            if failed is None:
                raise
            failed[item.source] = _plain(f"{type(e).__name__}: {e}")
            continue
        note("received" if filed.created else "duplicate", item, record=filed.id)
        if filed.created:
            today.add(size, who=who_sent(item))
        all_filed.append(filed)
        if names and not filed.again:
            kept_out[filed.id] = names
        results.append(
            {
                **filed.record,
                "_created": filed.created,
                "_superseded": filed.superseded,
                "_older_than": filed.older_than,
                "_kept_out": filed.kept_out,
                "_again": filed.again,
            }
        )
    decisions = _ask_of_duplicates(all_filed, profile, existing)
    index_path = _write_index(profile, store)
    new = sum(r["_created"] for r in results)
    older = sum(bool(r["_older_than"]) for r in results)
    back = sum(filing_state(r) == "back to integrate" for r in results)
    lines = [
        f"{filing_state(r)}: {profile.raw_path / r['id']}"
        + (f" (supersedes {r['_superseded']})" if r["_superseded"] else "")
        + (
            f" ({'first came' if r['_kept_out'] else 'dated'} before {r['_older_than']}, which stands)"
            if r["_older_than"]
            else ""
        )
        + (f" (identical, from {r['_again']['source']['ref']})" if r["_again"] else "")
        for r in results
    ]
    lines += [f"kept out of git in {rid}: {', '.join(n)} (and the title)" for rid, n in kept_out.items()]
    lines += [f"refused: {r['source']}: {r['why']}" for r in refused]
    lines += sorted(set(filter(None, unlogged)))
    out = {
        "ok": True,
        "summary": f"{profile.name}: {new} new record(s)"
        + (f" ({older} older than what stands)" if older else "")
        + f", {len(results) - new} already filed"
        + (f" ({back} back to integrate)" if back else "")
        + (f", {len(refused)} refused" if refused else "")
        + f"; index {index_path}",
        "records": results,
        "index": str(index_path),
    }
    if refused:
        out["refused"] = refused
    if any(r["another_day"] for r in refused):
        # it may come in tomorrow, so it is not settled: whoever sent it is told, a rule tries again
        out.update(ok=False, error_kind="over_quota")
    if not all(r["logged"] for r in refused):
        # settled now, nobody would ever hear of it: the items are to be sent again
        out.update(ok=False, error_kind="refused_unlogged")
    if decisions:
        lines += [
            f"{d.mode}: {d.proposal.summary} (ask {d.proposal.key}; {'; '.join(d.notes) or 'default: ' + d.proposal.default})"
            for d in decisions
        ]
        out["decisions"] = [d.to_dict() for d in decisions]
    if any(d.mode == "ask" for d in decisions):
        when = now_iso()
        digest = render_digest(profile=profile.name, filed=results, decisions=decisions, when=when)
        out["digest"] = str(
            # named after the ask: two calls in one second must not write one file
            _save_digest(
                digest,
                profile,
                when=when,
                record=f"again-{next(d.proposal.key for d in decisions if d.mode == 'ask')}",
            )
        )
    return {**out, "text": "\n".join(lines)}


def file(
    path: str,
    profile: str,
    *,
    kind: str = "document",
    title: str = "",
    source: str = "",
    sent: str = "",
    authors: str = "",
    url: str = "",
    absorbed_by: str = "",
    who: str = "",
) -> dict[str, Any]:
    """File a file, or every file of a folder, verbatim as one record of the profile (idempotent).

    Only a folder's own files are filed: its sub-folders are not read, and ``left_out`` names them.

    Files that one record already holds are not filed again: the record notes that they came
    again, and an ask says so (integrate them a second time? by default, no).

    ``source`` is where it came from (a correspond reference, a URL, a Drive id); ``sent``
    when it was sent or held (ISO 8601); ``authors`` comma-separated handles. ``who`` sent it
    in, for the event log (the user of an app, by the app's id).
    More than the profile's ``[limits] item_bytes`` is refused before it is read (``error_kind``
    ``too_large``). A new item over what may come in on a day is refused too: ``over_quota``
    when another day would take it, ``refused`` when none would.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    handles = [a.strip() for a in authors.split(",") if a.strip()]
    origin = source or f"file:{Path(path).expanduser().name}"

    try:
        item = Item.from_path(
            path,
            kind=kind,
            title=title or None,
            source=source or None,
            sent=sent or None,
            authors=handles,
            url=url or None,
            max_bytes=p.limits.item_bytes,
        )
    except TooLarge as e:
        unlogged = _log(
            p,
            "refused",
            who=who,
            author=_names(handles),
            source=origin,
            bytes=e.size,
            why=str(e),
            dated=sent,
        )
        return {**_fail("too_large", f"{p.name}: refused {origin}: {e}"), "text": unlogged}
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    except OSError as e:
        _log(p, "failed", who=who, author=_names(handles), source=origin, why=type(e).__name__)
        raise
    out = _file_items([item], p, absorbed_by, who)
    if out["ok"] and out.get("refused"):  # nothing came in, and whoever sent it is there to hear so
        out.update(ok=False, error_kind="refused")
    if Path(path).expanduser().is_dir() and (left := sub_folders(Path(path).expanduser())):
        out["left_out"] = left  # only the folder's own files are filed: say what was not
        out["summary"] += f"; left out {len(left)} sub-folder(s), not read: {', '.join(left)}"
    return out


def take(
    profile: str,
    *,
    payload: str = "",
    one: bool = False,
    title: str = "",
    absorbed_by: str = "",
    who: str = "",
) -> dict[str, Any]:
    """File every message of a correspond payload (JSON; ``-`` reads stdin), each as a record, or with ``one`` all as one.

    ``one`` files the messages as a single thread record (a multi-part message, a whole
    thread), titled ``title``. The payload is a rule command's (``{"rule", "items"}``) or
    ``correspond read --json``'s (``{"messages"}``).

    This is the ``command`` of a correspond processing rule: ``correspond set-rule
    <name> ... --command "ingest take <profile>"``. Exit status 0 settles the items. One over
    the profile's ``[limits] item_bytes`` is refused, and settled too: it would be refused each
    time. A rule's runner shows nothing of a run that ends well, so ``pending`` counts what was
    refused and ``usage`` names it; when that log cannot be written the run fails instead. It
    fails too for an item that another day would take (``over_quota``): the rule gives it again.
    ``who`` sent them in, for the event log.
    """
    try:
        p = load_profile(profile)
        if not payload.strip():
            raise ValueError(
                "no payload: give the JSON (a correspond rule's work items, or `correspond read --json`)"
            )
        items = list(items_from_payload(json.loads(payload)))
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    if not items:
        return {"ok": True, "summary": f"{p.name}: nothing to take", "records": []}
    if one:
        items = [one_item(items, title=title)]
    return _file_items(items, p, absorbed_by, who)


def uploads(profile: str, *, queue: str | MutableMapping[str, bytes] = "") -> dict[str, Any]:
    """What an app's users sent that waits to be filed, oldest first (``take-uploads`` files it).

    ``queue`` is the folder the app keeps uploads in, when it is not the profile's own.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    try:
        waits = _queue_in_use(p, queue)
        rows, unknown = _uploads.waiting(waits)
    except OSError as e:
        return _fail("unreadable", f"{p.name}: the queue cannot be read: {e}")
    cannot = _uploads.unreadable(waits)
    lines = [f"{r['at']}  {r['bytes']:>12,} bytes  {_plain(r['who'])}  {r['name']}" for r in rows]
    return {
        "ok": not cannot,
        "error_kind": "unreadable" if cannot else None,
        "summary": f"{p.name}: {len(rows)} upload(s) waiting"
        + (f"; {len(cannot)} folder(s) of the queue cannot be read" if cannot else ""),
        "text": "\n".join(lines + _of_nobody(unknown) + _not_readable(cannot)),
        "uploads": rows,
        "unknown": unknown,
        "unreadable": cannot,
    }


def _queue_in_use(profile: Profile, queue: str | MutableMapping[str, bytes]) -> MutableMapping[str, bytes]:
    """The queue that an app fills; ``OSError`` for a folder that is not there, or that cannot be listed."""
    if queue and isinstance(queue, (str, Path)):
        os.listdir(Path(queue).expanduser())  # a misspelt one must not be made, and look empty
    waits = upload_queue(profile, queue)
    if (folder := _record.folder_of(waits)) is not None:
        os.listdir(folder)  # a store passes over what it may not read
    return waits


def _of_nobody(unknown: list[str]) -> list[str]:
    return [f"nobody's list has {key}: it is there once it is sent again" for key in unknown]


def _not_readable(cannot: list[str]) -> list[str]:
    return [f"cannot be read: {key}: its uploads are not seen until this job may read it" for key in cannot]


def take_uploads(
    profile: str, *, queue: str | MutableMapping[str, bytes] = "", absorbed_by: str = ""
) -> dict[str, Any]:
    """File each upload that waits, verbatim, as a record of the profile, noting who sent it.

    Somebody starts this; the route that takes uploads never does. An upload that is filed
    leaves the queue. One that is not stays, is named, and is tried again the next time. The
    caps of a day held when it was sent, so they are not applied again here; ``item_bytes`` is.
    ``queue`` is the folder the app keeps uploads in, when it is not the profile's own.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    p = dataclasses.replace(p, limits=Limits(item_bytes=p.limits.item_bytes))
    try:
        waits = _queue_in_use(p, queue)
        rows, unknown = _uploads.waiting(waits)
    except OSError as e:
        return _fail("unreadable", f"{p.name}: the queue cannot be read: {e}")
    cannot = _uploads.unreadable(waits)
    unseen = f"; {len(cannot)} folder(s) of the queue cannot be read" if cannot else ""
    if not rows:
        return {
            "ok": not cannot,
            "error_kind": "unreadable" if cannot else None,
            "summary": f"{p.name}: no upload waits" + unseen,
            "text": "\n".join(_of_nobody(unknown) + _not_readable(cannot)),
            "records": [],
            "left": [],
            "unreadable": cannot,
        }
    left: list[dict[str, Any]] = []
    given: dict[str, dict[str, Any]] = {}  # by source, the uploads that were there to file
    failed: dict[str, str] = {}

    def items() -> Iterator[Item]:
        for row in rows:
            try:
                item = _uploads.item_of(row, queue=waits)
            except Exception as e:  # noqa: BLE001 -- one that cannot be read does not hold up the others
                left.append({**row, "why": _plain(str(e))})
                continue
            if item is not None:  # else another run took it
                given[item.source] = row
                yield item

    with one_at_a_time(p.raw_path):
        out = _file_items_alone(
            items(), p, absorbed_by, lambda item: given[item.source]["who"], failed=failed
        )
    if "records" not in out:  # the place itself takes nothing now
        left = [{**row, "why": out["summary"]} for row in rows]
        out = {"records": [], "text": ""}
    else:
        failed.update({r["source"]: r["why"] for r in out.get("refused", ())})
        for source, row in given.items():
            if source not in failed:
                try:
                    _uploads.settle(row, queue=waits)
                except Exception as e:  # noqa: BLE001 -- it is filed: the next run finds it so
                    failed[source] = _plain(f"filed, but still in the queue: {type(e).__name__}: {e}")
        left += [{**given[source], "why": why} for source, why in failed.items()]
    new = sum(r["_created"] for r in out["records"])
    held = len(out["records"]) - new
    lines = [
        out["text"],
        *(f"still waiting: {r['name']}: {r['why']}" for r in left),
        *_of_nobody(unknown),
        *_not_readable(cannot),
    ]
    return {
        **out,
        "ok": not left and not cannot,
        "error_kind": "left_waiting" if left else "unreadable" if cannot else None,
        "summary": f"{p.name}: {new} upload(s) filed"
        + (f", {held} filed already" if held else "")
        + (f", {len(left)} still waiting" if left else "")
        + (f"; `ingest pending {p.name}` lists what is to integrate" if new else "")
        + unseen,
        "text": "\n".join(filter(None, lines)),
        "left": left,
        "unreadable": cannot,
    }


def index(profile: str) -> dict[str, Any]:
    """Regenerate the profile's INDEX.md, the guide to its raw material."""
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    with one_at_a_time(p.raw_path):
        store = _store(p)
        path = _write_index(p, store)
        n = sum(1 for _ in _records(p, store))
    return {"ok": True, "summary": f"{p.name}: {n} record(s) indexed in {path}", "index": str(path)}


def pending(profile: str) -> dict[str, Any]:
    """The records not yet integrated, oldest first, with what is outstanding.

    Names too a record whose date cannot be right, when changes that came since were taken for
    older versions of it because of that date.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    records = list(_records(p, _store(p)))
    rows = _pending(records)
    to_check = _record.taken_for_older(records)
    try:
        refused = len(_counts(p)["refused"])
        also = f"; {refused} item(s) refused, see `ingest usage {p.name}`" if refused else ""
    except OSError as e:
        also = f"; the event log cannot be read, so whether items were refused is not known: {e}"
    text = "\n".join(
        f"{r['id']}  {(r.get('integration') or {}).get('status', 'none'):<10} {r.get('title', '')}"
        for r in rows
    )
    for stands, late in to_check.items():
        text += (
            f"\n{stands} has a date after the day it came, so what came since may have been taken for older: "
            f"{', '.join(late)}. Correct that date in its record.yaml, then file those again"
        )
    if to_check:
        also = f"; {len(to_check)} date(s) to check{also}"
    return {
        "ok": True,
        "summary": f"{p.name}: {len(rows)} record(s) to integrate{also}",
        "text": text.lstrip("\n"),
        "records": [
            {
                "id": r["id"],
                "title": r.get("title"),
                "path": str(p.raw_path / r["id"]),
                "integration": r.get("integration"),
            }
            for r in rows
        ],
    }


def status(
    record: str, state: str, profile: str, *, into: str = "", outstanding: str | None = None
) -> dict[str, Any]:
    """Set a record's integration status (none, partial, integrated), where it went (comma-separated), what is left.

    What was left stays noted when ``outstanding`` is not given; an empty one clears it.
    """
    try:
        p = load_profile(profile)
        with one_at_a_time(p.raw_path):
            store = _store(p)
            before = (_record.read_record(record, store=store).get("integration") or {}).get("status")
            updated = _record.set_status(
                record,
                state,
                store=store,
                into=[i.strip() for i in into.split(",") if i.strip()],
                outstanding=outstanding,
            )
            _write_index(p, store)
    except (FileNotFoundError, KeyError) as e:
        return _fail("not_found", f"no record {record!r}: {e}")
    except ValueError as e:
        return _fail("invalid", str(e))
    unlogged = ""
    if state == "integrated" != before:
        unlogged = _log(p, "integrated", **_sender_of(updated, p), record=record)
    return {
        "ok": True,
        "summary": f"{record}: {state}",
        "integration": updated["integration"],
        **({"text": unlogged} if unlogged else {}),
    }


def usage(profile: str, *, since: str = "", dismiss: str = "") -> dict[str, Any]:
    """Count what came in, from the event log: received, duplicate, refused, failed, integrated, by who sent it.

    ``since`` is a date or a time (``2031-03-04``, ``2031-03-04T09:30:00Z``). Names what was
    refused until it comes in from the same sender, or ``dismiss`` names its source, once it is
    settled otherwise.
    """
    try:
        p = load_profile(profile)
        log = _events(p)
        if dismiss:
            if not any(str(e.get("source", "")) == dismiss for e in _counts(p)["refused"]):
                return _fail("not_found", f"{p.name}: nothing refused is from {dismiss!r}")
            log.append(event("dismissed", source=dismiss))
        counts = _counts(p, since=since)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    except OSError as e:
        return _fail("unreadable", f"the event log cannot be read or written: {e}")

    def said(row: dict[str, int]) -> str:
        return ", ".join(f"{n:,} {_plain(what)}" for what, n in row.items())

    lines = [f"who {_plain(who)}: {said(row)}" for who, row in counts["by_who"].items()]
    lines += [f"author {_plain(who) or '(unknown)'}: {said(row)}" for who, row in counts["by_author"].items()]
    lines += [
        f"refused {e.get('at', '')}: {_plain(str(e.get('source', '')))}: {_plain(str(e.get('why', '')))}"
        for e in counts["refused"][-_MOST_REFUSED:]
    ]
    if (earlier := len(counts["refused"]) - _MOST_REFUSED) > 0:
        lines.append(f"and {earlier} refused earlier (`--json` has them all)")
    return {
        "ok": True,
        "summary": f"{p.name}: {said(counts['total']) or 'nothing came in'}"
        + (f" since {since}" if since else ""),
        "text": "\n".join(lines),
        **counts,
        "log": str(log.path),
    }


def edit(record: str, what: str, profile: str) -> dict[str, Any]:
    """Record a deviation of the filed copy from what was captured (a redaction, a display-name fix), with its reason."""
    try:
        p = load_profile(profile)
        with one_at_a_time(p.raw_path):
            updated = _record.add_edit(record, what, store=_store(p))
    except (FileNotFoundError, KeyError) as e:
        return _fail("not_found", f"no record {record!r}: {e}")
    except ValueError as e:
        return _fail("invalid", str(e))
    return {"ok": True, "summary": f"{record}: edit recorded ({len(updated['edits'])} in all)"}


def verify(profile: str) -> dict[str, Any]:
    """Fixity check of every record: files whose bytes no longer match the hash taken when filed.

    Names too the folders whose record cannot be read or is missing, which nothing else shows.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    store = _store(p)
    bad = {}
    n = 0
    with one_at_a_time(p.raw_path):  # what a run is filing now has no record yet
        for r in _records(p, store):
            n += 1
            mismatched = _record.verify(r["id"], store=store)
            if mismatched:
                bad[r["id"]] = mismatched
        damaged = _record.damaged(store=store)
    lines = [f"{rid}: {', '.join(names)}" for rid, names in bad.items()]
    lines += [f"{rid}: {why}" for rid, why in damaged.items()]
    return {
        "ok": not bad and not damaged,
        "error_kind": "fixity" if bad else "damaged" if damaged else None,
        "summary": f"{p.name}: {n} record(s) checked, {len(bad)} changed since filed"
        + (f"; {len(damaged)} folder(s) without a record that can be read" if damaged else ""),
        "text": "\n".join(lines),
        "changed": bad,
        "damaged": damaged,
    }


def gate(findings: str, profile: str, *, record: str = "", write: bool = True) -> dict[str, Any]:
    """Classify a tie-back's proposals into act / digest / ask, and write the run's digest.

    ``findings`` is JSON text or a JSON file: a list of proposals, or ``{"record": ..., "proposals": [...]}``.
    What the profile knows about each target (its kind, who reads it, whether it is
    entrenched) is filled in before the gate decides, keeping whichever is stricter.
    Asks are recorded in the profile's asks ledger (so none is asked twice) and expired ones
    resolve to their default. With ``write`` (default), the digest is saved under the data root;
    without it, nothing is written: the asks ledger is left as it is, and the digest only shows what a run would do.
    """
    try:
        p = load_profile(profile)
        text = (
            findings
            if findings.lstrip()[:1] in ("{", "[")
            else Path(findings).expanduser().read_text(encoding="utf-8")
        )
        data = json.loads(text)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    proposals = data.get("proposals", []) if isinstance(data, dict) else data
    record = record or (data.get("record", "") if isinstance(data, dict) else "")
    with one_at_a_time(p.raw_path):
        ledger = _asks(p)
        view = (
            ledger if write else dict(ledger)
        )  # without write: read as a run would leave them, left as they are
        expired = expire_asks(asks=view)
        asked = dict(view)
        try:
            unplaced: set[int] = set()
            decisions = decide(
                proposals, overrides=p.gate, asked=asked, complete=_completer(p, unplaced=unplaced)
            )
            decisions = [
                dataclasses.replace(d, notes=(*d.notes, _NO_PLACE)) if id(d.proposal) in unplaced else d
                for d in decisions
            ]
        except (TypeError, ValueError) as e:
            return _fail("invalid", f"a proposal is malformed: {e}")
        if write:
            _open_asks(decisions, ledger, p, record=record)
    filed = []
    if record:
        try:
            filed = [{**_record.read_record(record, store=_store(p)), "_created": True}]
        except KeyError:
            filed = []
    when = now_iso()
    digest = render_digest(profile=p.name, filed=filed, decisions=decisions, expired=expired, when=when)
    out: dict[str, Any] = {
        "ok": True,
        "summary": (
            f"{p.name}: {sum(d.mode == 'act' for d in decisions)} act, "
            f"{sum(d.mode == 'digest' for d in decisions)} digest, {sum(d.mode == 'ask' for d in decisions)} ask"
        ),
        "text": digest,
        "decisions": [d.to_dict() for d in decisions],
    }
    if write:
        out["digest"] = str(_save_digest(digest, p, when=when, record=record))
    return out


#: Places that are not pages written from the registers: the registers themselves, a history, instructions.
_NOT_DERIVED = ("facts", "questions", "decision", "skill")
_NAMES_SHOWN = 3  # files named in a one-line summary
_LOG_FILE = "log.md"  # the third register: one line per absorption, so it names what was superseded


def _knowledge_files(profile: Profile) -> dict[Path, Knowledge]:
    """The files to lint, each with its most specific knowledge target.

    Markdown everywhere, and every file of a ``research`` target, where a private term may be
    in anything. The raw and curated records are left out, unless a target names a place in them.
    """
    found = {}
    for target in profile.knowledge:
        place = profile.resolve(target.path)
        for f in sorted(place.rglob("*")) if place.is_dir() else [place]:
            k = profile.knowledge_of(str(f), follow_links=False)  # as found under its target
            wanted = f.suffix.lower() in _kb.PAGE_SUFFIXES or k.kind == "research"
            hidden = any(part.startswith(".") for part in f.relative_to(place).parts)
            records = any(
                f.is_relative_to(d) and not profile.resolve(k.path).is_relative_to(d)
                for d in (profile.raw_path, profile.distil_dir)
            )
            if wanted and not hidden and not records and f.is_file():
                found[f] = k
    return found


def _some(names: list[str]) -> str:
    """The first few names, for a one-line summary."""
    return ", ".join(names[:_NAMES_SHOWN]) + (", ..." if len(names) > _NAMES_SHOWN else "")


def _text_of(path: Path) -> str | None:
    """A file's text, or ``None`` when it is not text."""
    data = path.read_bytes()
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        return data.decode("latin-1") if path.suffix.lower() in _kb.PAGE_SUFFIXES else None
    return None if "\0" in text else text.replace("\r\n", "\n")


def lint(profile: str) -> dict[str, Any]:
    """Check the knowledge base against its registers: stale, unsourced and misplaced claims, as proposals.

    Reads the profile's ``facts`` and ``questions`` targets, and compares every other page with
    them (see :mod:`ingest.lint`). Nothing is written. The result has the shape ``gate`` takes;
    a proposal about a sentence is a ``candidate``, to be read before it is acted on. A register
    or research folder that is missing or cannot be read is an error, never a clean result.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    try:
        settings = _lint.lint_settings(p.lint)
    except ValueError as e:
        return _fail("invalid", f"the profile's [lint] table: {e}")
    targets = {
        kind: [k for k in p.knowledge if k.kind == kind] for kind in ("facts", "questions", "research")
    }
    if missing := [k.path for ks in targets.values() for k in ks if not p.resolve(k.path).exists()]:
        return _fail(
            "not_found", f"{p.name}: the profile names a place that is not there: {', '.join(missing)}"
        )
    if settings["private_terms"] and not targets["research"]:
        return _fail(
            "invalid", f'{p.name}: private_terms needs a [[knowledge]] of kind "research" to look in'
        )
    if not any(targets.values()):
        return _fail(
            "no_register",
            f'{p.name}: nothing to lint against. Give the profile a [[knowledge]] of kind "facts" or '
            '"questions": a table with Id, Fact (or Question) and Status columns',
        )
    files = _knowledge_files(p)
    show = {f: _display_path(p, str(f)) for f in files}
    texts = {f: _text_of(f) for f in files}
    rows: dict[str, list[_kb.Row]] = {"facts": [], "questions": []}
    read, registers = set(), set()
    for f, k in files.items():
        if k.kind in rows and texts[f] is not None:
            record = _kb.parse_question_record(texts[f], place=show[f]) if k.kind == "questions" else None
            for row in [record] if record else _kb.parse_register(texts[f], place=show[f]):
                kind = "questions" if row.is_question else k.kind
                rows[kind].append(row)
                read |= {k.path} if kind == k.kind else set()
            registers |= {k.path} if _kb.holds_facts(texts[f]) else set()
    if unread := [k.path for k in targets["facts"] if k.path not in registers]:
        return _fail(
            "no_register",
            f"{p.name}: no fact read from {', '.join(unread)}: a register has Id, Fact and Status columns",
        )
    facts, questions = rows["facts"], rows["questions"]
    pages = [
        _kb.Page(
            show[f],
            texts[f] or "",
            kind=k.kind,
            audience=p.audience_of(str(f)),
            name=f.relative_to(p.resolve(k.path)).as_posix() if f != p.resolve(k.path) else f.name,
        )
        for f, k in files.items()
        if (texts[f] is not None or k.kind == "research")
        and k.kind not in _NOT_DERIVED
        and (k.kind == "research" or f.name.lower() != _LOG_FILE)
    ]
    repeated = [ref for ref, n in Counter(r.ref for r in (*facts, *questions)).items() if n > 1]
    notes = [
        f"no {kind[:-1]} read from {k.path}" for kind in rows for k in targets[kind] if k.path not in read
    ]
    notes += [f"not there: {k.path}" for k in p.knowledge if not p.resolve(k.path).exists()]
    if no_source := dict.fromkeys(r.place for r in facts if r.source is None):
        notes.append(f"no Source column, so sources were not checked: {_some(list(no_source))}")
    if not_text := [show[f] for f in files if texts[f] is None]:
        notes.append(
            f"{len(not_text)} file(s) are not text, so only their names were checked: {_some(not_text)}"
        )
    notes += [f"more than one row has the id {ref}" for ref in repeated]
    waiting = _pending(_records(p, _store(p))) if p.raw_path.is_dir() else []
    found = _lint.lint_pages(pages, facts=facts, questions=questions, pending=waiting, settings=settings)
    counts = {c: n for c in _lint.CHECKS if (n := sum(f.check == c for f in found))}
    return {
        "ok": True,
        "summary": (
            f"{p.name}: {len(found)} finding(s) in {len(pages)} page(s) against {len(facts)} fact(s) and "
            f"{len(questions)} question(s)"
            + (f" ({', '.join(f'{c} {n}' for c, n in counts.items())})" if counts else "")
            + "".join(f"; {note}" for note in notes)
        ),
        "text": "\n".join(
            f"{f.check:<12} {'candidate' if f.proposal.candidate else 'exact':<9} {f.proposal.target} {f.proposal.place}".rstrip()
            + f": {f.proposal.summary}"
            + (f"\n    > {f.proposal.current}" if f.proposal.current else "")
            for f in found
        ),
        "counts": counts,
        "proposals": [f.to_dict() for f in found],
    }


def asks(profile: str, *, all: bool = False) -> dict[str, Any]:
    """The asks waiting for the owner (with ``all``, every ask, answered and expired included).

    Asks past their expiry resolve to their default here too, and are told in a digest saved under the data root.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    with one_at_a_time(p.raw_path):
        ledger = _asks(p)
        expired = expire_asks(asks=ledger)
    rows = {k: v for k, v in ledger.items() if all or v.get("state") == "open"}
    text = "\n".join(
        f"{k}  {v['state']:<8} until {v['expires'][:10]}  {v['proposal']['summary']}  (default: {v.get('default')})"
        for k, v in rows.items()
    )
    out: dict[str, Any] = {
        "ok": True,
        "summary": f"{p.name}: {len(open_keys(ledger))} open ask(s)"
        + (f"; {len(expired)} expired into their default now, told in a digest" if expired else ""),
        "text": text,
        "asks": rows,
    }
    if expired:  # a default applied by silence is told, as a gate run tells it
        when = now_iso()
        digest = render_digest(profile=p.name, expired=expired, when=when)
        out["digest"] = str(_save_digest(digest, p, when=when))
    return out


def _is_open_question(key: str, record_id: str, store: MutableMapping[str, bytes]) -> bool:
    """Whether asking now if the source of a record changed back would be the question ``key``."""
    record = _record.read_record(record_id, store=store)
    latest = _record.said_last(record["source"]["ref"], list(_record.iter_records(store=store)))
    return latest is not None and _back_proposal(record, latest).key == key


def answer(key: str, reply: str, profile: str) -> dict[str, Any]:
    """Close an ask with the owner's answer (the agent then acts on it).

    Whether to integrate a copy again, or whether a source changed back, is acted on here, so
    the reply is "yes" (the record goes back among those to integrate) or "no", alone or before
    a comma, a stop or a dash; any other leaves the ask open. A yes may correct an earlier no.
    """
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    with one_at_a_time(p.raw_path):
        return _answer(key, reply, p)


def _answer(key: str, reply: str, p: Profile) -> dict[str, Any]:
    try:
        ledger = _asks(p)
        asked = ledger[key]
    except ValueError as e:
        return _fail("invalid", str(e))
    except KeyError:
        return _fail("not_found", f"no ask {key!r}")
    done = ""
    if asked["proposal"].get("duplicate"):
        record, said = asked["proposal"]["target"], said_yes_or_no(reply)
        if not said:
            return _fail(
                "invalid",
                f"reply yes or no, then a comma before anything else (integrate {record} again?): {reply!r}",
            )
        if asked.get("reopened"):
            return _fail("invalid", f"ask {key} was answered yes already: {record} was put back to integrate")
        done = ": not integrated again"
        if said == "yes":
            store = _store(p)
            back = asked["proposal"].get("target_kind") == _SOURCE
            try:
                moved_on = back and not _is_open_question(key, record, store)
                if back and not moved_on:
                    _record.go_back(record, store=store, sent=asked["proposal"].get("sent") or "")
                elif not back:
                    _record.reopen(record, "integrate again: the same material came again", store=store)
            except KeyError:
                return _fail("not_found", f"no record {record!r}")
            if moved_on:
                done = ": nothing changed, as the source has said something else since"
            else:
                _write_index(p, store)
                ledger[key] = {**asked, "reopened": now_iso()}
                done = f": {record} is to integrate again"
    if not done:
        done = (
            ": the gate does this change when it is proposed again"
            if read_answer(reply) == "yes"
            else ": the gate only tells this change from now on, with the answer (a plain yes has it done)"
        )
    entry = _answer_ask(key, reply, asks=ledger)
    return {"ok": True, "summary": f"ask {key} answered{done}", "ask": dict(entry)}


def watch_plan(profile: str) -> dict[str, Any]:
    """The correspond and whenthen commands that make the profile's channels watched (printed, not run)."""
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    refs = list(p.watch.get("refs", ()))
    if not refs:
        return _fail("invalid", f"profile {p.name!r} has no [watch] refs")
    every = p.watch.get("every", "2h")
    machine = p.watch.get("machine", "")
    profile_arg = shlex.quote(str(p.source_file or p.name))
    lines = [f"correspond subscribe {shlex.quote(ref)} --context {shlex.quote(p.name)}" for ref in refs]
    lines.append(
        f"correspond set-rule ingest-{p.name} "
        + shlex.quote(
            f"File each new message verbatim with ingest, then integrate it per the ingest skill (profile {p.name})."
        )
        + f" --context {shlex.quote(p.name)} --command {shlex.quote('ingest take ' + profile_arg)}"
    )
    lines.append(
        f"whenthen add sync-{p.name} --intent update-correspondences --every {shlex.quote(str(every))} --dry-run"
    )
    integrate_every = p.watch.get("integrate_every", "")
    if integrate_every:
        prompt = (
            f"Follow the ingest skill: integrate the pending records of profile {p.name} "
            f"(`ingest pending {p.name}`), then gate the proposals and leave the digest."
        )
        lines.append(
            f"whenthen add integrate-{p.name} --agent {shlex.quote(prompt)} --every {shlex.quote(str(integrate_every))}"
            f" --agent-tools {shlex.quote(str(p.watch.get('agent_tools', 'Read,Grep,Glob,Edit,Write,Bash(ingest:*),Bash(git:*),Bash(rg:*)')))}"
            f" --agent-budget {shlex.quote(str(p.watch.get('agent_budget', '2')))}"
            + (f" --machine {shlex.quote(str(machine))}" if machine else "")
            + " --dry-run"
        )
    return {
        "ok": True,
        "summary": f"{p.name}: {len(refs)} reference(s) to watch every {every} (commands printed, nothing run)",
        "text": "\n".join(lines),
        "commands": lines,
    }


def show(profile: str) -> dict[str, Any]:
    """The profile as ingest reads it: where raw copies go, what is tied back to (firmest first), who reads what."""
    try:
        p = load_profile(profile)
    except (FileNotFoundError, ValueError) as e:
        return _fail("invalid", str(e))
    knowledge = [
        {**dataclasses.asdict(k), "resolved": str(p.resolve(k.path)), "exists": p.resolve(k.path).exists()}
        for k in p.knowledge
    ]
    text = "\n".join(
        [
            f"raw: {p.raw_path} (commit: {p.raw.commit})",
            f"takeaways: {p.distil_dir}" + (f" (template {p.resolve(p.template)})" if p.template else ""),
            f"people: acquaint project {p.acquaint_project or '(none)'}",
        ]
        + ([] if p.limits != Limits() else ["cap: none"])
        + ([] if (cap := p.limits.item_bytes) is None else [f"cap: {cap:,} bytes an item"])
        + [
            f"cap: {n:,} {name.removesuffix('_per_day').split('_')[-1]} a day"
            + (" for each person" if name.startswith("person_") else "")
            for name, n in dataclasses.asdict(p.limits).items()
            if name.endswith("_per_day") and n is not None
        ]
        + [
            f"{k['kind']:<9} {k['audience']:<7} {'entrenched' if k['entrenched'] else '':<10} {k['resolved']}"
            + ("" if k["exists"] else "  (missing)")
            for k in knowledge
        ]
    )
    return {
        "ok": True,
        "summary": f"profile {p.name} ({p.source_file})",
        "text": text,
        "raw": str(p.raw_path),
        "distil": str(p.distil_dir),
        "template": p.template,
        "acquaint_project": p.acquaint_project,
        "knowledge": knowledge,
        "gate": dict(p.gate),
        "watch": dict(p.watch),
        "lint": dict(p.lint),
        "limits": dataclasses.asdict(p.limits),
    }


def profiles() -> dict[str, Any]:
    """The profiles found by name, and where."""
    d = profiles_dir()
    names = sorted(x.stem for x in d.glob("*.toml")) if d.is_dir() else []
    return {
        "ok": True,
        "summary": f"{len(names)} profile(s) in {d}",
        "text": "\n".join(names),
        "profiles": names,
    }


#: Every operation, in the order the CLI lists them.
TOOLS = (
    file,
    take,
    uploads,
    take_uploads,
    index,
    pending,
    status,
    usage,
    edit,
    verify,
    lint,
    gate,
    asks,
    answer,
    watch_plan,
    show,
    profiles,
)
