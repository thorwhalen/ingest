# Laying out a knowledge base that can absorb

Ingest ties each new claim back to the profile's knowledge targets. That works only if those targets are shaped to take edits: one place per fact, a status on every fact, pages that cite facts instead of restating them, and a log. Use this layout when a project has no knowledge base yet, or when its notes have grown into pages that each restate the same facts (the usual sign: a correction has to be made in five files and one is missed).

It applies the research in [docs/research/absorb-research.md](../../../../../docs/research/absorb-research.md) (the LLM-wiki pattern of raw sources, an agent-maintained wiki and a schema file; claim-level extraction; supersede, never overwrite; entrenchment; lint) and the notes-and-claims practice it cites (one idea per note, stable ids, claims with status and evidence).

## Three layers, plus a schema file

| Layer | Holds | Rule |
|---|---|---|
| **Raw** (the profile's `[raw]` path) | Every message, document, transcript, verbatim, one folder per record, with `takeaways.md` beside it | Immutable. Only `ingest` writes it; a cleaned copy is recorded with `ingest edit` |
| **Registers** | `facts.md` (one line per fact), `questions.md` (one line per question asked to someone outside), `log.md` (one line per absorption or restructuring) | The single source of truth. Ingest's tie-back lands here first |
| **Derived pages** | Briefs, plans, syntheses, meeting packs, narrative notes | Written for a reader and a purpose. They cite fact ids (`[F08]`) and hold no fact that is not in the register |

A **schema file** at the root (`KB.md`, or a section of the project's `CLAUDE.md`) states the layout, the procedure and the statuses, so every agent adds information the same way. Keep it under a page.

Keep **generic research** (reusable, no names, no client figures) in its own folder, apart from what is specific to one client or person: the generic part may be published or reused; the specific part may not.

## The facts register

One table row per fact: `Id | Fact | Status | Source | Date`.

- **Ids** are stable and never reused: `F` for facts, `E` for estimates (our own reasoning), `S` for superseded lines (or keep the original id and change its status). Group rows under a few headings (the people, the product, the money, the team); do not encode hierarchy in the id.
- **Statuses**: `stated (who)`, `documented` (a document shows it), `public` (a listing or marketing claim: weaker), `estimate (from what)`, `research (report)`, `superseded by <ids> on <date> (why)`, `conflict` (two sources disagree; a question is open).
- **Source** points into the raw layer (record id and part) or to a report. A fact with no source is an estimate.
- **Never delete a row.** A superseded fact keeps its text, struck through, with what replaced it and why. "What did we believe on Tuesday, and why did we change our mind" must stay answerable.

## The question register

One row per question to someone outside: `Id | Question | Asked (date, channel) | To | Status | Answer (fact ids)`. Statuses: `drafted`, `asked`, `half answered`, `answered`, `to ask` (at a meeting). Before drafting a question, read this register and the facts: never ask again what is answered; ask only the unanswered half, and say what is already known. When the project uses `qna`, the register is qna's ledger instead.

## Absorbing into this layout

The verbs are ingest's (`new`, `confirms`, `refines`, `extends`, `contradicts`, `supersedes`, `noop`), applied to the facts register first:

1. `new`: a row. `confirms`: add the second source to the row. `refines`: narrow or qualify the row's text, keep the old wording in the history if it was used elsewhere. `extends`: a new row that cites the one it extends.
2. `supersedes` (we knew less before, or the world changed): mark the old row superseded and add the new one. Staleness is not a contradiction.
3. `contradicts` (two sources disagree now): mark both rows `conflict`, open a question, and tell the owner. Never pick a side silently.
4. **Then follow every changed fact downstream**: `rg` its old wording, numbers and paraphrases across the derived pages and fix each place, or give each its own proposal. This is the step that is most often skipped.
5. Close the answered questions; append one line to the log.

## Lint

Run `ingest lint <profile>` after each absorption and before any meeting or deliverable. The profile names the registers as `[[knowledge]]` targets of kind `facts` and `questions`, and the generic research folder as `research`. It looks for:

- `superseded`: the old wording of a superseded fact, still stated as current in a derived page;
- `estimate`: an estimate stated as a fact (no "estimate" or equivalent beside it);
- `answered`: a question in a derived page's "to ask" list that the register marks answered;
- `specific`: a fact of this project, or one of the profile's `[lint] private_terms`, in the generic research folder;
- `unregistered`: a cited id that no register has, or a figure that no fact row holds (add it, or cite the row);
- `unsourced`: a fact row with no source that is not marked an estimate;
- `behind`: registers with no change for a long time while the raw layer grew (then: `ingest pending`).

Every finding about a sentence carries `"candidate": true`, because code cannot tell what a sentence means: wording is matched by shared words, so some findings are wrong (`specific` most often), and a paraphrase that shares few words is missed (`rg` the old numbers and names too). Pages that cite ids get the surest check. **Read each candidate before acting on it:** `ingest lint <profile> --json > findings.json`, delete the wrong ones from `proposals`, remove `candidate` from the right ones, then `ingest gate findings.json <profile>`, which only tells the candidates left. Headings, code, block quotes and struck-out text are not read as claims.

A private term is certain, and is looked for in every text file of the `research` folder and in every file's name; only Markdown there is read for facts. A register with no `Source` column is noted once, not row by row.

## Converting an existing pile of notes

Do not rewrite everything at once. Create the schema file and the registers, fill the facts register from the newest, firmest sources (documents, then statements, then estimates), supersede the guesses the newer sources replaced, then run the lint and fix what it finds. Derived pages move to citing ids as they are next edited.
