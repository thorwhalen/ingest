# ingest

Absorb what arrives into a project’s records and knowledge. A message, a thread, a meeting’s notes or a dropped document is filed verbatim with its provenance, distilled, tied back to the project’s decisions, plans and knowledge base, and only the consequential questions reach you, once, in one digest.

```bash
pip install ingest
ingest file ./call-notes/ myproject --kind meeting --title "Weekly call" --sent 2026-12-08
ingest pending myproject          # what has been filed but not yet integrated
```

## The two stages

Archives, data pipelines and LLM wikis all separate the same two stages, and so does `ingest`:

1. **Accession** (automatic, idempotent, never waits on a person). The item is filed in the place its project’s *profile* names, one folder per record (`<YYYYMMDD>__<slug>/`). The folder holds the parts exactly as they came and a `record.yaml`: where the item came from, when, a sha256 for every file, every edit made to the copy, and how far it has been integrated (`none`, `partial`, `integrated`, plus what is still outstanding). Filing the same item twice changes nothing. A changed item, such as an edited message or a fuller transcript, becomes a new record that `supersedes` the old one. The same bytes sent again from elsewhere are not filed or integrated a second time: the record notes that they came again, and you are asked whether to integrate them again (by default, no). A source that goes back to what it said before has the earlier record put back to integrate, when the item is dated later than what the source said last; an older date changes nothing, and when the dates cannot tell you are asked once (by default, no). `INDEX.md`, the guide to the raw material, is regenerated each time.
2. **Integration** (an agent, following the shipped `ingest` skill). The agent writes takeaways from the fullest source, then ties each claim back to what the project already holds. Every tie-back is a typed *proposal*: `new`, `confirms`, `refines`, `extends`, `contradicts`, `supersedes` or `noop`. The **gate** decides, for each proposal, whether it is:
   - done now (`act`: private, reversible, additive);
   - told in the run’s digest (`digest`);
   - asked of you once, with a recommendation and a default that applies if the ask expires (`ask`: it contradicts a decision, changes something others read, sends, deletes, touches money, or would integrate the same material twice).

## A profile per project

A profile is a small TOML file kept with the project’s private material, never in this package. It says where verbatim copies go, whether that place is a private repository (and which files must stay out of git even so), what to tie back to and how firm each target is, who reads each place, the gate’s overrides, and which channels to watch:

```toml
name = "myproject"
root = "~/work/myproject-hub"

[raw]
path = "docs/priv/comms"
commit = true
never_commit = ["transcript*"]

[[knowledge]]
path = "docs/decisions"
kind = "decision"
entrenched = true

[[knowledge]]
path = "../shared-kb"
kind = "kb"
audience = "shared"      # never changed without your yes

[watch]
refs = ["github:example/demo", "email:?folder=Clients"]
every = "2h"
integrate_every = "1d"
```

Profiles are found by name in `~/.config/ingest/profiles/` (or `$INGEST_PROFILES`), or given as a path.

## Watching channels

Reading channels is [correspond](https://github.com/addaix/correspond)’s job and scheduling is [whenthen](https://github.com/addaix/whenthen)’s. `ingest watch-plan myproject` prints the commands that connect a profile to both, and runs none of them:

- a correspond subscription for each watched reference;
- a processing rule whose command is `ingest take myproject`, which files each new message;
- a whenthen job that syncs the channels;
- optionally, a whenthen agent job that integrates what is pending.

## Commands

`ingest --help` lists them all, and `ingest <command> --help` explains each one. The ones you use most:

```bash
ingest show myproject                                   # the profile as ingest reads it
ingest file ./notes/ myproject --kind meeting --sent 2031-03-04 --source <permalink>
correspond read <ref> --since 7d --json | ingest take myproject --one --title "The supplier thread"
ingest pending myproject                                # filed, not yet integrated
ingest gate findings.json myproject --record <id>       # act / digest / ask, and the run's digest
ingest lint myproject                                   # stale, unsourced and misplaced claims in the knowledge base
ingest status <id> integrated myproject --into docs/notes/x.md --outstanding "..."
ingest usage myproject --since 2031-03-01               # what came in, and from whom
ingest watch-plan myproject                             # the correspond and whenthen wiring, printed
```

`--json` on any command prints the full result.

## Design

- **Verbatim material stays private.** A raw place that is not committed gets a `.gitignore` holding `*`. One that is committed must be in a private repository: `ingest` checks with `gh` before filing and refuses otherwise. Parts matched by `never_commit` are kept out of git with their record, and so are their words: the record’s id and title are then neutral.
- **Records hold other people’s words.** They are personal data: keep them where the project’s own rules allow, set a `retention` class in the profile, and pseudonymise before filing where the project requires it (correspond’s `deidentify=` does so at sync time).
- **Records are never rewritten.** Only the integration status, the edit trail, the history, the notes of what came again (`received_again`, `returned`, `last_said`, `repeated`) and a `superseded_by` link change. Records of an older schema can share the index (`[raw] also_read_schemas`).
- **The profile knows who reads what.** Before the gate decides, each proposal’s target is looked up in the profile, and the stricter of the agent’s claim and the profile’s wins. A shared knowledge base is never edited without your yes, even if the agent forgot to say so.
- **Two runs at once, or one that is cut short, lose nothing.** Runs over one raw place wait for each other (a lock in the state folder, so on one machine), a record never takes a folder that is there already, and a run that stopped halfway is finished by filing the item again.
- **A cap and a log where items come in.** `[limits] item_bytes` in the profile makes `ingest file` and `ingest take` refuse an item that is too big before anything of it is filed; without it there is no cap. `person_items_per_day` and `person_bytes_per_day` cap what one person (`--who`) may send on a day, `items_per_day` and `bytes_per_day` what may come in altogether; what is filed already never counts, and an item that another day would take makes the command fail, so that it is sent again. What they receive, find to be a duplicate, refuse or fail to file, and what is integrated, is a line each in an append-only log in the state folder: who sent it in (`--who`), its authors, where from, its size and its record. The content is never in it, but a record’s id and a file’s name can hold words of a title, so it is as private as the index. `ingest usage` counts it and names what was refused, until it comes in or `--dismiss` settles it; an item refused each time it is sent counts once. A copy of what is filed already is never refused by `ingest take`, however big.
- **People are not this package’s business.** Authors are platform handles; a person is resolved by [acquaint](https://github.com/addaix/acquaint).
- **Seams:** `store=` (where records live: a folder by default, a `dict` in tests) and `asks=` (the asks ledger: a JSON file under `~/.local/share/ingest/<profile>/`).
- The research behind the design (records management, OAIS, belief revision, GTD, mixed-initiative interaction, alert fatigue) is in [docs/research/absorb-research.md](docs/research/absorb-research.md), and the decisions in [docs/design.md](docs/design.md).
