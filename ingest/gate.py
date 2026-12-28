# SPDX-License-Identifier: MIT
"""The gate: which proposals are done now, which are told in the digest, which wait for the owner.

The tie-back step (an agent) returns **proposals**: one per thing the new material changes
in what we hold. A proposal has a closed verb (:data:`VERBS`): ``new``, ``confirms``,
``refines`` (a nuance), ``extends`` (an enhancement), ``contradicts``, ``supersedes``
(staleness: the world changed), ``noop``; and it names its ``target`` (a file, an issue, a
skill), what it says now, what it should say, why, and the quote it rests on.

:func:`decide` gives each proposal one of three **modes**:

- ``act``: private, reversible, additive work. Do it, and list it in the digest.
- ``digest``: worth telling, not worth stopping for (an enhancement to a shared place
  already proposed, a skill proposal, a low-confidence contradiction). Told, not asked.
- ``ask``: consequential. Contradicts or supersedes something entrenched (a decision, an
  ADR, a standing instruction), changes anything a client, partner or the public reads,
  sends anything, deletes anything, or touches money or a commitment; or would integrate
  the same bytes a second time. Asked once, in one digest, with a recommendation and a
  default that applies when the ask expires.

Following the owner's standing rule (reversible and routine writes run without asking;
gates only on the irreversible, costly, outward-facing or secret-bearing) and Horvitz's
mixed-initiative rule (act, ask or do nothing by expected cost, and do the cheap
reversible part even when unsure). The defaults are data (:data:`DEFAULT_POLICY`); a
profile's ``[gate]`` table overrides any of them, and ``policy=`` replaces the whole rule.

To keep it quiet: asks are capped per run (``max_asks``; the rest are demoted to the
digest, lowest priority first), an ask already open (same ``key``) is not asked again,
and an ask unanswered after ``ask_expiry_days`` resolves to its default.

>>> p = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="x",
...              target_kind="decision", entrenched=True, confidence=0.8)
>>> decide([p])[0].mode
'ask'
>>> decide([Proposal(verb="extends", target="notes/glossary.md", summary="add a term")])[0].mode
'act'
>>> decide([p], asked={p.key: {"state": "answered", "answer": "yes"}})[0].notes
("settled: the owner answered 'yes'",)
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Any

__all__ = [
    "DEFAULT_POLICY",
    "MODES",
    "VERBS",
    "WEIGHTS",
    "Decision",
    "Proposal",
    "decide",
    "default_rule",
    "said_yes_or_no",
]

VERBS = ("new", "confirms", "refines", "extends", "contradicts", "supersedes", "noop")
MODES = ("act", "digest", "ask")
WEIGHTS = ("low", "medium", "high")
_WEIGHT_RANK = {w: i for i, w in enumerate(WEIGHTS)}

#: "no, thanks" and "**No**." are a no; "no problem, go ahead" and "No. 2 is new" are not.
_YES_OR_NO = re.compile(
    r"\W*(yes|y|no|n)(?=[*_\x22')\u201d\u2019\u00bb]*"
    r"(?:\s*[,;:!(\u2026]|\s*\.(?!\w|\s*\d)|\s+[-\u2013\u2014]|\s*[\u2013\u2014]|\s*$))",
    re.I,
)


def said_yes_or_no(reply: Any) -> str | None:
    """``"yes"`` or ``"no"`` when a reply opens with one of them alone (before a comma, a stop or a dash), else ``None``.

    >>> said_yes_or_no("No, keep it"), said_yes_or_no("no problem, go ahead")
    ('no', None)
    """
    said = _YES_OR_NO.match("" if reply is None else str(reply))
    return None if said is None else ("yes" if said[1].lower().startswith("y") else "no")


def said_only_yes(reply: Any) -> bool:
    """Whether a reply is a yes and nothing more (punctuation aside): ``"Yes."`` is, ``"yes, but only the title"`` is not.

    >>> said_only_yes("**Yes**!"), said_only_yes("yes, only the date")
    (True, False)
    """
    return said_yes_or_no(reply) == "yes" and not re.sub(r"(?i)\byes\b|\by\b|\W|_", "", str(reply))


def _settled(p: Proposal, earlier: Mapping[str, Any]) -> tuple[str, tuple[str, ...]]:
    """How an earlier ask under the same key settles a proposal: the mode it may reach at most, and why."""
    state = earlier.get("state", "open")
    if state == "open":
        return "digest", (f"asked on {str(earlier.get('asked_at', ''))[:10]}: still open",)
    if state != "answered":
        return "digest", (f"settled: the ask expired into its default ({earlier.get('resolved_to', '')})",)
    said = earlier.get("answer", "")
    if said_only_yes(said):
        # a yes about a duplicate was acted on when it was given, and one never makes more of a candidate
        return ("digest" if p.duplicate or p.candidate else "act"), (f"settled: the owner answered {said!r}",)
    said_as = said_yes_or_no(said)
    if said_as == "yes":
        return "digest", (
            f"settled: the owner answered {said!r}: a yes with more to it, apply only what it allows",
        )
    if said_as == "no":
        return "digest", (f"settled: the owner answered {said!r}: not to apply",)
    return "digest", (
        f"the owner answered {said!r}, not read as a yes or a no: answer again with yes alone to have it done",
    )


#: The default policy; a profile's ``[gate]`` table overrides any key.
DEFAULT_POLICY: Mapping[str, Any] = {
    # below this confidence a contradiction is a candidate: told, not asked
    "ask_confidence": 0.5,
    # at most this many asks per run; the rest are demoted to the digest
    "max_asks": 5,
    # an unanswered ask resolves to its default after this many days
    "ask_expiry_days": 7,
    # target kinds whose content only the owner changes when contradicted
    "entrenched_kinds": ["decision", "spec"],
    # target kinds for which a proposal is always told rather than done
    "digest_kinds": ["skill"],
    # audiences whose places are never written without the owner's yes
    "ask_audiences": ["shared", "public"],
}


@dataclass(frozen=True)
class Proposal:
    """One change the new material suggests to what we hold."""

    verb: str
    target: str
    summary: str
    target_kind: str = "notes"
    current: str = ""
    proposed: str = ""
    why: str = ""
    evidence: tuple[str, ...] = ()
    confidence: float = 1.0
    weight: str = "medium"
    audience: str = "private"
    entrenched: bool = False
    sends: bool = False
    deletes: bool = False
    money: bool = False
    duplicate: bool = False  # the same bytes came again: integrated a second time only on a yes
    candidate: bool = False  # code matched it and nobody has read it yet: told, never applied or asked
    default: str = "leave as a proposal"
    place: str = ""
    may_be_shown_to: str = ""
    sent: str = ""  # the date of the item that raised it, when a yes depends on it
    key: str = ""

    def __post_init__(self):
        if self.verb not in VERBS:
            raise ValueError(f"verb must be one of {VERBS}, not {self.verb!r}")
        if self.weight not in WEIGHTS:
            raise ValueError(f"weight must be one of {WEIGHTS}, not {self.weight!r}")
        if not 0 <= float(self.confidence) <= 1:
            raise ValueError(f"confidence must be in [0, 1], not {self.confidence!r}")
        object.__setattr__(self, "evidence", tuple(self.evidence))
        if not self.key:
            # what changes, not how the agent worded it: the same change is the same ask
            basis = f"{self.verb}|{self.target}|{self.proposed or self.place or self.summary}".encode("utf-8")
            object.__setattr__(self, "key", hashlib.sha256(basis).hexdigest()[:16])

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Proposal:
        """A proposal from JSON, ignoring keys it does not know (so findings may carry more)."""
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in data.items() if k in known})

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready."""
        data = asdict(self)
        data["evidence"] = list(self.evidence)
        return data


@dataclass(frozen=True)
class Decision:
    """A proposal with its mode and the reason for it."""

    proposal: Proposal
    mode: str
    reason: str
    priority: float = 0.0
    notes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready."""
        return {
            "mode": self.mode,
            "reason": self.reason,
            "priority": round(self.priority, 3),
            "notes": list(self.notes),
            **self.proposal.to_dict(),
        }


def default_rule(p: Proposal, policy: Mapping[str, Any]) -> tuple[str, str]:
    """The default classification of one proposal: ``(mode, reason)``. Ordered: the first rule that fires wins."""
    if p.sends:
        return "ask", "it sends something: ingest never sends on its own"
    if p.deletes:
        return "ask", "it deletes something"
    if p.money:
        return "ask", "it touches money or a commitment"
    if p.duplicate:
        return "ask", "it is byte-identical to material already received"
    if p.candidate:
        return "digest", "a candidate nobody has read yet: told, nothing changed"
    if p.audience in policy["ask_audiences"]:
        # never written without the owner's yes: a confirmation there is told, not recorded in place
        if p.verb in ("noop", "confirms"):
            return "digest", f"it confirms what a {p.audience} place says: told, nothing written there"
        return "ask", f"it changes a place a {p.audience} audience reads"
    entrenched = p.entrenched or p.target_kind in policy["entrenched_kinds"]
    if p.verb in ("contradicts", "supersedes"):
        if p.confidence < policy["ask_confidence"]:
            return "digest", "a candidate contradiction, below the confidence to ask"
        if entrenched:
            return "ask", f"it {p.verb} an entrenched {p.target_kind}"
        return "act", f"it {p.verb} a working note: updated with a dated note, the old text kept"
    if p.verb == "refines" and entrenched:
        return "digest", f"a nuance to an entrenched {p.target_kind}: told, the text unchanged"
    if p.target_kind in policy["digest_kinds"]:
        return "digest", f"a {p.target_kind} proposal: told, not applied"
    if p.verb in ("noop", "confirms"):
        return "act", "nothing to change: recorded as evidence"
    return "act", "private, reversible and additive"


def _priority(p: Proposal) -> float:
    verb_rank = {"contradicts": 3, "supersedes": 2.5, "new": 1.5, "refines": 1, "extends": 1}.get(p.verb, 0)
    return (1 + _WEIGHT_RANK[p.weight]) * (1 + verb_rank) * float(p.confidence)


def decide(
    proposals: Iterable[Proposal | Mapping[str, Any]],
    *,
    overrides: Mapping[str, Any] | None = None,
    asked: Mapping[str, Mapping[str, Any]] | None = None,
    policy: Callable[[Proposal, Mapping[str, Any]], tuple[str, str]] | None = None,
    complete: Callable[[Proposal], Proposal] | None = None,
) -> list[Decision]:
    """Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.

    ``overrides`` is a profile's ``[gate]`` table. ``asked`` maps the keys of earlier asks to
    their ledger entries: an open one is not asked again, an answered or expired one is
    settled (its answer or default stands) and is never reopened. Only a yes and nothing more
    lets such a change be done (``act``); an open ask, a no, a yes with conditions or any other
    answer keeps it from being done (``digest``, with the answer), whatever the rule says now;
    so does an expired ask, whatever its default said, until the owner answers it with a yes. ``complete`` fills what
    the profile knows about a proposal's target (its kind, audience, entrenchment) before
    the rule runs, so the agent never has to repeat it. ``policy`` replaces :func:`default_rule`.
    """
    settings = {**DEFAULT_POLICY, **(overrides or {})}
    rule = policy or default_rule
    asked = asked or {}
    decisions = []
    for raw in proposals:
        p = raw if isinstance(raw, Proposal) else Proposal.from_dict(raw)
        if complete:
            p = complete(p)
        mode, reason = rule(p, settings)
        notes: tuple[str, ...] = ()
        earlier = asked.get(p.key)
        if earlier:
            # the earlier ask settles the change whatever its verb or target says now: a yes lets an ask be
            # done, and anything else keeps what the rule would do from being done
            most, notes = _settled(p, earlier)
            if mode == "ask" or (mode == "act" and most == "digest"):
                mode = most
        decisions.append(Decision(p, mode, reason, _priority(p), notes))
    asks = sorted((d for d in decisions if d.mode == "ask"), key=lambda d: -d.priority)
    demoted = {id(d) for d in asks[int(settings["max_asks"]) :]}
    out = []
    for d in decisions:
        if id(d) in demoted:
            d = replace(
                d, mode="digest", notes=(*d.notes, f"over the cap of {settings['max_asks']} asks per run")
            )
        out.append(d)
    return sorted(out, key=lambda d: (MODES.index(d.mode) * -1, -d.priority))
