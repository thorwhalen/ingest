# SPDX-License-Identifier: MIT
"""Guards that keep verbatim material out of places it must not reach.

Verbatim copies of other people's messages are private by default. Two rules, checked
every time something is filed, never left to prose:

- **A place that is not committed is ignored by git.** When a profile says ``commit =
  false``, the raw folder gets a ``.gitignore`` holding ``*``, so a ``git add -A`` in an
  enclosing work tree picks nothing up.
- **A place that is committed must be a private repository.** When ``commit = true``,
  the enclosing repository's visibility is checked (seam ``visibility=``, default: the
  ``gh`` CLI), and filing is refused unless it is ``PRIVATE``. It fails closed: no
  repository, no remote, no ``gh``, or any answer but ``PRIVATE`` refuses.

>>> gitignore_line("notes #1.md")
'/notes\\\\ \\\\#1.md'
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

__all__ = [
    "UnsafePlace",
    "check_commit_place",
    "gitignore_line",
    "github_visibility",
    "ignore_all",
    "ignores_all",
]


class UnsafePlace(RuntimeError):
    """Filing here could put verbatim material where it must not go."""


def gitignore_line(name: str) -> str:
    """A ``.gitignore`` line that matches exactly this file name in its folder (special characters escaped)."""
    return "/" + re.sub(r"([\\ #!*?\[\]])", r"\\\1", name)


#: Lines of a ``.gitignore`` that match every file below it.
_ALL = frozenset({"*", "/*", "**", "/**"})
_IGNORE_ALL = "# ingest: this place is not committed (profile [raw] commit = false)\n*\n"


def ignores_all(text: str) -> bool:
    """Whether a ``.gitignore`` with this text keeps every file below it out of git.

    It must hold a line that matches everything, with no exception (``!``) after it.

    >>> ignores_all(".DS_Store\\n*\\n"), ignores_all(".DS_Store\\n"), ignores_all("*\\n!notes.md\\n")
    (True, False, False)
    """
    # as git reads a line: one carriage return off its end, then the unescaped spaces (never tabs)
    lines = [_unspaced(line.removesuffix("\r")) for line in text.removeprefix("\ufeff").split("\n")]
    last = max((i for i, line in enumerate(lines) if line in _ALL), default=None)
    return last is not None and not any(line.startswith("!") for line in lines[last + 1 :])


def _unspaced(line: str) -> str:
    stripped = line.rstrip(" ")
    if stripped.endswith("\\") and len(stripped) < len(line):
        stripped += " "  # an escaped space stays
    return stripped


def ignore_all(folder: Path) -> Path:
    """Make ``folder``'s ``.gitignore`` keep every file below it out of git; its own lines stay, a ``*`` is added after them.

    Raises :class:`UnsafePlace` when the ``.gitignore`` is a link or not a file: git does not read a linked one.
    """
    path = Path(folder) / ".gitignore"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise UnsafePlace(f"{path} is a link or not a file, so git does not read it: make it a plain file")
    text = (
        path.read_bytes().decode("utf-8", errors="replace") if path.exists() else ""
    )  # as written: no newline translated
    if not ignores_all(text):
        with path.open("a", encoding="utf-8", newline="") as f:
            f.write(("" if not text or text.endswith("\n") else "\n") + _IGNORE_ALL)
    return path


def _git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True, timeout=30
    ).stdout.strip()


def github_visibility(path: Path) -> str:
    """The visibility (``PRIVATE``, ``INTERNAL``, ``PUBLIC``) of the GitHub repository holding ``path``.

    Raises :class:`UnsafePlace` when it cannot be established.
    """
    path = Path(path)
    probe = path if path.exists() else next((p for p in path.parents if p.exists()), path)
    try:
        url = _git(probe, "remote", "get-url", "origin")
    except (subprocess.SubprocessError, OSError) as e:
        raise UnsafePlace(f"{path} is not in a git repository with an origin remote") from e
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    if not match:
        raise UnsafePlace(f"the origin of {path} is not a GitHub repository, so its visibility is unknown")
    try:
        out = subprocess.run(
            ["gh", "repo", "view", match.group(1), "--json", "visibility", "--jq", ".visibility"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError) as e:
        raise UnsafePlace(f"could not ask GitHub for the visibility of {match.group(1)}") from e
    return out


def check_commit_place(path: Path, *, visibility: Callable[[Path], str] = github_visibility) -> str:
    """Refuse (``UnsafePlace``) unless ``path`` is in a private repository; return the visibility."""
    found = visibility(Path(path))
    if found != "PRIVATE":
        raise UnsafePlace(
            f"{path} is in a {found or 'unknown'} repository: verbatim material is committed only to a private one. "
            "Set commit = false in the profile, or move the raw path."
        )
    return found
