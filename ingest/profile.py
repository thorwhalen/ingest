# SPDX-License-Identifier: MIT
"""Profiles: where one project's (or person's) material goes, and what it is checked against.

A profile is data, written by hand, one TOML file per project or person, kept wherever
that project's private material lives (it names private paths, so it never belongs in this
package). It is found by name under ``$INGEST_PROFILES`` or ``~/.config/ingest/profiles/``,
or given as a path. Relative paths in it resolve against ``root`` (default: the profile
file's own folder).

.. code-block:: toml

    name = "example"
    root = "~/work/example-hub"          # optional; default: this file's folder

    [raw]                                 # behaviour 1: the verbatim copies
    path = "docs/priv/comms"              # one folder per record: <YYYYMMDD>__<slug>/
    commit = true                         # this place is a private git repository
    never_commit = ["transcript*"]        # patterns that must stay out of git even so
    also_read_schemas = []                # older record schemas to show in the same index
    retention = ""                        # the retention class recorded with each record

    [distil]                              # behaviour 2: the curated record
    path = "docs/priv/comms"              # default: beside the raw copy, as takeaways.md
    template = ""                         # optional path to a template the agent follows

    [[knowledge]]                         # behaviour 3: what to tie back to, firmest first
    path = "docs/decisions"
    kind = "decision"                     # decision | spec | facts | questions | kb | plan | focus | research
                                          # | skill | notes
    audience = "private"                  # private | shared | public
    entrenched = true                     # only a proposal to the owner may change it

    [people]
    acquaint_project = "example"          # people are resolved by acquaint, never here

    [gate]                                # behaviour 4: overrides of the default policy
    max_asks = 5
    ask_expiry_days = 7

    [limits]                              # caps on what is filed; without them, none
    item_bytes = 25_000_000               # one item, all its files together
    person_items_per_day = 20             # new records of one `--who`; also person_bytes_per_day
    bytes_per_day = 500_000_000           # of everybody together; also items_per_day

    [lint]                                # overrides of ingest.lint.DEFAULT_SETTINGS
    private_terms = ["Example Client"]    # names that must never appear in kind = "research"

    [watch]                               # behaviour 5: what correspond follows for it
    refs = ["github:example/demo"]
    every = "2h"

>>> p = Profile.from_dict({"name": "demo", "raw": {"path": "comms"}}, root="/tmp/hub")
>>> p.raw_path.as_posix(), p.raw.commit, p.knowledge
('/tmp/hub/comms', False, ())
"""

from __future__ import annotations

import fnmatch
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from ingest.intake import Limits

__all__ = [
    "AUDIENCES",
    "KNOWLEDGE_KINDS",
    "Knowledge",
    "Profile",
    "RawPlace",
    "find_profile",
    "load_profile",
    "profiles_dir",
]

AUDIENCES = ("private", "shared", "public")
KNOWLEDGE_KINDS = (
    "decision",
    "spec",
    "facts",  # the facts register: one row per fact
    "questions",  # the question register
    "kb",
    "plan",
    "focus",
    "research",  # generic: reusable, with nothing about this project
    "skill",
    "notes",
)


def profiles_dir() -> Path:
    """Where profiles are found by name: ``$INGEST_PROFILES``, else ``~/.config/ingest/profiles``."""
    return Path(os.environ.get("INGEST_PROFILES", "~/.config/ingest/profiles")).expanduser()


@dataclass(frozen=True)
class RawPlace:
    """Where verbatim copies go, and whether that place is a git repository to commit to."""

    path: str
    commit: bool = False
    never_commit: tuple[str, ...] = ()
    also_read_schemas: tuple[str, ...] = ()
    retention: str = ""

    def may_commit(self, name: str) -> bool:
        """Whether a file of this name may be committed (``commit`` on, no ``never_commit`` match)."""
        return self.commit and not any(fnmatch.fnmatch(name, p) for p in self.never_commit)


@dataclass(frozen=True)
class Knowledge:
    """One place to tie back to: a folder or file, its kind, who reads it, how firm it is."""

    path: str
    kind: str = "notes"
    audience: str = "private"
    entrenched: bool = False
    description: str = ""

    def __post_init__(self):
        if self.kind not in KNOWLEDGE_KINDS:
            raise ValueError(f"knowledge kind must be one of {KNOWLEDGE_KINDS}, not {self.kind!r}")
        if self.audience not in AUDIENCES:
            raise ValueError(f"audience must be one of {AUDIENCES}, not {self.audience!r}")


@dataclass(frozen=True)
class Profile:
    """One project's or person's ingest settings. Build it with :meth:`from_dict` or :func:`load_profile`."""

    name: str
    root: Path
    raw: RawPlace
    distil_path: str = ""
    template: str = ""
    knowledge: tuple[Knowledge, ...] = ()
    acquaint_project: str = ""
    gate: Mapping[str, Any] = field(default_factory=dict)
    watch: Mapping[str, Any] = field(default_factory=dict)
    lint: Mapping[str, Any] = field(default_factory=dict)
    limits: Limits = Limits()
    description: str = ""
    source_file: Path | None = None

    def resolve(self, path: str) -> Path:
        """A profile path made absolute against ``root`` (``~`` expanded)."""
        p = Path(path).expanduser()
        return p if p.is_absolute() else self.root / p

    @property
    def raw_path(self) -> Path:
        """The folder that holds one sub-folder per record."""
        return self.resolve(self.raw.path)

    @property
    def distil_dir(self) -> Path:
        """Where curated records go (default: beside each raw copy)."""
        return self.resolve(self.distil_path) if self.distil_path else self.raw_path

    def audience_of(self, target: str) -> str:
        """The audience of a target path: that of the longest knowledge path containing it, else private."""
        target_path = self.resolve(target)
        best, best_len = "private", -1
        for k in self.knowledge:
            kp = self.resolve(k.path)
            if (target_path == kp or kp in target_path.parents) and len(str(kp)) > best_len:
                best, best_len = k.audience, len(str(kp))
        return best

    def knowledge_of(self, target: str) -> Knowledge | None:
        """The knowledge entry that holds a target path (the most specific), or None."""
        target_path = self.resolve(target)
        found = [
            k
            for k in self.knowledge
            if target_path == self.resolve(k.path) or self.resolve(k.path) in target_path.parents
        ]
        return max(found, key=lambda k: len(str(self.resolve(k.path))), default=None)

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, root: str | Path | None = None, source_file: Path | None = None
    ) -> Profile:
        """A profile from parsed TOML; ``root`` is used when the data has none."""
        if "name" not in data:
            raise ValueError("a profile needs a name")
        raw = _table(data, "raw")
        if "path" not in raw:
            raise ValueError(f"profile {data['name']!r}: [raw] path is required (where verbatim copies go)")
        _known_keys(raw, RawPlace, "[raw]")
        _text(raw, "path", "[raw]")
        base = Path(root or ".").expanduser()
        root_path = Path(data["root"]).expanduser() if data.get("root") else base
        if not root_path.is_absolute():
            root_path = base / root_path
        distil = data.get("distil") or {}
        people = data.get("people") or {}
        return cls(
            name=data["name"],
            root=root_path,
            raw=RawPlace(
                path=raw["path"],
                commit=_flag(raw, "commit", "[raw]"),
                never_commit=_strings(raw, "never_commit", "[raw]"),
                also_read_schemas=_strings(raw, "also_read_schemas", "[raw]"),
                retention=str(raw.get("retention", "")),
            ),
            distil_path=distil.get("path", ""),
            template=distil.get("template", ""),
            knowledge=_knowledge(data.get("knowledge", ())),
            acquaint_project=people.get("acquaint_project", ""),
            gate=_table(data, "gate"),
            watch=_table(data, "watch"),
            lint=_table(data, "lint"),
            limits=Limits.from_dict(_table(data, "limits")),
            description=data.get("description", ""),
            source_file=source_file,
        )


def _known_keys(table: Mapping[str, Any], cls: type, where: str) -> None:
    """Refuse a key that ``cls`` has no field for, naming the ones it has (a misspelt key is never passed over)."""
    known = [f.name for f in fields(cls)]
    for name in table:
        if name not in known:
            raise ValueError(f"{where} has no {name!r} (there is: {', '.join(known)})")


def _flag(table: Mapping[str, Any], name: str, where: str) -> bool:
    """A true-or-false setting: ``"false"`` or ``0`` is refused rather than read as true or false."""
    value = table.get(name, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where} {name} must be true or false, not {value!r}")
    return value


def _text(table: Mapping[str, Any], name: str, where: str) -> str:
    value = table[name]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where} {name} must be a non-empty string, not {value!r}")
    return value


def _strings(table: Mapping[str, Any], name: str, where: str) -> tuple[str, ...]:
    """A list of strings: one string alone is refused, as it would be read letter by letter."""
    value = table.get(name, [])
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{where} {name} must be a list of strings, as [\"a\", \"b\"], not {value!r}")
    return tuple(value)


def _knowledge(entries: Any) -> tuple[Knowledge, ...]:
    """The ``[[knowledge]]`` tables, each with a ``path`` and only the keys :class:`Knowledge` has."""
    if not isinstance(entries, (list, tuple)) or not all(isinstance(k, Mapping) for k in entries):
        raise ValueError(f"[[knowledge]] must be a list of tables, each with a path, not {entries!r}")
    for k in entries:
        if "path" not in k:
            raise ValueError(f"[[knowledge]] needs a path in each entry: {dict(k)!r}")
        _known_keys(k, Knowledge, "[[knowledge]]")
        _text(k, "path", "[[knowledge]]")
        if "entrenched" in k:
            _flag(k, "entrenched", "[[knowledge]]")
    return tuple(Knowledge(**k) for k in entries)


def _table(data: Mapping[str, Any], name: str) -> dict[str, Any]:
    table = data.get(name) or {}
    if not isinstance(table, Mapping):
        raise ValueError(f"[{name}] must be a table, not {table!r}")
    return dict(table)


def find_profile(name_or_path: str) -> Path:
    """The profile file for a name (``<profiles_dir>/<name>.toml``) or an existing path."""
    candidate = Path(name_or_path).expanduser()
    if candidate.suffix == ".toml" and candidate.is_file():
        return candidate
    by_name = profiles_dir() / f"{name_or_path}.toml"
    if by_name.is_file():
        return by_name
    known = sorted(p.stem for p in profiles_dir().glob("*.toml")) if profiles_dir().is_dir() else []
    raise FileNotFoundError(
        f"no profile {name_or_path!r}: give a .toml path or put {name_or_path}.toml in "
        f"{profiles_dir()} (known: {', '.join(known) or 'none'})"
    )


def load_profile(name_or_path: str | Profile) -> Profile:
    """Load a profile by name or path (a :class:`Profile` is returned as is)."""
    if isinstance(name_or_path, Profile):
        return name_or_path
    path = find_profile(str(name_or_path))
    with path.open("rb") as f:
        data = tomllib.load(f)
    return Profile.from_dict(data, root=path.parent, source_file=path)
