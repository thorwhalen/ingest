# The ingest profile

One TOML file per project or person: `~/.config/ingest/profiles/<name>.toml`, or a path. Relative paths resolve against `root`, which defaults to the profile file's own folder.

```toml
name = "example"                      # also the correspond context of its subscriptions
description = "Example client engagement"
root = "~/work/example-hub"

[raw]                                 # where the verbatim copies go: one folder per record
path = "docs/priv/comms"
commit = true                         # a private git repository: commit the records
never_commit = ["transcript*"]        # kept out of git even so (.gitignore per record)

[distil]                              # optional: where takeaways go, if not beside the raw copy
path = ""
template = ""                         # a template the agent follows (e.g. a conversations TEMPLATE.md)

# What to tie back to, firmest first.
# kind: decision | spec | facts | questions | kb | plan | focus | research | skill | notes
# (facts: the facts register; research: generic, with nothing about this project; see knowledge-base.md)
# audience: private | shared | public. entrenched: only a proposal to the owner may change it.
[[knowledge]]
path = "docs/decisions"
kind = "decision"
entrenched = true

[[knowledge]]
path = "docs/focus.md"
kind = "focus"

[[knowledge]]
path = "docs/open-questions.md"
kind = "questions"

[[knowledge]]
path = "~/work/shared-kb/docs"
kind = "kb"
audience = "shared"                   # the client reads it: always ask

[people]
acquaint_project = "example"          # `acquaint brief <person> --project example`

[gate]                                # overrides of ingest.gate.DEFAULT_POLICY
max_asks = 5
ask_expiry_days = 7
ask_confidence = 0.5
entrenched_kinds = ["decision", "spec"]
digest_kinds = ["skill"]
ask_audiences = ["shared", "public"]

[limits]                              # caps; without them, none
item_bytes = 25_000_000               # one item, all its files together (a message counts about twice its text); more is refused
person_items_per_day = 20             # new records of one person (`--who`) on one day, in UTC; what names nobody is not counted here
person_bytes_per_day = 50_000_000
items_per_day = 200                   # the same for everything that comes in, whoever sent it
bytes_per_day = 500_000_000

# `--who` is compared as it is given (`Ada` and `ada` are two), so an app passes its own id of the person.
# A correspond rule passes none unless its command does: only the totals hold for it, and one sender can use up a day.
# The count is of this profile's log: two profiles over one folder each have their own.

[lint]                                # overrides of ingest.lint.DEFAULT_SETTINGS (`ingest lint example`)
private_terms = ["Example Client"]    # names that must never appear in a kind = "research" target (each form on its own)
min_overlap = 0.6                     # share of a row's words a sentence must hold to count as stating it
stale_days = 14                       # how much newer the waiting material may be than the facts register

[watch]                               # `ingest watch-plan example` prints the wiring
refs = ["github:example/demo", "email:?folder=Clients"]
every = "2h"                          # correspond sync
integrate_every = "1d"                # optional whenthen agent job running the ingest skill
machine = "mac"
```

## How to write one for a project

1. Read the project's routing document: its `CLAUDE.md`, the hub's notes, the entry-point document. It names where meeting notes, messages and decisions already go. Use those places, not new ones.
2. Find where the raw material already goes. If there is no place for it, propose one in the project's private repository, or in a store outside git when the material may not be committed. Ask the owner before creating a new top-level folder in a repository others read.
3. List the knowledge targets firmest first: decisions and ADRs, then the specification, the knowledge base, plans, the focus document, the question register, the skills.
4. Mark every place a client, partner or the public reads as `shared` or `public`.
5. Keep the profile private: it names private paths.
