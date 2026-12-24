# ingest: design (v0.1)

status: accepted for v0.1 · 2026-12-14

## The need

One tool to absorb anything that arrives for a project or a person: a conversation, a message, an email, a chat thread, a Drive folder with something new, a GitHub issue or discussion, a document dropped somewhere. It has five behaviours:

1. file a verbatim copy in the right place;
2. extract the key takeaways and index them (a synopsis and a guide to the raw material);
3. tie them back to decisions, plans, skills and the knowledge base, flagging contradictions, nuances and enhancements, and proposing new skills where warranted;
4. absorb automatically by default, checking with the owner first on consequential items, without becoming noisy or piling up open loops;
5. watch a project's or person's channels on a schedule.

## What already existed, and what this adds

The fleet already had most of the parts, each in its own package:

- reading every channel, keeping local copies, and processing rules that hand new messages to a command (correspond);
- people, digests of conversations and asks (acquaint);
- scheduling, including headless agent jobs (whenthen);
- open loops and the owner's pile (openloops);
- a method for checking a new source against what we hold: claims, routed to checkers, each returning findings.

What no package owned was the **per-project accession**: where the raw copy of a project's material goes, its provenance and fixity, an honest integration status, a generated index. Nor did any package own a **gate** that decides what is done, told or asked. Those two parts are this package. The judgment steps stay with an agent, following the shipped skill.

## Decisions

- **Two stages, named apart.** Accession is automatic, idempotent and never waits on a person. Integration is where judgment, cost and questions live. This is OAIS's SIP-to-AIP step, the archivist's accession before description, and the raw layer before any cleaning (research §1, §6, §7).
- **The raw copy is immutable and content-addressed.** Each record has a sha256 per file, a key of source plus content, a new record that `supersedes` the old when the content changes, and a `verify` command. Edits to a copy are recorded, never made silently (research §6).
- **The same bytes are filed once per place, and integrated again only on a yes.** An item whose every file one record already holds (by sha256, whatever its name or source) adds a line to that record's `received_again` and creates nothing. If that record is still to be integrated, nothing more is needed (and it stays so, even if its own source changes in the meantime; one that its source had superseded before anybody integrated it goes back to waiting). If it was integrated, the gate asks, with "do not integrate it again" as the default. The reply "yes" puts the record back among those to integrate (`ingest answer` does it), and "no" stands for later copies too; either may be followed by a comma and more words, and any other reply is refused and leaves the ask open. The stored bytes are hashed again first, so a damaged or missing copy never stops a good one from being filed. Three things are not duplicates: a message with the same words as another (its own id is part of it), a folder with one new file, and a known source that now says what another one says. The same file name filed again by hand is a retry, and changes nothing.
- **An older version that comes late does not take over.** A changed item replaces what its source said before, unless it is dated before something that source had said: then it is filed as superseded from the start (`older_than` names the record that stands). When the dates cannot tell, the last to come stands, and what a cap of the day kept out counts from when it first came. So a wrong date far ahead makes every later version an older one: the result of filing says so (`older version`), and nothing else does.
- **A source may go back to what it said before.** Its content then matches a record that another one of the same source replaced, exactly as when a rule runs again on an old payload, which must change nothing. Only the item's own dates (`sent`, the edit time of a message, the last message of a thread) can tell the two apart, compared with those of the last time the source said anything (`last_said`, or the record's own dates; when it gave none, the moment it arrived, which only a later date can beat). Later: the earlier record goes back to waiting, with a line in its `returned` and in its history, and the other one is superseded. Earlier: nothing changes. Equal, overlapping (a day against an hour of that day, a time with no zone against one that has it) or missing: one question, with "the later record stands" as the default; a yes acts only while the source still stands where it stood when the question was asked. Which record a source said last is derived from the `supersedes`, `returned` and `older_than` links, never from `superseded_by`, which is about integration and is cleared when another source sent the same bytes. Known limit: a thread that lost its last message at the source looks like an old, shorter copy, and does not take over; nor does a changed message that comes without the time of its edit.
- **Tie-back by a closed set of verbs:** `new`, `confirms`, `refines`, `extends`, `contradicts`, `supersedes`, `noop`. A flagged contradiction is a candidate, not a verdict, and is classified (staleness, scope, real disagreement) before anyone acts on it (research §2).
- **Entrenchment decides who may change a target.** Decisions and specifications yield only through a proposal to the owner. Working notes are updated with a dated note (belief revision, research §2).
- **The gate is policy as data:** `act`, `digest` or `ask`, with the owner's standing rule as the default. Reversible, private, additive work runs. The irreversible, outward-facing, costly or entrenched is asked. Asks are capped per run, never repeated, and expire into a stated default, so open loops cannot pile up (mixed-initiative interaction, alert fatigue, GTD clarify: research §3, §8).
- **One digest per run.** Asks reach the owner as one entry, not one ping per item.
- **Not a channel layer, not a people store, not a scheduler.** Watching is a correspond subscription plus a rule whose command is `ingest take`, and whenthen runs the sync and the integration agent. `ingest watch-plan` prints that wiring.

- **The upload route lives here, and the app mounts it** (2026-12-24). An app's users send files to a route of the app; what is shared by every such app (the checks, the caps, storing once, waiting) is in `ingest.uploads`, and `ingest.web` puts HTTP on it as an optional extra. A package of its own would have held little but that, since the caps, the day's count and the filing are here already. A service of its own would have needed a sign-in of its own; a route in the app uses the one the app has, which is why `who=` has no default.
- **An upload waits; it is not filed by the request.** Filing reads the whole raw place and may ask GitHub about it, and what a stranger sends should reach a project's records when somebody decides so. The queue is a seam, so the app and the job can be on two machines. The caps of a day hold when a file is sent, and are not applied a second time when several days are filed at once. An upload waits as long as its content is in the queue, so the job has one thing to do there, which may be done twice; and no request lists the queue: each reads its person's list and the count of the day.
- **The bytes are kept as they came.** Nothing is stripped from an image: a record is verbatim. An app that wants the place and time out of a photo removes them before it sends it.

## Seams

| # | Seam | v0.1 default | Replacement |
|---|---|---|---|
| 1 | `store=` (records) | a folder at the profile's raw path (dol `Files`); a `dict` in tests | another `MutableMapping` (e.g. object storage) once a project needs it |
| 2 | `asks=` (the asks ledger) | a JSON file under the data root | a shared asks register that carries a default and an expiry, once one exists |
| 3 | `queue=` (uploads that wait) | a folder in the profile's state folder; a `dict` in tests | another `MutableMapping` (e.g. object storage) when the app and the job are on two machines, with a `lock=` when several processes of the app write to it |

The gate's rule is a keyword argument of `decide` (`policy=`), but not a seam yet: nothing selects another rule. The tie-back's own parts (claim extraction, retrieval, the checkers) belong to the method the skill follows, not to this package.

## Not built in v0.1

- An MCP surface, or an HTTP one for the commands (the upload route is the only one). The CLI is flat and the core prints nothing, so neither would change it.
- Automatic claim extraction in code; the agent does it, following the skill.
- Learning the gate's thresholds from the owner's accept and reject history (research §8 says to tune them that way; the asks ledger already records the answers it would learn from).
