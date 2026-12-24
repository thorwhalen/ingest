Seams: (1) `store=` where records live = a folder (dol `Files`) at the profile's raw path, a `dict` in tests · (2) `asks=` the asks ledger = a JSON file under `~/.local/share/ingest/<profile>/` (`$INGEST_DATA_DIR`). Beside it, `events.jsonl`: the log of what came in (not a seam: `tools` always writes that file). · (3) `queue=` where uploads wait = a folder there too, a `dict` in tests.
Surfaces for v0.1: CLI (`ingest`, cw over `ingest.tools.TOOLS`) + the shipped `ingest` skill (the agent half). The upload route (`ingest.web`, extra `web`) is the one piece of HTTP. MCP/HTTP for the tools asked, not built: the tools take flat arguments and print nothing, so neither would change the core.
NOT seams: the record schema (`ingest.record/1`), the proposal verbs and the modes, the profile format, the digest and index layout, the CLI rendering, where profiles are found.

# ingest: dev map

The deterministic half of absorbing what arrives: accession (verbatim filing with provenance and fixity), the generated index, the gate (act / digest / ask) and its asks ledger, the digest, the watch plan. The agent half (takeaways, tie-back) is the shipped skill `ingest/data/skills/ingest/SKILL.md`, linked from `.claude/skills/ingest`.

One-command test (the definition of v0.1, offline):

```bash
python -m pytest -q   # take/file idempotent, supersedes, never-commit, private-place guard, fixity, status, gate (profile completion, caps, settled asks), other schemas, threads, watch plan, CLI over stdin
```

## Modules

| Module | Holds |
|---|---|
| `intake.py` | where `file` and `take` let an item in: `Limits` (a profile's caps), `DayCount` (what a day still takes, counted from the log), the append-only event log (`JsonLines`), `usage` |
| `items.py` | `Item` (one incoming object, parts verbatim); from a correspond work item, a message, a path; `one_item` for a thread |
| `profile.py` | `Profile` from TOML: raw place, knowledge targets with audience and entrenchment, gate overrides, watch refs |
| `record.py` | `file_item` (idempotent accession, `record.yaml`, sha256, supersession, one copy of the same bytes per place), `set_status`, `reopen`, `add_edit`, `verify`, `iter_records` (plus the profile's `also_read_schemas`) |
| `guard.py` | the private-place check (fails closed) and `.gitignore` lines |
| `gate.py` | `Proposal` (closed verbs), `decide` (modes, cap, dedupe, priority), `DEFAULT_POLICY` |
| `kb.py` | reads a knowledge base (pure): register tables and qna records to `Row`s, pages to `Sentence`s with their line, headings and cited ids |
| `lint.py` | judges it (pure): each `check_*` returns `Finding`s (a check name and a `Proposal`); one about a sentence is a `candidate`, which the gate only tells |
| `state.py` | the asks ledger: open, answer, expire into the default |
| `report.py` | `render_index`, `render_digest`, `pending` |
| `uploads.py` | what an app's users send: checked, stored once, waiting in a queue; `Item` of an upload. No HTTP |
| `web.py` | the route over it, for an app to mount with its own sign-in check (`who=`). Only this module imports starlette |
| `tools.py` | the SSOT of operations for every surface |

## Rules for working in this repo

- **Public repository: mechanism only.** No project, client, person or private path in code, tests, docs, issues or commits. Examples are invented and unrelated to any real material (a bakery, `example/demo`, `ada`).
- Profiles name private places: they live in `~/.config/ingest/profiles/` or a project's private hub, never here.
- People are acquaint's; channels are correspond's; schedules are whenthen's. Add none of those here.
- Records are never rewritten after filing except their integration status, edits list, history, `received_again`, `returned`, `repeated`, `last_said` and `superseded_by`.
- Known limits (issues to file when they bite): runs on one machine wait for each other (`one_at_a_time`), runs on two that share a folder do not; listing records walks the whole raw tree; attachments are filed as correspond's references, not bytes.

## Where it came from

The design record is `docs/design.md`; the research is `docs/research/absorb-research.md`.
