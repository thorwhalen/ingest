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

from ingest.gate import DEFAULT_POLICY
from ingest.intake import Limits, known_keys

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
        """The audience of a target path: that of the knowledge entry holding it (:meth:`knowledge_of`), else private."""
        k = self.knowledge_of(target)
        return k.audience if k else "private"

    def knowledge_of(self, target: str, *, follow_links: bool = True) -> Knowledge | None:
        """The knowledge entry that holds a target path, or None: of :meth:`places_of`, the one read most widely."""
        return max(self.places_of(target, follow_links=follow_links), key=_strictness, default=None)

    def places_of(self, target: str, *, follow_links: bool = True) -> tuple[Knowledge, ...]:
        """The knowledge entries that hold a target path, one for each way the path reaches a place.

        As spelt (``..`` resolved as text), the most specific entry holding it; with ``follow_links``
        (default) also the most specific holding the place the file system reaches (links followed,
        ``..`` as the disk takes it, and a name spelt in another case where the disk ignores case).
        A change there is seen from each of them, so the strictest of them decides who reads it.
        """

        def most_specific(found: list[tuple[Knowledge, Path]]) -> Knowledge | None:
            return max(found, key=lambda f: (len(f[1].parts), _strictness(f[0])), default=(None,))[0]

        spelt = Path(os.path.normpath(self.resolve(target)))
        places = [(k, Path(os.path.normpath(self.resolve(k.path)))) for k in self.knowledge]
        held = [most_specific([(k, kp) for k, kp in places if spelt == kp or kp in spelt.parents])]
        if follow_links:
            real = Path(os.path.realpath(self.resolve(target)))
            reached = [(k, Path(os.path.realpath(kp))) for k, kp in places]
            held.append(
                most_specific(
                    [
                        (k, kp)
                        for k, kp in reached
                        if real == kp or kp in real.parents or _same_place_holds(kp, real)
                    ]
                )
            )
        return tuple(dict.fromkeys(k for k in held if k is not None))

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, root: str | Path | None = None, source_file: Path | None = None
    ) -> Profile:
        """A profile from parsed TOML; ``root`` is used when the data has none."""
        known_keys(data, _TOP_LEVEL, "a profile")
        if "name" not in data:
            raise ValueError("a profile needs a name")
        name = _text(data, "name", "a profile")
        raw = _table(data, "raw")
        _known_keys(raw, RawPlace, "[raw]")
        if "path" not in raw:
            raise ValueError(f"profile {name!r}: [raw] path is required (where verbatim copies go)")
        _text(raw, "path", "[raw]")
        base = Path(root or ".").expanduser()
        root_path = Path(_text(data, "root", "a profile")).expanduser() if "root" in data else base
        if not root_path.is_absolute():
            root_path = base / root_path
        distil, people = _table(data, "distil"), _table(data, "people")
        known_keys(distil, ("path", "template"), "[distil]")
        known_keys(people, ("acquaint_project",), "[people]")
        return cls(
            name=name,
            root=root_path,
            raw=RawPlace(
                path=raw["path"],
                commit=_flag(raw, "commit", "[raw]"),
                never_commit=_strings(raw, "never_commit", "[raw]"),
                also_read_schemas=_strings(raw, "also_read_schemas", "[raw]"),
                retention=_text(raw, "retention", "[raw]", empty=True),
            ),
            distil_path=_text(distil, "path", "[distil]", empty=True),
            template=_text(distil, "template", "[distil]", empty=True),
            knowledge=_knowledge(data.get("knowledge", ())),
            acquaint_project=_text(people, "acquaint_project", "[people]", empty=True),
            gate=_gate(_table(data, "gate")),
            watch=_watch(_table(data, "watch")),
            lint=_table(data, "lint"),
            limits=Limits.from_dict(_table(data, "limits")),
            description=_text(data, "description", "a profile", empty=True),
            source_file=source_file,
        )


#: The keys of a profile itself; each table's own keys are checked where it is read.
_TOP_LEVEL = (
    "name",
    "root",
    "description",
    "raw",
    "distil",
    "knowledge",
    "people",
    "gate",
    "watch",
    "lint",
    "limits",
)


def _known_keys(table: Mapping[str, Any], cls: type, where: str) -> None:
    known_keys(table, [f.name for f in fields(cls)], where)


def _flag(table: Mapping[str, Any], name: str, where: str) -> bool:
    """A true-or-false setting: ``"false"`` or ``0`` is refused rather than read as true or false."""
    value = table.get(name, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where} {name} must be true or false, not {value!r}")
    return value


def _text(table: Mapping[str, Any], name: str, where: str, *, empty: bool = False) -> str:
    """A string setting (``empty``: optional, ``""`` when missing); another type is refused, not converted."""
    value = table.get(name, "") if empty else table[name]
    if not isinstance(value, str) or not (value.strip() or empty):
        raise ValueError(f"{where} {name} must be a {'' if empty else 'non-empty '}string, not {value!r}")
    return value


def _strings(table: Mapping[str, Any], name: str, where: str) -> tuple[str, ...]:
    """A list of strings: one string alone is refused, as it would be read letter by letter."""
    value = table.get(name, [])
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise ValueError(f'{where} {name} must be a list of strings, as ["a", "b"], not {value!r}')
    return tuple(value)


def _knowledge(entries: Any) -> tuple[Knowledge, ...]:
    """The ``[[knowledge]]`` tables, each with a ``path`` and only the keys :class:`Knowledge` has."""
    if not isinstance(entries, (list, tuple)) or not all(isinstance(k, Mapping) for k in entries):
        raise ValueError(f"[[knowledge]] must be a list of tables, each with a path, not {entries!r}")
    for k in entries:
        _known_keys(k, Knowledge, "[[knowledge]]")
        if "path" not in k:
            raise ValueError(f"[[knowledge]] needs a path in each entry: {dict(k)!r}")
        _text(k, "path", "[[knowledge]]")
        _text(k, "description", "[[knowledge]]", empty=True)
        if "entrenched" in k:
            _flag(k, "entrenched", "[[knowledge]]")
    return tuple(Knowledge(**k) for k in entries)


def _gate(table: dict[str, Any]) -> dict[str, Any]:
    """The ``[gate]`` table: only the keys of :data:`ingest.gate.DEFAULT_POLICY`, lists of strings and numbers."""
    known_keys(table, DEFAULT_POLICY, "[gate]")
    for name, default in DEFAULT_POLICY.items():
        if name not in table:
            continue
        if isinstance(default, list):
            _strings(table, name, "[gate]")
        elif isinstance(table[name], bool) or not isinstance(table[name], (int, float)):
            raise ValueError(f"[gate] {name} must be a number, not {table[name]!r}")
    return table


def _watch(table: dict[str, Any]) -> dict[str, Any]:
    """The ``[watch]`` table: open to the keys its readers take, with ``refs`` a list of strings."""
    if "refs" in table:
        _strings(table, "refs", "[watch]")
    return table


def _strictness(k: Knowledge) -> tuple[int, bool]:
    return AUDIENCES.index(k.audience), k.entrenched or k.kind in ("decision", "spec")


def _same_place_holds(place: Path, target: Path) -> bool:
    """Whether ``target`` or a folder above it that exists is ``place`` itself (another case of its name, say)."""
    if not place.exists():
        return False
    for folder in (target, *target.parents):
        if folder.exists():
            try:
                if os.path.samefile(folder, place):
                    return True
            except OSError:
                return False
    return False


def _table(data: Mapping[str, Any], name: str) -> dict[str, Any]:
    table = data.get(name, {})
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
