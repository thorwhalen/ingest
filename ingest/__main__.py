# PYTHON_ARGCOMPLETE_OK
# SPDX-License-Identifier: MIT
"""``ingest`` on the command line: ``cw`` over :data:`ingest.tools.TOOLS`.

``--json`` anywhere prints the tool's result as JSON instead of text. A result with
``ok: false`` exits with status 1. ``take``'s payload ``-`` (the default) reads stdin, which is
how a correspond processing rule's ``command`` hands its work items over.
"""

import dataclasses
import json
import sys

import cw

from ingest import tools

_PROFILE = {"help": "a profile name (from ~/.config/ingest/profiles) or a path to its .toml"}

HELP = {
    "file": {
        "path": {"help": "a file, or a folder whose files make one record"},
        "profile": _PROFILE,
        "kind": {"help": "message, thread, email, meeting, document, issue or other"},
    },
    "take": {"profile": _PROFILE, "payload": {"help": "the JSON payload; - (or nothing) reads stdin"}},
    "uploads": {"profile": _PROFILE},
    "take-uploads": {"profile": _PROFILE},
    "show": {"profile": _PROFILE},
    "index": {"profile": _PROFILE},
    "pending": {"profile": _PROFILE},
    "status": {"profile": _PROFILE, "state": {"help": "none, partial or integrated"}},
    "usage": {"profile": _PROFILE},
    "verify": {"profile": _PROFILE},
    "lint": {"profile": _PROFILE},
    "gate": {"findings": {"help": "a JSON file of proposals"}, "profile": _PROFILE},
    "asks": {"profile": _PROFILE},
    "answer": {"profile": _PROFILE},
    "watch-plan": {"profile": _PROFILE},
}


def _egress(as_json: bool):
    def egress(result, *, out, err):
        code = 0 if not isinstance(result, dict) or result.get("ok", True) else 1
        if as_json:
            print(json.dumps(result, indent=2, ensure_ascii=False, default=str), file=out)
            return code
        stream = out if code == 0 else err
        print(result.get("summary", ""), file=stream)
        if result.get("text"):
            print(result["text"], file=out)
        return code

    return egress


def main(argv=None):
    """Run the CLI."""
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    if argv[:1] == ["take"] and "--payload" not in argv and not any(a.startswith("--payload=") for a in argv):
        argv += [
            "--payload",
            "-",
        ]  # `ingest take <profile>`: the payload comes on stdin (a correspond rule's command)
    commands = {tool.__name__.replace("_", "-"): tool for tool in tools.TOOLS}
    config = {
        command: {param: dict(spec) for param, spec in params.items()} for command, params in HELP.items()
    }
    config["take"]["payload"]["codec"] = lambda text: sys.stdin.read() if text == "-" else text
    raise SystemExit(
        cw.dispatch(
            commands,
            [a for a in argv if a != "--json"],
            prog="ingest",
            convention=dataclasses.replace(cw.MODERN, default_in_help=False),
            egress=_egress(as_json),
            config=config,
        )
    )


if __name__ == "__main__":
    main()
