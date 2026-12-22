# SPDX-License-Identifier: MIT
"""The asks ledger: questions put to the owner, kept so none is asked twice and none stays open forever.

One JSON document per profile, under the data root (``$INGEST_DATA_DIR``, else
``~/.local/share/ingest``): ``<root>/<profile>/asks.json``, mapping an ask's key to its
proposal, the record it came from, when it was asked, when it expires, and its state
(``open``, ``answered``, ``expired``). The ledger is a ``MutableMapping`` (seam
``asks=``); a ``dict`` in tests.

>>> asks = {}
>>> from ingest.gate import Proposal
>>> p = Proposal(verb="contradicts", target="d.md", summary="x", target_kind="decision")
>>> open_ask(p, record_id="20310311__x", asks=asks, expiry_days=7, now="2031-03-14T00:00:00Z")["expires"]
'2031-03-21T00:00:00Z'
>>> [a["state"] for a in expire_asks(asks=asks, now="2031-03-22T00:00:00Z")]
['expired']
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, MutableMapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ingest.gate import Proposal
from ingest.items import now_iso

__all__ = ["JsonFile", "answer_ask", "data_root", "expire_asks", "open_ask", "open_keys"]


def data_root() -> Path:
    """The package's state folder: ``$INGEST_DATA_DIR``, else ``~/.local/share/ingest``."""
    return Path(os.environ.get("INGEST_DATA_DIR", "~/.local/share/ingest")).expanduser()


class JsonFile(MutableMapping):
    """A ``MutableMapping`` kept as one JSON file, written whole on every change."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self._data: dict[str, Any] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        tmp.replace(self.path)

    def __getitem__(self, k):
        return self._data[k]

    def __setitem__(self, k, v):
        self._data[k] = v
        self._save()

    def __delitem__(self, k):
        del self._data[k]
        self._save()

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _fmt(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def open_ask(
    proposal: Proposal,
    *,
    record_id: str,
    asks: MutableMapping[str, Any],
    expiry_days: float,
    now: str | None = None,
) -> Mapping[str, Any]:
    """Record an ask as open (a no-op returning the existing entry when its key is already open)."""
    if proposal.key in asks and asks[proposal.key]["state"] == "open":
        return asks[proposal.key]
    asked = now or now_iso()
    entry = {
        "state": "open",
        "asked_at": asked,
        "expires": _fmt(_parse(asked) + timedelta(days=expiry_days)),
        "record": record_id,
        "default": proposal.default,
        "proposal": proposal.to_dict(),
    }
    asks[proposal.key] = entry
    return entry


def open_keys(asks: Mapping[str, Any]) -> list[str]:
    """The keys of asks still open."""
    return [k for k, v in asks.items() if v.get("state") == "open"]


def answer_ask(key: str, answer: str, *, asks: MutableMapping[str, Any]) -> Mapping[str, Any]:
    """Close an ask with the owner's answer."""
    entry = dict(asks[key])
    entry.update(state="answered", answer=answer, answered_at=now_iso())
    asks[key] = entry
    return entry


def expire_asks(*, asks: MutableMapping[str, Any], now: str | None = None) -> list[Mapping[str, Any]]:
    """Resolve every open ask past its expiry to its default; return the ones resolved now."""
    at = _parse(now or now_iso())
    resolved = []
    for key in list(asks):
        entry = asks[key]
        if entry.get("state") == "open" and _parse(entry["expires"]) <= at:
            entry = {
                **entry,
                "state": "expired",
                "resolved_to": entry.get("default", ""),
                "expired_at": _fmt(at),
            }
            asks[key] = entry
            resolved.append(entry)
    return resolved
