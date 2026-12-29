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

## Uploads from an app’s users

An app that runs on Starlette or FastAPI can let the people it has signed in send files. Each file is checked, stored once and **waits**; nothing is filed until somebody runs the job.

```python
# pip install 'ingest[web]'
from ingest.web import upload_route


def signed_in(request):
    """The app's own check: its id of the person, or None."""
    return request.session.get("user_id")


# before anything the app mounts at "/", which would answer first
app.router.routes.append(upload_route("/uploads", "myproject", who=signed_in))
```

```js
// in the page, one file at a time
await fetch("/uploads", {method: "POST", body: file, headers: {"X-File-Name": encodeURIComponent(file.name)}});
```

```bash
ingest uploads myproject         # what waits, and who sent it
ingest take-uploads myproject    # file it: a record each, then `ingest pending` lists them
```

What the app has to do, and what it gets:

- **Say who is signed in.** `who=` has no default, and gets every request; the route answers 401 when it returns `None`. FastAPI’s `dependencies=` do not reach this route, so the check goes there. Return the app’s id of the person, not a name they chose.
- **Have a profile** (above) on the machine of the app. Its `[limits]` are the caps: the size of a file (`item_bytes`), and what each person and everybody together may send on a day (UTC). A cap it does not give has a default (25 MB a file, 20 files and 100 MB a person, 500 files and 2 GB in all): an open door is never without one.
- **Decide what may be sent.** By default PDF, PNG, JPEG, WebP and plain text (`.txt`, `.md`, `.csv`), checked on the bytes and not on what the browser says. `types=` takes another mapping, from the ending of a name to the check of the bytes. A check tells what a file is, not that it is harmless.
- **Show the answer.** `POST` answers 201, or 200 when this person sent the same bytes before; a refusal has an `error` for the page to word (`signed_out`, `no_name`, `wrong_type`, `too_large`, `day_full`, `cut_short`). `GET` lists what this person sent, the last hundred, each `waiting` or `taken` by the job.
- **Keep the queue where the job can read it.** By default it is a folder in the profile’s state folder, on the app’s machine. `queue=` takes another folder, or any `MutableMapping` of bytes (object storage, say); give the job the same one (`--queue <folder>`, or `ingest.tools.take_uploads(profile, queue=...)`). Over a store that is not a folder, an app that runs as several processes also passes a `lock=` that they share, a context manager that can be entered again and again: without it, uploads that come at the same moment in two processes can pass a cap, or one of them can go missing from its sender’s list.

The content of an upload is never served back, to anybody. It is filed as `upload.<ending>`, with the name its sender gave it as the title. A profile’s `never_commit` looks at every name: `upload.<ending>`, the title as the list shows it (its ending in small letters, no dot in front, at most 120 characters, and `_` for punctuation other than ` ._-()'`), and the last part of the name as it was sent, kept in the queue for that (up to 1000 characters). Since the sender chooses that name, `never_commit = ["upload.*"]` is how to keep every upload out of git. An upload waits as long as its content is in the queue: the job takes it out for good once it is filed. So `taken` means that its content is there no more, also when somebody removed it by hand, and the same file sent again does not wait again. An entry of that list edited by hand into something else is passed over, and so is its upload, until it is sent again. `ingest uploads` and `take-uploads` name a folder of the queue they may not read (an app that runs as another user, with a strict umask), and do not end well then. What stays there is a list of what each person sent (names, sizes, sha256) and the count of each day, so that the same file is known again; the id of the person is in both, and in the event log. The caps of a day are those of the day a file is sent: the job files what several days brought at once, and the event log counts it on the day it is filed, so on that day it takes room from the other ways in. How many requests a minute a client may make is for the server in front of the app.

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
- **Seams:** `store=` (where records live: a folder by default, a `dict` in tests), `asks=` (the asks ledger: a JSON file under `~/.local/share/ingest/<profile>/`) and `queue=` (where uploads wait: a folder beside it).
- The research behind the design (records management, OAIS, belief revision, GTD, mixed-initiative interaction, alert fatigue) is in [docs/research/absorb-research.md](docs/research/absorb-research.md), and the decisions in [docs/design.md](docs/design.md).
