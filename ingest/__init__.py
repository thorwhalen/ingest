# SPDX-License-Identifier: MIT
"""ingest: absorb what arrives (a message, a thread, a meeting, a document) into a project's records and knowledge.

Two stages, as archives, data pipelines and LLM wikis all separate them:

1. **Accession** (automatic, idempotent, never waits on a person): the item is filed
   verbatim in the place the project's profile names, with a ``record.yaml`` holding its
   provenance and a sha256 per file, and the profile's ``INDEX.md`` is regenerated.
2. **Integration** (an agent, following the shipped ``ingest`` skill): takeaways from the
   fullest source, then a tie-back of each claim to the project's decisions, plans,
   knowledge base and skills, as typed proposals (new, confirms, refines, extends,
   contradicts, supersedes, noop). The **gate** then decides, per proposal, whether it is
   done now, told in the run's digest, or asked of the owner once, with a default.

Watching channels is correspond's (subscriptions and processing rules) and scheduling is
whenthen's; ``ingest watch-plan`` prints the commands that wire a profile to both.

>>> from ingest import Item, file_item
>>> store = {}
>>> file_item(Item(source="fake:demo#1", parts={"a.md": "hi"}, title="A", sent="2031-03-11T00:00:00Z"), store=store).id
'20310311__a'
"""

from ingest.gate import Decision, Proposal, decide
from ingest.items import Item, items_from_payload
from ingest.profile import Profile, load_profile
from ingest.record import file_item, iter_records, set_status, verify
from ingest.report import render_digest, render_index

__all__ = [
    "Decision",
    "Item",
    "Profile",
    "Proposal",
    "decide",
    "file_item",
    "items_from_payload",
    "iter_records",
    "load_profile",
    "render_digest",
    "render_index",
    "set_status",
    "verify",
]
