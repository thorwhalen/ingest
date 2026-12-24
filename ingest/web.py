# SPDX-License-Identifier: MIT
"""The upload route: an app adds it, says who is signed in, and what its users send waits for a job.

One path with two methods, for any Starlette or FastAPI app (``pip install 'ingest[web]'``)::

    from ingest.web import upload_route

    app.router.routes.append(upload_route("/uploads", "myproject", who=signed_in))

- ``POST`` takes one file as the body, its name percent-encoded in ``X-File-Name``: 201, or 200
  for what this person sent before. A browser asks before it lets another site send that
  header, so a page elsewhere cannot upload in a visitor's name, unless the app's own CORS
  rules allow it.
- ``GET`` lists what this person sent (the last hundred), each ``waiting`` or ``taken`` by the job.

``who`` is the app's own sign-in check: it is given the request and returns the app's id of
the person, or ``None`` for nobody (401). There is no default. No route gives back the content
of an upload: an app that wants to show one reads the queue behind its own check.

What is taken and what is not is :mod:`ingest.uploads`'s to say. A refusal has an ``error`` for
the page to word (:data:`REFUSALS`) and never tells what other people sent.
"""

from __future__ import annotations

import inspect
import weakref
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import anyio
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ingest.items import OverQuota, TooLarge
from ingest.profile import Profile, load_profile
from ingest.tools import upload_queue
from ingest.uploads import TYPES, WrongUpload, accept, check_name, upload_limits, uploads_of

__all__ = ["REFUSALS", "upload_route"]

#: Why something is not taken: the ``error`` of the answer, its status and its message.
REFUSALS = {
    "signed_out": (401, "sign in first"),
    "no_name": (400, "send the file's name, percent-encoded, in X-File-Name"),
    "wrong_type": (415, "this file is not taken"),
    "too_large": (413, "the file is too large"),
    "day_full": (429, "no more is taken today: try again tomorrow (UTC)"),
    "cut_short": (400, "the file did not arrive whole"),
}
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_SHOWN = {"id": "sha256", "name": "name", "bytes": "bytes", "at": "at", "state": "state"}

Who = Callable[[Request], "str | int | None | Awaitable[str | int | None]"]


class _Refused(Exception):
    def __init__(self, error: str, message: str = "", **more: Any):
        super().__init__(error)
        self.error, self.message, self.more = error, message, more


def _answer(refused: _Refused) -> Response:
    status, message = REFUSALS[refused.error]
    headers = dict(_HEADERS)
    if refused.error == "day_full":
        now = datetime.now(timezone.utc)
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        headers["Retry-After"] = str(int((midnight - now).total_seconds()) + 1)
    said = {"error": refused.error, "message": refused.message or message, **refused.more}
    return JSONResponse(said, status, headers)


async def _signed_in(who: Who, request: Request) -> str:
    said = await run_in_threadpool(who, request)  # it may wait for a database
    if inspect.isawaitable(said):
        said = await said
    if said is None or said == "":
        raise _Refused("signed_out")
    if isinstance(said, bool) or not isinstance(said, (str, int)):
        # "yes, signed in" would make one person of everybody
        raise TypeError(f"who= returns the app's id of the person, or None, not a {type(said).__name__}")
    return str(said)


async def _body(request: Request, *, most: int, idle_seconds: float) -> bytes:
    """The body, read no further than ``most`` bytes, and not waited for once it stands still."""
    too_large = _Refused("too_large", item_bytes=most)
    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and int(declared) > most:
        raise too_large
    read = bytearray()
    chunks = request.stream()
    try:
        while True:
            with anyio.fail_after(idle_seconds):
                chunk = await anext(chunks, None)
            if chunk is None:
                break
            read += chunk
            if len(read) > most:
                raise too_large
    except (ClientDisconnect, TimeoutError):
        raise _Refused("cut_short") from None
    return bytes(read)


def _shown(upload: Mapping[str, Any]) -> dict[str, Any]:
    return {shown: upload[k] for shown, k in _SHOWN.items()}


def upload_route(
    path: str,
    profile: str | Profile,
    *,
    who: Who,
    queue: str | Path | MutableMapping[str, bytes] = "",
    types: Mapping[str, Callable[[bytes], bool]] = TYPES,
    lock: AbstractContextManager | None = None,
    idle_seconds: float = 20,
) -> Route:
    """The route to add to an app at ``path``, for uploads that ``ingest take-uploads <profile>`` files.

    ``who`` says who is signed in (sync or async). ``queue`` is where uploads wait, a folder or a
    store: by default the profile's folder in the state folder, which the job reads too; when it
    is another one, give the job the same. ``types`` are the endings taken, in small letters and
    without the dot, each with the check of its bytes. ``lock`` keeps two uploads apart when the
    app runs as several processes over a store that is not a folder; it is entered once for each
    upload. A file of which nothing more comes for ``idle_seconds`` is given up, since the person's
    next one waits for it. The caps are the profile's
    ``[limits]``, read once, here.
    """
    if wrong := [t for t in types if t != t.lower().strip(" .") or "." in t or not t]:
        raise ValueError(f"types= has endings like 'pdf', not {wrong[0]!r}")
    profile = load_profile(profile)
    limits = upload_limits(profile.limits)
    waits = upload_queue(profile, queue)
    # one upload of a person at a time is read into memory; the others of theirs wait unread
    reading: weakref.WeakValueDictionary[str, anyio.Lock] = weakref.WeakValueDictionary()

    async def receive(request: Request, person: str) -> Response:
        try:
            name = unquote(request.headers.get("x-file-name", ""), errors="strict")
        except UnicodeDecodeError:
            name = ""
        if not name:
            raise _Refused("no_name")
        turn = reading.setdefault(person, anyio.Lock())
        try:
            check_name(name, types=types)  # before the file is read
            async with turn:
                data = await _body(request, most=limits.item_bytes, idle_seconds=idle_seconds)
                upload, is_new = await run_in_threadpool(
                    accept, data, name=name, who=person, queue=waits, limits=limits, types=types, lock=lock
                )
        except WrongUpload as e:
            raise _Refused("wrong_type", str(e), types=list(types)) from None
        except TooLarge:
            raise _Refused("too_large", item_bytes=limits.item_bytes) from None
        except OverQuota as e:  # its own words count what everybody sent
            too_large = e.size > min(limits.person_bytes_per_day, limits.bytes_per_day)
            raise _Refused("too_large" if too_large else "day_full") from None
        return JSONResponse(_shown(upload), 201 if is_new else 200, _HEADERS)

    async def uploads(request: Request) -> Response:
        try:
            person = await _signed_in(who, request)
            if request.method == "POST":
                return await receive(request, person)
            mine = await run_in_threadpool(uploads_of, person, queue=waits)
            return JSONResponse({"uploads": [_shown(u) for u in mine]}, headers=_HEADERS)
        except _Refused as e:
            return _answer(e)

    return Route(path, uploads, methods=["GET", "POST"], name="uploads")
