> built 2026-12-29 08:13 UTC from 7953528 (main) · ingest 0.0.25. Details: build_info.json

# index.html.md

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


# api.html.md

# API reference

| [`ingest`](_autosummary/ingest.html.md#module-ingest)   | ingest: absorb what arrives (a message, a thread, a meeting, a document) into a project's records and knowledge.   |
|-------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|


# _autosummary/ingest.html.md

# ingest

ingest: absorb what arrives (a message, a thread, a meeting, a document) into a project’s records and knowledge.

Two stages, as archives, data pipelines and LLM wikis all separate them:

1. **Accession** (automatic, idempotent, never waits on a person): the item is filed
   verbatim in the place the project’s profile names, with a `record.yaml` holding its
   provenance and a sha256 per file, and the profile’s `INDEX.md` is regenerated.
2. **Integration** (an agent, following the shipped `ingest` skill): takeaways from the
   fullest source, then a tie-back of each claim to the project’s decisions, plans,
   knowledge base and skills, as typed proposals (new, confirms, refines, extends,
   contradicts, supersedes, noop). The **gate** then decides, per proposal, whether it is
   done now, told in the run’s digest, or asked of the owner once, with a default.

Watching channels is correspond’s (subscriptions and processing rules) and scheduling is
whenthen’s; `ingest watch-plan` prints the commands that wire a profile to both.

```pycon
>>> from ingest import Item, file_item
>>> store = {}
>>> file_item(Item(source="fake:demo#1", parts={"a.md": "hi"}, title="A", sent="2031-03-11T00:00:00Z"), store=store).id
'20310311__a'
```

### Functions

| [`decide`](_autosummary/ingest.html.md#ingest.decide)(proposals, \*[, overrides, asked, ...])   | Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.                                                                         |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`file_item`](_autosummary/ingest.html.md#ingest.file_item)(item, \*, store[, profile, ...])       | File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.                                                               |
| [`items_from_payload`](_autosummary/ingest.html.md#ingest.items_from_payload)(payload)                      | Items from a correspond rule command's payload (`{"rule", "items"}`), `correspond read --json` (`{"messages"}`), a list of work items or messages, or one. |
| [`iter_records`](_autosummary/ingest.html.md#ingest.iter_records)(\*, store[, also_read])             | Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.                                                         |
| [`load_profile`](_autosummary/ingest.html.md#ingest.load_profile)(name_or_path)                       | Load a profile by name or path (a [`Profile`](_autosummary/ingest.html.md#ingest.Profile) is returned as is).                                             |
| [`render_digest`](_autosummary/ingest.html.md#ingest.render_digest)(\*, profile[, filed, ...])         | The owner's digest of one run, as markdown: asks first, then what was done and told.                                                                       |
| [`render_index`](_autosummary/ingest.html.md#ingest.render_index)(records, \*, profile)               | The guide to the raw material of one profile, as markdown.                                                                                                 |
| [`set_status`](_autosummary/ingest.html.md#ingest.set_status)(record_id, status, \*, store[, ...])  | Move a record's integration status, adding where it went and what is still outstanding.                                                                    |
| [`verify`](_autosummary/ingest.html.md#ingest.verify)(record_id, \*, store)                     | Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).                                                             |

### Classes

| [`Decision`](_autosummary/ingest.html.md#ingest.Decision)(proposal, mode, reason[, priority, ...])   | A proposal with its mode and the reason for it.       |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| [`Item`](_autosummary/ingest.html.md#ingest.Item)(source, parts[, kind, title, sent, ...])       | One incoming object, its parts verbatim.              |
| [`Profile`](_autosummary/ingest.html.md#ingest.Profile)(name, root, raw[, distil_path, ...])        | One project's or person's ingest settings.            |
| [`Proposal`](_autosummary/ingest.html.md#ingest.Proposal)(verb, target, summary[, ...])              | One change the new material suggests to what we hold. |

### *class* ingest.Decision(proposal, mode, reason, priority=0.0, notes=tuple())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A proposal with its mode and the reason for it.

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* ingest.Item(source, parts, kind='other', title='', sent=None, received=now_iso(), authors=(), url=None, native=dict(), sent_as='', sent_also_as=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One incoming object, its parts verbatim.

#### *classmethod* from_correspond(work_item, `*`, kind=None)

An item from one correspond work item (or a bare message record).

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)

#### *classmethod* from_path(path, `*`, kind='document', title=None, source=None, sent=None, authors=(), url=None, max_bytes=None)

An item from a file, or from every file of a folder (one level: its sub-folders, named by
`sub_folders()`, are not read; hidden files skipped).

`TooLarge` when they weigh more than `max_bytes` together, before any is read;
a file that grows meanwhile is not read further than that.

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)

#### part_bytes()

The parts as bytes (text is encoded as UTF-8).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

#### sent_also_as *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ()*

`never_commit` is about them too.

* **Type:**
  Other spellings of that name (as it was sent, before it was cleaned)

#### sent_as *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

a profile’s `never_commit` is about it too.

* **Type:**
  The name its sender gave it, when no part has it

### *class* ingest.Profile(name, root, raw, distil_path='', template='', knowledge=(), acquaint_project='', gate=dict(), watch=dict(), lint=dict(), limits=Limits(item_bytes=None, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None), description='', source_file=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One project’s or person’s ingest settings. Build it with [`from_dict()`](_autosummary/ingest.html.md#ingest.Profile.from_dict) or [`load_profile()`](_autosummary/ingest.html.md#ingest.load_profile).

#### audience_of(target)

The audience of a target path: that of the knowledge entry holding it ([`knowledge_of()`](_autosummary/ingest.html.md#ingest.Profile.knowledge_of)), else private.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* distil_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

beside each raw copy).

* **Type:**
  Where curated records go (default

#### *classmethod* from_dict(data, `*`, root=None, source_file=None)

A profile from parsed TOML; `root` is used when the data has none.

* **Return type:**
  [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile)

#### knowledge_of(target, `*`, follow_links=True)

The knowledge entry that holds a target path, or None: of [`places_of()`](_autosummary/ingest.html.md#ingest.Profile.places_of), the one read most widely.

* **Return type:**
  [`Knowledge`](_autosummary/ingest.profile.html.md#ingest.profile.Knowledge) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### places_of(target, `*`, follow_links=True)

The knowledge entries that hold a target path, one for each way the path reaches a place.

As spelt (`..` resolved as text), the most specific entry holding it; with `follow_links`
(default) also the most specific holding the place the file system reaches (links followed,
`..` as the disk takes it, and a name spelt in another case where the disk ignores case).
A change there is seen from each of them, so the strictest of them decides who reads it.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Knowledge`](_autosummary/ingest.profile.html.md#ingest.profile.Knowledge), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### *property* raw_path *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

The folder that holds one sub-folder per record.

#### resolve(path)

A profile path made absolute against `root` (`~` expanded).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### *class* ingest.Proposal(verb, target, summary, target_kind='notes', current='', proposed='', why='', evidence=(), confidence=1.0, weight='medium', audience='private', entrenched=False, sends=False, deletes=False, money=False, duplicate=False, candidate=False, default='leave as a proposal', place='', may_be_shown_to='', sent='', key='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One change the new material suggests to what we hold.

#### *classmethod* from_dict(data)

A proposal from JSON, ignoring keys it does not know (so findings may carry more).

* **Return type:**
  [`Proposal`](_autosummary/ingest.gate.html.md#ingest.gate.Proposal)

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.decide(proposals, `*`, overrides=None, asked=None, policy=None, complete=None)

Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.

`overrides` is a profile’s `[gate]` table. `asked` maps the keys of earlier asks to
their ledger entries: an open one is not asked again, an answered or expired one is
settled (its answer or default stands) and is never reopened. Only a plain yes (`read_answer()`)
lets such a change be done (`act`); an open ask, a no, a yes with conditions or any other
answer keeps it from being done (`digest`, with the answer), whatever the rule says now;
so does an expired ask, whatever its default said, until the owner answers it with a yes. `complete` fills what
the profile knows about a proposal’s target (its kind, audience, entrenchment) before
the rule runs, so the agent never has to repeat it. `policy` replaces `default_rule()`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Decision`](_autosummary/ingest.gate.html.md#ingest.gate.Decision)]

### ingest.file_item(item, \*, store, profile='', absorbed_by='', title_visible=True, retention='', also_read=(), existing=None, beside=None, before_new=<function <lambda>>, came_first=<function <lambda>>)

File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.

`title_visible=False` keeps the item’s own words out of the record’s id and title (used
when some of its parts must stay out of git: a first line is content too). `retention`
names the profile’s retention class, recorded with the record. `existing` is the list of
records already in the store, when the caller files a batch (read once, appended to here).
`beside` are files that a new record’s folder must have before any of the item’s own is
there (a `.gitignore`); the record does not list them. `before_new` is called when the
item is to be a new record, before anything of it is written: what it raises keeps it out.
`came_first` says whether the item, by its key and its source, was kept out before that
source last said what a record holds, given when it said that again (`""`: it did not).

A changed item supersedes the earlier record of the same source, unless the source is
only a file name (`file:...`), which says nothing about identity.

Unless it is dated before what the source said last: an older version that came late is
filed as superseded already (`Filed.older_than`), as is one that was kept out when it
first came, before what the source said last: that one is in doubt too, since the source may
have gone back to it. Otherwise, when the dates cannot tell, what
came last is what the source says now.

An item from another source whose files one record already holds is not filed again: that
record is returned, with `Filed.again` set. (A known source that now holds what
another one does is a change to that source, so it is filed.)

An item that holds what its source said before, and not what it said last, is the source
going back when it is dated later, an old payload when it is dated earlier, and in doubt
otherwise (see `Filed`).

No record is ever written over, whatever is in the store, and no file is deleted: what a
run that was cut short began is taken up when the same item is filed again. But two runs
at once can each miss what the other files: let one at a time read `existing` and file,
as [`ingest.tools`](_autosummary/ingest.tools.html.md#module-ingest.tools) does.

* **Return type:**
  [`Filed`](_autosummary/ingest.record.html.md#ingest.record.Filed)

### ingest.items_from_payload(payload)

Items from a correspond rule command’s payload (`{"rule", "items"}`), `correspond read --json`
(`{"messages"}`), a list of work items or messages, or one.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)]

### ingest.iter_records(`*`, store, also_read=())

Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.load_profile(name_or_path)

Load a profile by name or path (a [`Profile`](_autosummary/ingest.html.md#ingest.Profile) is returned as is).

* **Return type:**
  [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile)

### ingest.render_digest(`*`, profile, filed=(), decisions=(), expired=(), when='')

The owner’s digest of one run, as markdown: asks first, then what was done and told.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.render_index(records, `*`, profile)

The guide to the raw material of one profile, as markdown.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.set_status(record_id, status, `*`, store, into=(), outstanding=None)

Move a record’s integration status, adding where it went and what is still outstanding.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.verify(record_id, `*`, store)

Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).

An edit recorded with `add_edit()` does not excuse a mismatch: an edited copy is
filed again, so the original’s hash keeps meaning the original.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### Modules

| [`gate`](_autosummary/ingest.gate.html.md#module-ingest.gate)       | The gate: which proposals are done now, which are told in the digest, which wait for the owner.         |
|--------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| [`guard`](_autosummary/ingest.guard.html.md#module-ingest.guard)     | Guards that keep verbatim material out of places it must not reach.                                     |
| [`intake`](_autosummary/ingest.intake.html.md#module-ingest.intake)   | Intake: how much one item may weigh, how much may come in a day, and the log of what came in.           |
| [`items`](_autosummary/ingest.items.html.md#module-ingest.items)     | Items: whatever arrives, normalised before it is filed.                                                 |
| [`kb`](_autosummary/ingest.kb.html.md#module-ingest.kb)           | Read a knowledge base: the rows of its registers, and the sentences of the pages written from them.     |
| [`lint`](_autosummary/ingest.lint.html.md#module-ingest.lint)       | Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.            |
| [`profile`](_autosummary/ingest.profile.html.md#module-ingest.profile) | Profiles: where one project's (or person's) material goes, and what it is checked against.              |
| [`record`](_autosummary/ingest.record.html.md#module-ingest.record)   | Accession: file an item verbatim, once, with its provenance and fixity.                                 |
| [`report`](_autosummary/ingest.report.html.md#module-ingest.report)   | The two generated documents: the index (a guide to the raw material) and the digest of a run.           |
| [`state`](_autosummary/ingest.state.html.md#module-ingest.state)     | The asks ledger: questions put to the owner, kept so none is asked twice and none stays open forever.   |
| [`tools`](_autosummary/ingest.tools.html.md#module-ingest.tools)     | The single source of truth for every surface: plain functions, flat arguments in, JSON-ready dicts out. |
| [`uploads`](_autosummary/ingest.uploads.html.md#module-ingest.uploads) | Uploads that wait for a job: what an app's users send is kept here until somebody files it.             |


# _autosummary/ingest.gate.html.md

# ingest.gate

The gate: which proposals are done now, which are told in the digest, which wait for the owner.

The tie-back step (an agent) returns **proposals**: one per thing the new material changes
in what we hold. A proposal has a closed verb (`VERBS`): `new`, `confirms`,
`refines` (a nuance), `extends` (an enhancement), `contradicts`, `supersedes`
(staleness: the world changed), `noop`; and it names its `target` (a file, an issue, a
skill), what it says now, what it should say, why, and the quote it rests on.

[`decide()`](_autosummary/ingest.gate.html.md#ingest.gate.decide) gives each proposal one of three **modes**:

- `act`: private, reversible, additive work. Do it, and list it in the digest.
- `digest`: worth telling, not worth stopping for (an enhancement to a shared place
  already proposed, a skill proposal, a low-confidence contradiction). Told, not asked.
- `ask`: consequential. Contradicts or supersedes something entrenched (a decision, an
  ADR, a standing instruction), changes anything a client, partner or the public reads,
  sends anything, deletes anything, or touches money or a commitment; or would integrate
  the same bytes a second time. Asked once, in one digest, with a recommendation and a
  default that applies when the ask expires.

Following the owner’s standing rule (reversible and routine writes run without asking;
gates only on the irreversible, costly, outward-facing or secret-bearing) and Horvitz’s
mixed-initiative rule (act, ask or do nothing by expected cost, and do the cheap
reversible part even when unsure). The defaults are data ([`DEFAULT_POLICY`](_autosummary/ingest.gate.html.md#ingest.gate.DEFAULT_POLICY)); a
profile’s `[gate]` table overrides any of them, and `policy=` replaces the whole rule.

To keep it quiet: asks are capped per run (`max_asks`; the rest are demoted to the
digest, lowest priority first), an ask already open (same `key`) is not asked again,
and an ask unanswered after `ask_expiry_days` resolves to its default.

```pycon
>>> p = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="x",
...              target_kind="decision", entrenched=True, confidence=0.8)
>>> decide([p])[0].mode
'ask'
>>> decide([Proposal(verb="extends", target="notes/glossary.md", summary="add a term")])[0].mode
'act'
>>> decide([p], asked={p.key: {"state": "answered", "answer": "yes"}})[0].notes
("settled: the owner answered 'yes'",)
```

### Module Attributes

| [`DEFAULT_POLICY`](_autosummary/ingest.gate.html.md#ingest.gate.DEFAULT_POLICY)   | The default policy; a profile's `[gate]` table overrides any key.   |
|-------------------------------------------------------------------|---------------------------------------------------------------------|

### Functions

| [`decide`](_autosummary/ingest.gate.html.md#ingest.gate.decide)(proposals, \*[, overrides, asked, ...])   | Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.                           |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`default_rule`](_autosummary/ingest.gate.html.md#ingest.gate.default_rule)(p, policy)                          | The default classification of one proposal: `(mode, reason)`.                                                |
| [`read_answer`](_autosummary/ingest.gate.html.md#ingest.gate.read_answer)(reply)                               | How the owner's reply to an asked change reads: `"yes"`, `"limited"`, `"no"` or `"unclear"`.                 |
| [`said_yes_or_no`](_autosummary/ingest.gate.html.md#ingest.gate.said_yes_or_no)(reply)                            | `"yes"` or `"no"` when a reply opens with one of them alone (before a comma, a stop or a dash), else `None`. |

### Classes

| [`Decision`](_autosummary/ingest.gate.html.md#ingest.gate.Decision)(proposal, mode, reason[, priority, ...])   | A proposal with its mode and the reason for it.       |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| [`Proposal`](_autosummary/ingest.gate.html.md#ingest.gate.Proposal)(verb, target, summary[, ...])              | One change the new material suggests to what we hold. |

### ingest.gate.DEFAULT_POLICY *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]* *= {'ask_audiences': ['shared', 'public'], 'ask_confidence': 0.5, 'ask_expiry_days': 7, 'digest_kinds': ['skill'], 'entrenched_kinds': ['decision', 'spec'], 'max_asks': 5}*

The default policy; a profile’s `[gate]` table overrides any key.

### *class* ingest.gate.Decision(proposal, mode, reason, priority=0.0, notes=tuple())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A proposal with its mode and the reason for it.

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* ingest.gate.Proposal(verb, target, summary, target_kind='notes', current='', proposed='', why='', evidence=(), confidence=1.0, weight='medium', audience='private', entrenched=False, sends=False, deletes=False, money=False, duplicate=False, candidate=False, default='leave as a proposal', place='', may_be_shown_to='', sent='', key='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One change the new material suggests to what we hold.

#### *classmethod* from_dict(data)

A proposal from JSON, ignoring keys it does not know (so findings may carry more).

* **Return type:**
  [`Proposal`](_autosummary/ingest.gate.html.md#ingest.gate.Proposal)

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.gate.decide(proposals, `*`, overrides=None, asked=None, policy=None, complete=None)

Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.

`overrides` is a profile’s `[gate]` table. `asked` maps the keys of earlier asks to
their ledger entries: an open one is not asked again, an answered or expired one is
settled (its answer or default stands) and is never reopened. Only a plain yes ([`read_answer()`](_autosummary/ingest.gate.html.md#ingest.gate.read_answer))
lets such a change be done (`act`); an open ask, a no, a yes with conditions or any other
answer keeps it from being done (`digest`, with the answer), whatever the rule says now;
so does an expired ask, whatever its default said, until the owner answers it with a yes. `complete` fills what
the profile knows about a proposal’s target (its kind, audience, entrenchment) before
the rule runs, so the agent never has to repeat it. `policy` replaces [`default_rule()`](_autosummary/ingest.gate.html.md#ingest.gate.default_rule).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Decision`](_autosummary/ingest.gate.html.md#ingest.gate.Decision)]

### ingest.gate.default_rule(p, policy)

The default classification of one proposal: `(mode, reason)`. Ordered: the first rule that fires wins.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.gate.read_answer(reply)

How the owner’s reply to an asked change reads: `"yes"`, `"limited"`, `"no"` or `"unclear"`.

`"yes"` is a plain yes, made only of words that agree (“yes, update it”, “ok, go ahead”, “sure”, “👍”):
the change is done. `"limited"` agrees but says more, which may limit or change the ask (“yes, but
only the title”, “yes for now”): told with its words, never done as asked. A wrong “done” costs more
than a wrong “told”, so a word or a sign not known to agree, a question or a trailing “…” keeps a reply
from being a plain yes.

```pycon
>>> [read_answer(r) for r in ("Yes, update it", "ok, go ahead", "yes, only the date", "no, thanks", "ok?")]
['yes', 'yes', 'limited', 'no', 'unclear']
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.gate.said_yes_or_no(reply)

`"yes"` or `"no"` when a reply opens with one of them alone (before a comma, a stop or a dash), else `None`.

```pycon
>>> said_yes_or_no("No, keep it"), said_yes_or_no("no problem, go ahead")
('no', None)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/ingest.guard.html.md

# ingest.guard

Guards that keep verbatim material out of places it must not reach.

Verbatim copies of other people’s messages are private by default. Two rules, checked
every time something is filed, never left to prose:

- **A place that is not committed is ignored by git.** When a profile says `commit =
  false`, the raw folder gets a `.gitignore` holding `*`, so a `git add -A` in an
  enclosing work tree picks nothing up.
- **A place that is committed must be a private repository.** When `commit = true`,
  the enclosing repository’s visibility is checked (seam `visibility=`, default: the
  `gh` CLI), and filing is refused unless it is `PRIVATE`. It fails closed: no
  repository, no remote, no `gh`, or any answer but `PRIVATE` refuses.

```pycon
>>> gitignore_line("notes #1.md")
'/notes\\ \\#1.md'
```

### Functions

| [`check_commit_place`](_autosummary/ingest.guard.html.md#ingest.guard.check_commit_place)(path, \*[, visibility])   | Refuse (`UnsafePlace`) unless `path` is in a private repository; return the visibility.                          |
|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------|
| [`gitignore_line`](_autosummary/ingest.guard.html.md#ingest.guard.gitignore_line)(name)                         | A `.gitignore` line that matches exactly this file name in its folder (special characters escaped).              |
| [`github_visibility`](_autosummary/ingest.guard.html.md#ingest.guard.github_visibility)(path)                      | The visibility (`PRIVATE`, `INTERNAL`, `PUBLIC`) of the GitHub repository holding `path`.                        |
| [`ignore_all`](_autosummary/ingest.guard.html.md#ingest.guard.ignore_all)(folder)                           | Make `folder`'s `.gitignore` keep every file below it out of git; its own lines stay, a `*` is added after them. |
| [`ignores_all`](_autosummary/ingest.guard.html.md#ingest.guard.ignores_all)(text)                            | Whether a `.gitignore` with this text keeps every file below it out of git.                                      |

### Exceptions

| [`UnsafePlace`](_autosummary/ingest.guard.html.md#ingest.guard.UnsafePlace)   | Filing here could put verbatim material where it must not go.   |
|----------------------------------------------------------------|-----------------------------------------------------------------|

### *exception* ingest.guard.UnsafePlace

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Filing here could put verbatim material where it must not go.

### ingest.guard.check_commit_place(path, \*, visibility=<function github_visibility>)

Refuse (`UnsafePlace`) unless `path` is in a private repository; return the visibility.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.guard.github_visibility(path)

The visibility (`PRIVATE`, `INTERNAL`, `PUBLIC`) of the GitHub repository holding `path`.

Raises [`UnsafePlace`](_autosummary/ingest.guard.html.md#ingest.guard.UnsafePlace) when it cannot be established.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.guard.gitignore_line(name)

A `.gitignore` line that matches exactly this file name in its folder (special characters escaped).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.guard.ignore_all(folder)

Make `folder`’s `.gitignore` keep every file below it out of git; its own lines stay, a `*` is added after them.

Raises [`UnsafePlace`](_autosummary/ingest.guard.html.md#ingest.guard.UnsafePlace) when the `.gitignore` is a link or not a file: git does not read a linked one.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ingest.guard.ignores_all(text)

Whether a `.gitignore` with this text keeps every file below it out of git.

It must hold a line that matches everything, with no exception (`!`) after it.

```pycon
>>> ignores_all(".DS_Store\n*\n"), ignores_all(".DS_Store\n"), ignores_all("*\n!notes.md\n")
(True, False, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/ingest.intake.html.md

# ingest.intake

Intake: how much one item may weigh, how much may come in a day, and the log of what came in.

Both sit where `ingest file` and `ingest take` ([`ingest.tools`](_autosummary/ingest.tools.html.md#module-ingest.tools)) let an item in,
whether a person ran it, a correspond rule, or an app for its users. Which user it was is
for that caller to say (`who=`); nothing here signs anyone in. Library code that calls
[`ingest.record.file_item()`](_autosummary/ingest.record.html.md#ingest.record.file_item) itself passes neither.

**The caps** are data, a profile’s `[limits]` table ([`Limits`](_autosummary/ingest.intake.html.md#ingest.intake.Limits)); without one there
is no cap. An item over its cap is refused whole, before anything of it is filed. Those of a
day ([`DayCount`](_autosummary/ingest.intake.html.md#ingest.intake.DayCount)) count, from the log, the new records of that day, in UTC: what was
filed already takes nothing. A person is the one that `who=` names; an item that names
nobody (the owner’s own) counts only in the day’s total. An author is not a person here:
anyone can choose a handle. The name is compared as it is given: an app passes its own id of
the person, not what they typed. A refusal says how much came in, of everybody when that is
the cap: an app words its own for its users.

**The log** is append-only ([`JsonLines`](_autosummary/ingest.intake.html.md#ingest.intake.JsonLines), a file per profile in the state folder): one
event per thing that happened to an item ([`EVENTS`](_autosummary/ingest.intake.html.md#ingest.intake.EVENTS)), with who sent it, where from, its
size and its record. The content of an item is never in it; the words of a title can be, as a
record’s id is made of them, and a file’s name is where it came from. So it is as private as
the index. [`usage()`](_autosummary/ingest.intake.html.md#ingest.intake.usage) counts it, or any other events.

```pycon
>>> log = []
>>> for size in (300, 500):
...     log.append(event("received", who="ada", source="upload:menu", bytes=size, now="2031-03-04T09:30:00Z"))
>>> log.append(event("refused", author="bob", source="mail:film", bytes=9_000, why="over 5,000 bytes"))
>>> counts = usage(log)
>>> counts["by_who"], counts["by_author"]
({'ada': {'received': 2, 'bytes': 800}}, {'bob': {'refused': 1}})
>>> counts["total"], [e["source"] for e in counts["refused"]]
({'received': 2, 'refused': 1, 'bytes': 800}, ['mail:film'])
```

### Module Attributes

| [`EVENTS`](_autosummary/ingest.intake.html.md#ingest.intake.EVENTS)   | what it holds was filed already, by the same source or another.   |
|-----------------------------------------------------------|-------------------------------------------------------------------|

### Functions

| [`check_size`](_autosummary/ingest.intake.html.md#ingest.intake.check_size)(size, limits)                           | [`TooLarge`](_autosummary/ingest.intake.html.md#ingest.intake.TooLarge) when an item of `size` bytes, all its parts together, is over its cap.   |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`event`](_autosummary/ingest.intake.html.md#ingest.intake.event)(what, \*[, who, author, source, bytes, ...]) | One line of the log; what is not known is left out.                                                                                |
| [`usage`](_autosummary/ingest.intake.html.md#ingest.intake.usage)(events, \*[, since, date_of, record_of])     | How many events of each kind, and the bytes received, since a date or a time.                                                      |

### Classes

| [`DayCount`](_autosummary/ingest.intake.html.md#ingest.intake.DayCount)(events, limits, \*[, day])             | What came in on one day, and whether one more item may.                           |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`JsonLines`](_autosummary/ingest.intake.html.md#ingest.intake.JsonLines)(path)                                 | An append-only log in one file, a JSON object a line, readable by its owner only. |
| [`Limits`](_autosummary/ingest.intake.html.md#ingest.intake.Limits)([item_bytes, person_items_per_day, ...]) | The caps of a profile, its `[limits]` table; `None` is no cap.                    |

### Exceptions

| [`OverQuota`](_autosummary/ingest.intake.html.md#ingest.intake.OverQuota)(why, \*, size[, ever])   | An item over what may come in on one day.   |
|-------------------------------------------------------------------------------------|---------------------------------------------|
| [`TooLarge`](_autosummary/ingest.intake.html.md#ingest.intake.TooLarge)(size, cap)                | An item over a cap.                         |

### *class* ingest.intake.DayCount(events, limits, `*`, day='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What came in on one day, and whether one more item may.

Give it what was filed as it is filed ([`add()`](_autosummary/ingest.intake.html.md#ingest.intake.DayCount.add)): the log is read once.

```pycon
>>> log = [event("received", who="ada", bytes=300, now="2031-03-04T09:30:00Z")]
>>> day = DayCount(log, Limits(person_items_per_day=2, bytes_per_day=1000), day="2031-03-04")
>>> day.check(500, who="ada")
>>> day.add(500, who="ada")
>>> day.check(1, who="ada")
Traceback (most recent call last):
...
ingest.items.OverQuota: ada has sent 2 items on 2031-03-04 (UTC), and may send 2 a day ([limits] person_items_per_day)
>>> day.check(200, who="bob")
>>> day.check(300, who="bob")
Traceback (most recent call last):
...
ingest.items.OverQuota: 300 bytes more than the 800 of 2031-03-04 (UTC) is over 1,000 bytes a day ([limits] bytes_per_day)
```

#### add(size, `*`, who='')

Count one new record.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### check(size, `*`, who='')

[`OverQuota`](_autosummary/ingest.intake.html.md#ingest.intake.OverQuota) when one more item, of `size` bytes, would be over a cap of the day.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.intake.EVENTS *= ('received', 'duplicate', 'refused', 'failed', 'integrated', 'dismissed')*

what it holds was
filed already, by the same source or another. `refused`: over a cap, nothing filed.
`failed`: an error kept it out. `integrated`: its record was marked so. `dismissed`:
somebody saw that it was refused, and settled it otherwise.

* **Type:**
  What can happen to an item. `received`
* **Type:**
  a new record. `duplicate`

### *class* ingest.intake.JsonLines(path)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

An append-only log in one file, a JSON object a line, readable by its owner only.

Each event is one write at the end of the file. A line that cannot be read, such as one
cut short when a machine went down, is passed over, and the next event starts a new line.

#### append(entry)

Add one event; `OSError` when it could not be written whole.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### check_writable()

`OSError` when an event could not be added now.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### *class* ingest.intake.Limits(item_bytes=None, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The caps of a profile, its `[limits]` table; `None` is no cap.

A name or a value that is not understood is an error: a misspelt cap must not read as none.

```pycon
>>> Limits.from_dict({"item_bytes": 25_000_000})
Limits(item_bytes=25000000, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None)
>>> Limits.from_dict({"items_bytes": 5})
Traceback (most recent call last):
...
ValueError: [limits] has no 'items_bytes' (there is: item_bytes, person_items_per_day, ...)
```

#### *classmethod* from_dict(data)

The caps from a parsed `[limits]` table.

* **Return type:**
  [`Limits`](_autosummary/ingest.intake.html.md#ingest.intake.Limits)

#### *property* of_a_day *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether any of them is about a whole day.

### *exception* ingest.intake.OverQuota(why, `*`, size, ever=True)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

An item over what may come in on one day. `ever` is false when no other day would take it either.

### *exception* ingest.intake.TooLarge(size, cap)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

An item over a cap. `size` is what it weighs, in bytes (at least, when it was not read to its end).

### ingest.intake.check_size(size, limits)

[`TooLarge`](_autosummary/ingest.intake.html.md#ingest.intake.TooLarge) when an item of `size` bytes, all its parts together, is over its cap.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.intake.event(what, `*`, who='', author='', source='', bytes=None, record='', why='', dated='', key='', text_key='', now=None)

One line of the log; what is not known is left out.

`who` is the caller’s word for who sent the item in, `author` the handle the item
came with: anyone can choose a handle, so one never stands for the other. `dated`,
`key` and `text_key` are the own date and the keys of an item that was refused, whole and
by its text alone (`ingest.record.names_of()`): a record has its own.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.intake.usage(events, \*, since='', date_of=<function <lambda>>, record_of=<function <lambda>>)

How many events of each kind, and the bytes received, since a date or a time.

In all (`total`), `by_who` sent them, and `by_author` for those whose caller did not
say who. An item refused each time it is sent counts as one `refused`. The row `refused`
are the last refusals that are not settled: neither has that source come in since from the
same sender, nor was it `dismissed`. An older item of the source that is delivered again
(a `duplicate` of another size), or whose record is dated before the refused one
(`date_of` gives the date of a record, by its id), or that was filed as an older one and
that the source did not go back to, settles nothing, unless it is the refused one
(`record_of` gives a record by its id, which tells; else its size does). A source that is a
file’s name says little: files of one name refused from one sender are each named until they
come in themselves, but for those that were not read and have the same size, which nothing
tells apart. (A single one that was not read is settled by the next file of that name.) One
refused before it was read, and then one of its size and date that was read, are one item.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/ingest.items.html.md

# ingest.items

Items: whatever arrives, normalised before it is filed.

An [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item) is one incoming object (a message, a thread, a meeting’s files, an
email, a document) with its parts kept as they came: `parts` maps a file name to the
exact bytes or text to file. Nothing here interprets the content; the item only says
where it came from (`source`), when (`sent`, `received`) and by whom (`authors`,
handles as the platform gives them: people are acquaint’s business, not this package’s).

Three ways in:

- [`Item.from_correspond()`](_autosummary/ingest.items.html.md#ingest.items.Item.from_correspond): one work item of a correspond processing rule (the JSON a
  rule’s `command` receives on stdin, or one entry of `correspond pending --json`).
  The message record is filed whole, as `message.json`, so the copy loses nothing.
- [`Item.from_path()`](_autosummary/ingest.items.html.md#ingest.items.Item.from_path): a file or a folder dropped somewhere (a transcript, a PDF, a
  meeting’s notes), each file’s bytes filed as they are.
- [`items_from_payload()`](_autosummary/ingest.items.html.md#ingest.items.items_from_payload): a rule command’s whole payload, a list, or one item.

```pycon
>>> item = Item.from_correspond({
...     "key": "notes/demo/m1", "context": "demo",
...     "message": {"id": "m1", "conversation": {"ref": "fake:example/demo"},
...                 "author": {"handle": "ada"}, "sent_at": "2031-03-02T09:30:00Z",
...                 "text": "Here are the menu notes.", "url": "https://example.org/m1"}})
>>> item.source, item.kind, item.authors, sorted(item.parts)
('fake:example/demo#m1', 'message', ('ada',), ['message.json', 'message.md'])
```

### Module Attributes

| [`KINDS`](_autosummary/ingest.items.html.md#ingest.items.KINDS)   | What an item can be.   |
|----------------------------------------------------------|------------------------|

### Functions

| [`items_from_payload`](_autosummary/ingest.items.html.md#ingest.items.items_from_payload)(payload)        | Items from a correspond rule command's payload (`{"rule", "items"}`), `correspond read --json` (`{"messages"}`), a list of work items or messages, or one.   |
|-------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`now_iso`](_autosummary/ingest.items.html.md#ingest.items.now_iso)()                          | The current UTC time, to the second, ISO 8601 with a `Z`.                                                                                                    |
| [`one_item`](_autosummary/ingest.items.html.md#ingest.items.one_item)(items, \*[, title, kind]) | Several messages filed as one record (a thread, a multi-part message): all of them verbatim, in order.                                                       |
| [`slugify`](_autosummary/ingest.items.html.md#ingest.items.slugify)(text, \*[, max_len])       | A short lowercase slug for a record id.                                                                                                                      |
| [`sub_folders`](_autosummary/ingest.items.html.md#ingest.items.sub_folders)(folder)                | The names of a folder's sub-folders that filing it leaves out (hidden ones aside), sorted.                                                                   |

### Classes

| [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)(source, parts[, kind, title, sent, ...])   | One incoming object, its parts verbatim.   |
|--------------------------------------------------------------------------------------------------|--------------------------------------------|

### Exceptions

| [`TooLarge`](_autosummary/ingest.items.html.md#ingest.items.TooLarge)(size, cap)   | An item over a cap.   |
|------------------------------------------------------------------------|-----------------------|

### *class* ingest.items.Item(source, parts, kind='other', title='', sent=None, received=now_iso(), authors=(), url=None, native=dict(), sent_as='', sent_also_as=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One incoming object, its parts verbatim.

#### *classmethod* from_correspond(work_item, `*`, kind=None)

An item from one correspond work item (or a bare message record).

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)

#### *classmethod* from_path(path, `*`, kind='document', title=None, source=None, sent=None, authors=(), url=None, max_bytes=None)

An item from a file, or from every file of a folder (one level: its sub-folders, named by
[`sub_folders()`](_autosummary/ingest.items.html.md#ingest.items.sub_folders), are not read; hidden files skipped).

[`TooLarge`](_autosummary/ingest.items.html.md#ingest.items.TooLarge) when they weigh more than `max_bytes` together, before any is read;
a file that grows meanwhile is not read further than that.

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)

#### part_bytes()

The parts as bytes (text is encoded as UTF-8).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

#### sent_also_as *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]* *= ()*

`never_commit` is about them too.

* **Type:**
  Other spellings of that name (as it was sent, before it was cleaned)

#### sent_as *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

a profile’s `never_commit` is about it too.

* **Type:**
  The name its sender gave it, when no part has it

### ingest.items.KINDS *= ('message', 'thread', 'email', 'meeting', 'document', 'issue', 'other')*

What an item can be. `other` when nothing fits; the kind only guides the skill.

### *exception* ingest.items.TooLarge(size, cap)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

An item over a cap. `size` is what it weighs, in bytes (at least, when it was not read to its end).

### ingest.items.items_from_payload(payload)

Items from a correspond rule command’s payload (`{"rule", "items"}`), `correspond read --json`
(`{"messages"}`), a list of work items or messages, or one.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)]

### ingest.items.now_iso()

The current UTC time, to the second, ISO 8601 with a `Z`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.items.one_item(items, `*`, title='', kind='thread')

Several messages filed as one record (a thread, a multi-part message): all of them verbatim, in order.

```pycon
>>> a = Item(source="fake:d#1", parts={"message.json": "{}", "message.md": "one"}, sent="2031-03-02T09:30:00Z", authors=("ada",))
>>> b = Item(source="fake:d#2", parts={"message.json": "{}", "message.md": "two"}, sent="2031-03-02T09:35:00Z", authors=("ada",))
>>> t = one_item([a, b], title="Oven delivery")
>>> t.source, t.sent, sorted(t.parts)
('fake:d#1+thread', '2031-03-02T09:30:00Z', ['messages.json', 'thread.md'])
```

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item)

### ingest.items.slugify(text, `*`, max_len=48)

A short lowercase slug for a record id.

```pycon
>>> slugify("Ada's Wed 2 Dec notes — part 1/4!")
'ada-s-wed-2-dec-notes-part-1-4'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.items.sub_folders(folder)

The names of a folder’s sub-folders that filing it leaves out (hidden ones aside), sorted.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ingest.kb.html.md

# ingest.kb

Read a knowledge base: the rows of its registers, and the sentences of the pages written from them.

A knowledge base laid out as the skill’s `references/knowledge-base.md` says keeps one
row per fact in a **facts register** (a Markdown table with `Id`, `Fact`, `Status`,
`Source` and `Date` columns) and one row per question in a **question register** (the
same, or a folder of qna records). [`parse_register()`](_autosummary/ingest.kb.html.md#ingest.kb.parse_register) and [`parse_question_record()`](_autosummary/ingest.kb.html.md#ingest.kb.parse_question_record)
read them as [`Row`](_autosummary/ingest.kb.html.md#ingest.kb.Row) objects; [`Page`](_autosummary/ingest.kb.html.md#ingest.kb.Page) reads any other page as [`Sentence`](_autosummary/ingest.kb.html.md#ingest.kb.Sentence)
objects that know their line, the headings above them and the ids they cite. Nothing here
judges what it reads: [`ingest.lint`](_autosummary/ingest.lint.html.md#module-ingest.lint) does.

```pycon
>>> page = Page("plan.md", "# Plan\n\nHire a van, the oven\narrives on Monday [F01]. Then call Ada.")
>>> [(s.line, s.said, s.cited) for s in page.sentences]
[(3, 'Hire a van, the oven arrives on Monday .', ('F1',)), (4, 'Then call Ada.', ())]
```

### Functions

| [`content_words`](_autosummary/ingest.kb.html.md#ingest.kb.content_words)(text)                      | The content words and numbers of a text, lower case, plural `s` and digit commas dropped.          |
|-------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`current_rows`](_autosummary/ingest.kb.html.md#ingest.kb.current_rows)(row, by_ref)                | The rows that hold now in place of a superseded one, its replacements' own replacements followed.  |
| [`find_term`](_autosummary/ingest.kb.html.md#ingest.kb.find_term)(term, text)                    | Where a name occurs in a raw text, however it is written there: case, line breaks, markup, a slug. |
| [`holds_facts`](_autosummary/ingest.kb.html.md#ingest.kb.holds_facts)(text)                        | Whether a text holds a register of facts, with rows or none yet.                                   |
| [`parse_day`](_autosummary/ingest.kb.html.md#ingest.kb.parse_day)(text)                          | The first date in a text: ISO (the day may be missing), `YYYYMMDD`, or `2 May 2031`.               |
| [`parse_question_record`](_autosummary/ingest.kb.html.md#ingest.kb.parse_question_record)(text, \*[, place]) | A qna record (flat `key: value` front matter with a `question`) as a row, or `None`.               |
| [`parse_register`](_autosummary/ingest.kb.html.md#ingest.kb.parse_register)(text, \*[, place])        | The rows of every table in `text` that has an `Id`, a `Status` and a fact or question column.      |
| [`same_id`](_autosummary/ingest.kb.html.md#ingest.kb.same_id)(text)                            | An id as compared with others: case, hyphen and leading zeros do not count.                        |

### Classes

| [`Page`](_autosummary/ingest.kb.html.md#ingest.kb.Page)(path, text[, kind, audience, name])      | One derived page: its path as shown, its text, and the kind its place has in the profile.   |
|------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| [`Row`](_autosummary/ingest.kb.html.md#ingest.kb.Row)(id, text[, status, source, date, ...])    | One register row: a fact or a question, with its status.                                    |
| [`Sentence`](_autosummary/ingest.kb.html.md#ingest.kb.Sentence)(text, line[, headings, quoted, nth]) | One sentence of a page: where it starts, the headings above it, and the ids it cites.       |

### *class* ingest.kb.Page(path, text, kind='notes', audience='private', name='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One derived page: its path as shown, its text, and the kind its place has in the profile.

#### *property* is_prose *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether it is a page to read; any other file is only searched for private terms.

#### *property* sentences *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Sentence](_autosummary/ingest.kb.html.md#ingest.kb.Sentence), ...]*

Its sentences; a paragraph is read whole. Front matter, code, comments and URLs are left out.

### *class* ingest.kb.Row(id, text, status='', source='', date='', answer='', place='', is_question=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One register row: a fact or a question, with its status.

#### evidence()

The row as a finding quotes it.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* is_answered *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether a question needs no more asking.

#### *property* is_estimate *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

its status says so, or its id is an `E` one.

* **Type:**
  Whether the row is our own reasoning

#### *property* is_general *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the fact is about the world (public, researched), not about this project.

#### *property* is_sourced *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the source column names something.

#### *property* is_superseded *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the row is kept only as history.

#### *property* ref *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The id as compared with citations.

#### *property* replaced_by *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The ids its status names as its replacements; what is in brackets does not count.

```pycon
>>> Row("F01", "x", "superseded by F02, F03 on 2031-03-05 (see F09)").replaced_by
['F2', 'F3']
```

#### *property* words *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The content words of the row’s text.

### *class* ingest.kb.Sentence(text, line, headings=(), quoted=False, nth=1)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One sentence of a page: where it starts, the headings above it, and the ids it cites.

#### *property* citations *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

What the brackets that cite an id say, the id included.

#### *property* cited *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

The ids in square brackets, outside struck-out text, as [`same_id()`](_autosummary/ingest.kb.html.md#ingest.kb.same_id) writes them.

#### *property* is_history *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

it says so, quotes someone, or sits under a history or log heading.

* **Type:**
  Whether it is about the past

#### *property* said *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

citations, struck-out words and link targets removed.

* **Type:**
  The text as a claim

#### *property* words *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The content words of the claim.

### ingest.kb.content_words(text)

The content words and numbers of a text, lower case, plural `s` and digit commas dropped.

```pycon
>>> sorted(content_words("The 2 ovens cost 1,200 euros."))
['1200', '2', 'cost', 'euro', 'oven']
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.kb.current_rows(row, by_ref)

The rows that hold now in place of a superseded one, its replacements’ own replacements followed.

```pycon
>>> rows = [Row("F1", "a", "superseded by F2"), Row("F2", "b", "superseded by F3"), Row("F3", "c", "stated")]
>>> [r.id for r in current_rows(rows[0], {r.ref: r for r in rows})]
['F3']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Row`](_autosummary/ingest.kb.html.md#ingest.kb.Row)]

### ingest.kb.find_term(term, text)

Where a name occurs in a raw text, however it is written there: case, line breaks, markup, a slug.

```pycon
>>> [len(list(find_term("Ada Loaf", t))) for t in ("ask _ada loaf_", "/ada-loaf/x", "Ada\nLoaf", "Adaloafs")]
[1, 1, 1, 0]
```

* **Return type:**
  [`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### ingest.kb.holds_facts(text)

Whether a text holds a register of facts, with rows or none yet.

```pycon
>>> holds_facts("| Id | Fact | Status |\n|---|---|---|\n"), holds_facts("| Id | Fact |\n|---|---|\n")
(True, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ingest.kb.parse_day(text)

The first date in a text: ISO (the day may be missing), `YYYYMMDD`, or `2 May 2031`.

```pycon
>>> [str(parse_day(t)) for t in ("2031-03-05T10:00Z", "20310305", "2031-03", "5 March 2031", "soon")]
['2031-03-05', '2031-03-05', '2031-03-01', '2031-03-05', 'None']
```

* **Return type:**
  [`date`](https://docs.python.org/3/library/datetime.html#datetime.date) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.kb.parse_question_record(text, `*`, place='')

A qna record (flat `key: value` front matter with a `question`) as a row, or `None`.

```pycon
>>> parse_question_record("---\nid: q-1\nquestion: Which day?\nstatus: answered\n---\n").is_answered
True
```

* **Return type:**
  [`Row`](_autosummary/ingest.kb.html.md#ingest.kb.Row) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.kb.parse_register(text, `*`, place='')

The rows of every table in `text` that has an `Id`, a `Status` and a fact or question column.

```pycon
>>> parse_register("| Id | Question | Status |\n|---|---|---|\n| **Q1** | Which day? | asked |")[0].text
'Which day?'
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Row`](_autosummary/ingest.kb.html.md#ingest.kb.Row)]

### ingest.kb.same_id(text)

An id as compared with others: case, hyphen and leading zeros do not count.

```pycon
>>> same_id("q-012"), same_id("Q12"), same_id("F01")
('Q12', 'Q12', 'F1')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ingest.lint.html.md

# ingest.lint

Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.

This module compares the pages of a knowledge base with its registers ([`ingest.kb`](_autosummary/ingest.kb.html.md#module-ingest.kb)
reads both) and returns [`Proposal`](_autosummary/ingest.gate.html.md#ingest.gate.Proposal) objects. The checks (`CHECKS`):

- `superseded`: a page states what the register has marked superseded;
- `estimate`: a page states an estimate with nothing that says it is one;
- `answered`: a page’s “to ask” list holds a question the register marks answered;
- `specific`: a page of generic research states a fact of this project, or a private term;
- `unregistered`: a page cites an id the register lacks, or gives a figure no row holds;
- `unsourced`: a register row with no source that is not marked an estimate;
- `behind`: material kept arriving after the register’s last change.

Code cannot tell what a sentence means: it matches wording by shared words, and even a
sentence that cites a superseded id may be telling the change. A finding about a sentence is
therefore a **candidate**: the gate tells it and changes nothing until someone has read it
and cleared the flag. Only a private term, a row with no source and a register that is
behind are found for certain.

```pycon
>>> facts = parse_register('''
... | Id | Fact | Status | Source | Date |
... |---|---|---|---|---|
... | F01 | ~~The oven arrives on Monday~~ | superseded by F02 on 2031-03-05 | a | 2031-03-01 |
... | F02 | The oven arrives on Thursday | stated (ada) | b | 2031-03-05 |
... ''')
>>> [f] = check_superseded(Page("plan.md", "Hire a van: the oven arrives on Monday."), facts=facts)
>>> f.check, f.proposal.verb, f.proposal.place, f.proposal.proposed
('superseded', 'supersedes', 'line 1', 'The oven arrives on Thursday [F02]')
>>> f.proposal.candidate
True
```

### Module Attributes

| [`DEFAULT_SETTINGS`](_autosummary/ingest.lint.html.md#ingest.lint.DEFAULT_SETTINGS)   | The defaults; a profile's `[lint]` table overrides any key.   |
|---------------------------------------------------------------------|---------------------------------------------------------------|

### Functions

| [`check_answered`](_autosummary/ingest.lint.html.md#ingest.lint.check_answered)(page, \*, questions[, min_overlap])   | Items of a "to ask" or "open questions" list that the question register marks answered.             |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`check_behind`](_autosummary/ingest.lint.html.md#ingest.lint.check_behind)(facts, \*, pending[, stale_days])       | One finding when unintegrated records came in `stale_days` or more after the register's newest row. |
| [`check_estimates`](_autosummary/ingest.lint.html.md#ingest.lint.check_estimates)(page, \*, facts[, min_overlap])      | Sentences that state an estimate as if it were known.                                               |
| [`check_private`](_autosummary/ingest.lint.html.md#ingest.lint.check_private)(page, \*, private_terms)               | Every line of a generic research page, or its path, that holds a private term.                      |
| [`check_specific`](_autosummary/ingest.lint.html.md#ingest.lint.check_specific)(page, \*, facts[, min_overlap])       | Sentences of a generic research page that hold a fact of this project.                              |
| [`check_superseded`](_autosummary/ingest.lint.html.md#ingest.lint.check_superseded)(page, \*, facts[, min_overlap])     | Sentences that cite a superseded row, or still say what its replacement changed.                    |
| [`check_unregistered`](_autosummary/ingest.lint.html.md#ingest.lint.check_unregistered)(page, \*, facts[, questions])     | Cited ids no register has, and figures that no row holds.                                           |
| [`check_unsourced`](_autosummary/ingest.lint.html.md#ingest.lint.check_unsourced)(facts)                               | Fact rows with an empty source that nothing marks as our own estimate.                              |
| [`lint_pages`](_autosummary/ingest.lint.html.md#ingest.lint.lint_pages)(pages, \*[, facts, questions, ...])       | Every check over the registers and pages, in `CHECKS` order, surest first within a check.           |
| [`lint_settings`](_autosummary/ingest.lint.html.md#ingest.lint.lint_settings)([overrides])                           | The defaults with a profile's `[lint]` table over them; a wrong key or type is a `ValueError`.      |

### Classes

| [`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)(check, proposal)   | What a check found: its name and the change it proposes.   |
|-----------------------------------------------------------------------------|------------------------------------------------------------|

### ingest.lint.DEFAULT_SETTINGS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]* *= {'min_overlap': 0.6, 'private_terms': [], 'stale_days': 14}*

The defaults; a profile’s `[lint]` table overrides any key.

### *class* ingest.lint.Finding(check, proposal)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a check found: its name and the change it proposes.

#### to_dict()

A proposal as `findings.json` holds it, with the check’s name added.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.lint.check_answered(page, `*`, questions, min_overlap=0.6)

Items of a “to ask” or “open questions” list that the question register marks answered.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_behind(facts, `*`, pending, stale_days=14)

One finding when unintegrated records came in `stale_days` or more after the register’s newest row.

`pending` is what [`ingest.report.pending()`](_autosummary/ingest.report.html.md#ingest.report.pending) returns: the records not yet integrated.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_estimates(page, `*`, facts, min_overlap=0.6)

Sentences that state an estimate as if it were known.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_private(page, `*`, private_terms)

Every line of a generic research page, or its path, that holds a private term.

It reads the raw text, headings, comments, code and links included: whatever is in the
file is published with it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_specific(page, `*`, facts, min_overlap=0.6)

Sentences of a generic research page that hold a fact of this project.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_superseded(page, `*`, facts, min_overlap=0.6)

Sentences that cite a superseded row, or still say what its replacement changed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_unregistered(page, `*`, facts, questions=())

Cited ids no register has, and figures that no row holds.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.check_unsourced(facts)

Fact rows with an empty source that nothing marks as our own estimate.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.lint_pages(pages, `*`, facts=(), questions=(), pending=(), settings=None)

Every check over the registers and pages, in `CHECKS` order, surest first within a check.

A page of kind `research` is generic: it is checked for what does not belong there, and
not for what a derived page owes the registers. `settings` is as [`lint_settings()`](_autosummary/ingest.lint.html.md#ingest.lint.lint_settings) takes.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](_autosummary/ingest.lint.html.md#ingest.lint.Finding)]

### ingest.lint.lint_settings(overrides=None)

The defaults with a profile’s `[lint]` table over them; a wrong key or type is a `ValueError`.

```pycon
>>> lint_settings({"private_terms": "Ada"})
Traceback (most recent call last):
...
ValueError: private_terms must be a list of names, not 'Ada'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/ingest.profile.html.md

# ingest.profile

Profiles: where one project’s (or person’s) material goes, and what it is checked against.

A profile is data, written by hand, one TOML file per project or person, kept wherever
that project’s private material lives (it names private paths, so it never belongs in this
package). It is found by name under `$INGEST_PROFILES` or `~/.config/ingest/profiles/`,
or given as a path. Relative paths in it resolve against `root` (default: the profile
file’s own folder).

```toml
name = "example"
root = "~/work/example-hub"          # optional; default: this file's folder

[raw]                                 # behaviour 1: the verbatim copies
path = "docs/priv/comms"              # one folder per record: <YYYYMMDD>__<slug>/
commit = true                         # this place is a private git repository
never_commit = ["transcript*"]        # patterns that must stay out of git even so
also_read_schemas = []                # older record schemas to show in the same index
retention = ""                        # the retention class recorded with each record

[distil]                              # behaviour 2: the curated record
path = "docs/priv/comms"              # default: beside the raw copy, as takeaways.md
template = ""                         # optional path to a template the agent follows

[[knowledge]]                         # behaviour 3: what to tie back to, firmest first
path = "docs/decisions"
kind = "decision"                     # decision | spec | facts | questions | kb | plan | focus | research
                                      # | skill | notes
audience = "private"                  # private | shared | public
entrenched = true                     # only a proposal to the owner may change it

[people]
acquaint_project = "example"          # people are resolved by acquaint, never here

[gate]                                # behaviour 4: overrides of the default policy
max_asks = 5
ask_expiry_days = 7

[limits]                              # caps on what is filed; without them, none
item_bytes = 25_000_000               # one item, all its files together
person_items_per_day = 20             # new records of one `--who`; also person_bytes_per_day
bytes_per_day = 500_000_000           # of everybody together; also items_per_day

[lint]                                # overrides of ingest.lint.DEFAULT_SETTINGS
private_terms = ["Example Client"]    # names that must never appear in kind = "research"

[watch]                               # behaviour 5: what correspond follows for it
refs = ["github:example/demo"]
every = "2h"
```

```pycon
>>> p = Profile.from_dict({"name": "demo", "raw": {"path": "comms"}}, root="/tmp/hub")
>>> p.raw_path.as_posix(), p.raw.commit, p.knowledge
('/tmp/hub/comms', False, ())
```

### Functions

| [`find_profile`](_autosummary/ingest.profile.html.md#ingest.profile.find_profile)(name_or_path)   | The profile file for a name (`<profiles_dir>/<name>.toml`) or an existing path.                                |
|-------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|
| [`load_profile`](_autosummary/ingest.profile.html.md#ingest.profile.load_profile)(name_or_path)   | Load a profile by name or path (a [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile) is returned as is). |
| [`profiles_dir`](_autosummary/ingest.profile.html.md#ingest.profile.profiles_dir)()               | Where profiles are found by name: `$INGEST_PROFILES`, else `~/.config/ingest/profiles`.                        |

### Classes

| [`Knowledge`](_autosummary/ingest.profile.html.md#ingest.profile.Knowledge)(path[, kind, audience, ...])       | One place to tie back to: a folder or file, its kind, who reads it, how firm it is.   |
|-----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile)(name, root, raw[, distil_path, ...]) | One project's or person's ingest settings.                                            |
| [`RawPlace`](_autosummary/ingest.profile.html.md#ingest.profile.RawPlace)(path[, commit, never_commit, ...])  | Where verbatim copies go, and whether that place is a git repository to commit to.    |

### *class* ingest.profile.Knowledge(path, kind='notes', audience='private', entrenched=False, description='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One place to tie back to: a folder or file, its kind, who reads it, how firm it is.

### *class* ingest.profile.Profile(name, root, raw, distil_path='', template='', knowledge=(), acquaint_project='', gate=dict(), watch=dict(), lint=dict(), limits=Limits(item_bytes=None, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None), description='', source_file=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One project’s or person’s ingest settings. Build it with [`from_dict()`](_autosummary/ingest.profile.html.md#ingest.profile.Profile.from_dict) or [`load_profile()`](_autosummary/ingest.profile.html.md#ingest.profile.load_profile).

#### audience_of(target)

The audience of a target path: that of the knowledge entry holding it ([`knowledge_of()`](_autosummary/ingest.profile.html.md#ingest.profile.Profile.knowledge_of)), else private.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* distil_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

beside each raw copy).

* **Type:**
  Where curated records go (default

#### *classmethod* from_dict(data, `*`, root=None, source_file=None)

A profile from parsed TOML; `root` is used when the data has none.

* **Return type:**
  [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile)

#### knowledge_of(target, `*`, follow_links=True)

The knowledge entry that holds a target path, or None: of [`places_of()`](_autosummary/ingest.profile.html.md#ingest.profile.Profile.places_of), the one read most widely.

* **Return type:**
  [`Knowledge`](_autosummary/ingest.profile.html.md#ingest.profile.Knowledge) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### places_of(target, `*`, follow_links=True)

The knowledge entries that hold a target path, one for each way the path reaches a place.

As spelt (`..` resolved as text), the most specific entry holding it; with `follow_links`
(default) also the most specific holding the place the file system reaches (links followed,
`..` as the disk takes it, and a name spelt in another case where the disk ignores case).
A change there is seen from each of them, so the strictest of them decides who reads it.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Knowledge`](_autosummary/ingest.profile.html.md#ingest.profile.Knowledge), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### *property* raw_path *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

The folder that holds one sub-folder per record.

#### resolve(path)

A profile path made absolute against `root` (`~` expanded).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### *class* ingest.profile.RawPlace(path, commit=False, never_commit=(), also_read_schemas=(), retention='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Where verbatim copies go, and whether that place is a git repository to commit to.

#### may_commit(name)

Whether a file of this name may be committed (`commit` on, no `never_commit` match).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ingest.profile.find_profile(name_or_path)

The profile file for a name (`<profiles_dir>/<name>.toml`) or an existing path.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ingest.profile.load_profile(name_or_path)

Load a profile by name or path (a [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile) is returned as is).

* **Return type:**
  [`Profile`](_autosummary/ingest.profile.html.md#ingest.profile.Profile)

### ingest.profile.profiles_dir()

Where profiles are found by name: `$INGEST_PROFILES`, else `~/.config/ingest/profiles`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)


# _autosummary/ingest.record.html.md

# ingest.record

Accession: file an item verbatim, once, with its provenance and fixity.

The **record** of an item is a folder, `<YYYYMMDD>__<slug>/`, holding the item’s parts
exactly as they came and a `record.yaml` (schema `ingest.record/1`) that says where it
came from, when, a sha256 for every file (fixity, in the manner of BagIt’s
`manifest-sha256`), every edit made to the copy, and how far it has been integrated:

```yaml
schema: ingest.record/1
id: 20310304__menu-notes
integration: {status: none, into: [], outstanding: ""}
```

Filing is idempotent: the `key` of a record is the hash of its source and its content,
so filing the same item twice changes nothing but the note of when it came, and a changed item (an edited message, a
fuller transcript) becomes a new record that `supersedes` the old one. The record is
never edited after the fact except through [`set_status()`](_autosummary/ingest.record.html.md#ingest.record.set_status), [`add_edit()`](_autosummary/ingest.record.html.md#ingest.record.add_edit),
[`reopen()`](_autosummary/ingest.record.html.md#ingest.record.reopen) and a second arrival, which keep a dated trail.

A source may also **go back** to what it said before. The record of that content is then
put back among those to integrate, with a line in its `returned` (when, and `over`
which record), and the other one is superseded. An old payload sent again looks the same,
so only a date later than what the source said last decides it; when the dates cannot
tell, `Filed.in_doubt` is set and nothing changes ([`go_back()`](_autosummary/ingest.record.html.md#ingest.record.go_back) acts on a yes).
`last_said` keeps the dates of the last time the source said what a record holds, when
that was not the first time; `repeated`, when it last came again without a date.

The same bytes are filed once per place. An item from another source whose every file is
already held by one record adds a line to that record’s `received_again` and creates
nothing: whether to integrate it a second time is a question for the gate.

Records of another schema are read too when the profile lists it
(`[raw] also_read_schemas`), so a project’s older records share the index.

The store is a `MutableMapping` of `"<record id>/<file name>"` to bytes (seam
`store=`): by default a folder at the profile’s raw path; a `dict` in tests; any other
`MutableMapping` later, without touching this module.

```pycon
>>> store = {}
>>> from ingest.items import Item
>>> item = Item(source="fake:demo#1", parts={"note.md": "hello"}, title="Hello", sent="2031-03-04T10:00:00Z")
>>> r = file_item(item, store=store)
>>> r.created, r.record["id"], r.record["integration"]["status"]
(True, '20310304__hello', 'none')
>>> file_item(item, store=store).created   # idempotent
False
>>> sorted(store)
['20310304__hello/note.md', '20310304__hello/record.yaml']
```

### Module Attributes

| [`STATUSES`](_autosummary/ingest.record.html.md#ingest.record.STATUSES)   | takeaways written, or tie-back incomplete; integrated: takeaways and tie-back done (`outstanding` says what is left to act on).   |
|-------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`add_edit`](_autosummary/ingest.record.html.md#ingest.record.add_edit)(record_id, what, \*, store)            | Record a deviation of the copy from what was captured (a redaction, a display-name fix).                  |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| [`damaged`](_autosummary/ingest.record.html.md#ingest.record.damaged)(\*, store)                              | The folders of records that cannot be read, or that were not filed to the end, with what is wrong.        |
| [`date_of`](_autosummary/ingest.record.html.md#ingest.record.date_of)(record_id, \*, store)                   | The last of the dates that a record carries (`""`: none, or no record that can be read).                  |
| [`dated`](_autosummary/ingest.record.html.md#ingest.record.dated)(item)                                     | The last of the dates that `item` carries, as it is written there (`""`: none).                           |
| [`file_item`](_autosummary/ingest.record.html.md#ingest.record.file_item)(item, \*, store[, profile, ...])      | File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.              |
| [`folder_store`](_autosummary/ingest.record.html.md#ingest.record.folder_store)(path, \*[, delete_func])           | The default store: files under `path`, keys `"<record id>/<file>"`, folders made as needed.               |
| [`go_back`](_autosummary/ingest.record.html.md#ingest.record.go_back)(record_id, \*, store[, sent])           | Take it that the source of a record says again what that record holds, whatever it said last.             |
| [`is_older`](_autosummary/ingest.record.html.md#ingest.record.is_older)(date, than)                            | Whether `date` is surely before `than`; not when either is missing or cannot be read.                     |
| [`iter_records`](_autosummary/ingest.record.html.md#ingest.record.iter_records)(\*, store[, also_read])            | Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.        |
| [`read_record`](_autosummary/ingest.record.html.md#ingest.record.read_record)(record_id, \*, store)               | The parsed `record.yaml` of one record.                                                                   |
| [`reopen`](_autosummary/ingest.record.html.md#ingest.record.reopen)(record_id, why, \*, store)               | Put a record back among those to integrate, whatever became of it.                                        |
| [`said_last`](_autosummary/ingest.record.html.md#ingest.record.said_last)(ref, records)                         | Which of `records` holds what the source `ref` said last (`None` for an unknown source).                  |
| [`set_status`](_autosummary/ingest.record.html.md#ingest.record.set_status)(record_id, status, \*, store[, ...]) | Move a record's integration status, adding where it went and what is still outstanding.                   |
| [`taken_for_older`](_autosummary/ingest.record.html.md#ingest.record.taken_for_older)(records)                        | The records with a date that cannot be right, each with what may have been taken for older because of it. |
| [`verify`](_autosummary/ingest.record.html.md#ingest.record.verify)(record_id, \*, store)                    | Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).            |

### Classes

| [`Filed`](_autosummary/ingest.record.html.md#ingest.record.Filed)(record, created[, superseded, again, ...])   | The result of filing one item: the record, and whether this call created it.   |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|

### *class* ingest.record.Filed(record, created, superseded=None, again=None, in_doubt=None, older_than=None, kept_out=False, sent='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of filing one item: the record, and whether this call created it.

`again` is set when the item is a second copy of what `record` already holds: the
line of the record’s `received_again` that says where and when it came.

`superseded` is the record this one took the place of: with `created`, a change; without,
the source went back to what `record` holds. `in_doubt` is the record the source said
last, when the dates cannot tell going back from an old payload sent again, or from one that
was refused when it first came.

`older_than` is the record that stands, when this one was created from an older version
that came after it: it is superseded from the start.

#### *property* id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The record’s id (its folder name).

#### kept_out *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

it was refused when it first came, before that one; no date says so

* **Type:**
  with `older_than`

#### sent *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

the date the item has, for [`go_back()`](_autosummary/ingest.record.html.md#ingest.record.go_back)

* **Type:**
  with `in_doubt`

### ingest.record.STATUSES *= ('none', 'partial', 'integrated')*

takeaways written, or tie-back incomplete;
integrated: takeaways and tie-back done (`outstanding` says what is left to act on).

* **Type:**
  none
* **Type:**
  filed, nothing done yet; partial

### ingest.record.add_edit(record_id, what, `*`, store)

Record a deviation of the copy from what was captured (a redaction, a display-name fix).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.damaged(`*`, store)

The folders of records that cannot be read, or that were not filed to the end, with what is wrong.

```pycon
>>> store = {"20310304__a/record.yaml": b"", "20310304__b/a.md": b"x", "notes/a.md": b"y"}
>>> damaged(store=store)
{'20310304__a': 'its record.yaml is empty', '20310304__b': 'it has no record.yaml'}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.record.date_of(record_id, `*`, store)

The last of the dates that a record carries (`""`: none, or no record that can be read).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.record.dated(item)

The last of the dates that `item` carries, as it is written there (`""`: none).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.record.file_item(item, \*, store, profile='', absorbed_by='', title_visible=True, retention='', also_read=(), existing=None, beside=None, before_new=<function <lambda>>, came_first=<function <lambda>>)

File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.

`title_visible=False` keeps the item’s own words out of the record’s id and title (used
when some of its parts must stay out of git: a first line is content too). `retention`
names the profile’s retention class, recorded with the record. `existing` is the list of
records already in the store, when the caller files a batch (read once, appended to here).
`beside` are files that a new record’s folder must have before any of the item’s own is
there (a `.gitignore`); the record does not list them. `before_new` is called when the
item is to be a new record, before anything of it is written: what it raises keeps it out.
`came_first` says whether the item, by its key and its source, was kept out before that
source last said what a record holds, given when it said that again (`""`: it did not).

A changed item supersedes the earlier record of the same source, unless the source is
only a file name (`file:...`), which says nothing about identity.

Unless it is dated before what the source said last: an older version that came late is
filed as superseded already (`Filed.older_than`), as is one that was kept out when it
first came, before what the source said last: that one is in doubt too, since the source may
have gone back to it. Otherwise, when the dates cannot tell, what
came last is what the source says now.

An item from another source whose files one record already holds is not filed again: that
record is returned, with `Filed.again` set. (A known source that now holds what
another one does is a change to that source, so it is filed.)

An item that holds what its source said before, and not what it said last, is the source
going back when it is dated later, an old payload when it is dated earlier, and in doubt
otherwise (see [`Filed`](_autosummary/ingest.record.html.md#ingest.record.Filed)).

No record is ever written over, whatever is in the store, and no file is deleted: what a
run that was cut short began is taken up when the same item is filed again. But two runs
at once can each miss what the other files: let one at a time read `existing` and file,
as [`ingest.tools`](_autosummary/ingest.tools.html.md#module-ingest.tools) does.

* **Return type:**
  [`Filed`](_autosummary/ingest.record.html.md#ingest.record.Filed)

### ingest.record.folder_store(path, `*`, delete_func=None)

The default store: files under `path`, keys `"<record id>/<file>"`, folders made as needed.

`delete_func` deletes a file; by default it goes to the system’s trash.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

### ingest.record.go_back(record_id, `*`, store, sent='')

Take it that the source of a record says again what that record holds, whatever it said last.

It did after what it said before, so the date kept is the last of three: that one’s, the
record’s own, and `sent`, the date of the item that says it again.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.is_older(date, than)

Whether `date` is surely before `than`; not when either is missing or cannot be read.

```pycon
>>> is_older("2031-03-01", "2031-03-04T10:00:00Z"), is_older("2031-03-04", "2031-03-04T10:00:00Z")
(True, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ingest.record.iter_records(`*`, store, also_read=())

Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.record.read_record(record_id, `*`, store)

The parsed `record.yaml` of one record.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.reopen(record_id, why, `*`, store)

Put a record back among those to integrate, whatever became of it.

Where it went and what was outstanding are kept; `why` goes in its history.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.said_last(ref, records)

Which of `records` holds what the source `ref` said last (`None` for an unknown source).

That is another source’s record when that one had said the same, and what this one has a
record for is all older.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.record.set_status(record_id, status, `*`, store, into=(), outstanding=None)

Move a record’s integration status, adding where it went and what is still outstanding.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.taken_for_older(records)

The records with a date that cannot be right, each with what may have been taken for older because of it.

A date well after the moment it came is a mistake (2301 for 2031), and until then every
change of that source is taken for an older version, whatever that source says last by now.
Left out are those that somebody has integrated all the same, and those of a source that
has moved on since.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### ingest.record.verify(record_id, `*`, store)

Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).

An edit recorded with [`add_edit()`](_autosummary/ingest.record.html.md#ingest.record.add_edit) does not excuse a mismatch: an edited copy is
filed again, so the original’s hash keeps meaning the original.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ingest.report.html.md

# ingest.report

The two generated documents: the index (a guide to the raw material) and the digest of a run.

Both are generated, never edited by hand, so they cannot drift from the records.

- [`render_index()`](_autosummary/ingest.report.html.md#ingest.report.render_index): one table of every record of a profile: date, record, kind, title,
  integration status and what is outstanding, newest first; then the records still to
  integrate. Written as `INDEX.md` at the profile’s raw path.
- [`render_digest()`](_autosummary/ingest.report.html.md#ingest.report.render_digest): what one run did, for the owner, in the order he reads it: the
  asks (each with its recommendation and its default), then what was filed, what was
  done, what was told, and the asks that expired into their defaults.

```pycon
>>> rows = [{"id": "20310311__a", "title": "A", "kind": "message", "sent": "2031-03-11T10:00:00Z",
...          "integration": {"status": "none", "outstanding": ""}}]
>>> print(render_index(rows, profile="demo").splitlines()[0])
# Ingested material: demo
```

### Functions

| [`filing_state`](_autosummary/ingest.report.html.md#ingest.report.filing_state)(filed)                      | What filing one item did, in the words of the digest and of the command's output.    |
|-------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`pending`](_autosummary/ingest.report.html.md#ingest.report.pending)(records, \*[, schema])           | Records of this schema not yet integrated and not superseded, oldest first.          |
| [`render_digest`](_autosummary/ingest.report.html.md#ingest.report.render_digest)(\*, profile[, filed, ...]) | The owner's digest of one run, as markdown: asks first, then what was done and told. |
| [`render_index`](_autosummary/ingest.report.html.md#ingest.report.render_index)(records, \*, profile)       | The guide to the raw material of one profile, as markdown.                           |

### ingest.report.filing_state(filed)

What filing one item did, in the words of the digest and of the command’s output.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.report.pending(records, `*`, schema='ingest.record/1')

Records of this schema not yet integrated and not superseded, oldest first.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.report.render_digest(`*`, profile, filed=(), decisions=(), expired=(), when='')

The owner’s digest of one run, as markdown: asks first, then what was done and told.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.report.render_index(records, `*`, profile)

The guide to the raw material of one profile, as markdown.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/ingest.state.html.md

# ingest.state

The asks ledger: questions put to the owner, kept so none is asked twice and none stays open forever.

One JSON document per profile, under the data root (`$INGEST_DATA_DIR`, else
`~/.local/share/ingest`): `<root>/<profile>/asks.json`, mapping an ask’s key to its
proposal, the record it came from, when it was asked, when it expires, and its state
(`open`, `answered`, `expired`). The ledger is a `MutableMapping` (seam
`asks=`); a `dict` in tests.

```pycon
>>> asks = {}
>>> from ingest.gate import Proposal
>>> p = Proposal(verb="contradicts", target="d.md", summary="x", target_kind="decision")
>>> open_ask(p, record_id="20310311__x", asks=asks, expiry_days=7, now="2031-03-14T00:00:00Z")["expires"]
'2031-03-21T00:00:00Z'
>>> [a["state"] for a in expire_asks(asks=asks, now="2031-03-22T00:00:00Z")]
['expired']
```

### Functions

| [`one_at_a_time`](_autosummary/ingest.state.html.md#ingest.state.one_at_a_time)(place)                         | Let one run at a time, on this machine, read and change what is in the folder `place`; others wait.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| [`answer_ask`](_autosummary/ingest.state.html.md#ingest.state.answer_ask)(key, answer, \*, asks)            | Close an ask with the owner's answer.                                                                 |
| [`data_root`](_autosummary/ingest.state.html.md#ingest.state.data_root)()                                  | The package's state folder: `$INGEST_DATA_DIR`, else `~/.local/share/ingest`.                         |
| [`expire_asks`](_autosummary/ingest.state.html.md#ingest.state.expire_asks)(\*, asks[, now])                 | Resolve every open ask past its expiry to its default; return the ones resolved now.                  |
| [`open_ask`](_autosummary/ingest.state.html.md#ingest.state.open_ask)(proposal, \*, record_id, asks, ...) | Record an ask as open (a no-op returning the existing entry when its key is already open).            |
| [`open_keys`](_autosummary/ingest.state.html.md#ingest.state.open_keys)(asks)                              | The keys of asks still open.                                                                          |

### Classes

| [`JsonFile`](_autosummary/ingest.state.html.md#ingest.state.JsonFile)(path)   | A `MutableMapping` kept as one JSON file, written whole on every change.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------------|

### *class* ingest.state.JsonFile(path)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

A `MutableMapping` kept as one JSON file, written whole on every change.

A change is made to the file as it is then, not as it was when it was first read, so two
that write different keys keep each other’s.

```pycon
>>> import tempfile
>>> path = Path(tempfile.mkdtemp()) / "asks.json"
>>> one, two = JsonFile(path), JsonFile(path)
>>> one["a"], two["b"] = 1, 2
>>> dict(JsonFile(path))
{'a': 1, 'b': 2}
```

### ingest.state.answer_ask(key, answer, `*`, asks)

Close an ask with the owner’s answer.

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.state.data_root()

The package’s state folder: `$INGEST_DATA_DIR`, else `~/.local/share/ingest`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ingest.state.expire_asks(`*`, asks, now=None)

Resolve every open ask past its expiry to its default; return the ones resolved now.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.state.one_at_a_time(place)

Let one run at a time, on this machine, read and change what is in the folder `place`; others wait.

The lock is in the state folder, not in `place`, which may be under git. Where the state
folder cannot be written the work goes on without it. Not to be nested.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`None`](https://docs.python.org/3/builtins/constants.html#None)]

### ingest.state.open_ask(proposal, `*`, record_id, asks, expiry_days, now=None)

Record an ask as open (a no-op returning the existing entry when its key is already open).

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.state.open_keys(asks)

The keys of asks still open.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/ingest.tools.html.md

# ingest.tools

The single source of truth for every surface: plain functions, flat arguments in, JSON-ready dicts out.

The CLI is `cw` over [`TOOLS`](_autosummary/ingest.tools.html.md#ingest.tools.TOOLS); the shipped skill describes these verbs. Each result
carries `ok` and a one-line `summary`; longer output is in `text`. Library code that
wants objects uses [`ingest.record`](_autosummary/ingest.record.html.md#module-ingest.record), [`ingest.gate`](_autosummary/ingest.gate.html.md#module-ingest.gate) and [`ingest.report`](_autosummary/ingest.report.html.md#module-ingest.report).

The deterministic half of ingesting lives here: filing (`file`, `take`), the guide
(`index`, `pending`, `status`, `verify`), the count of what came in (`usage`), what an
app’s users sent (`uploads`, `take_uploads`), the gate (`gate`, `asks`,
`answer`), the knowledge base’s lint (`lint`) and the plan for watching channels
(`watch_plan`). The other half, reading the material and tying it back, is an agent’s,
following the shipped `ingest` skill.

### Module Attributes

| [`TOOLS`](_autosummary/ingest.tools.html.md#ingest.tools.TOOLS)   | Every operation, in the order the CLI lists them.   |
|----------------------------------------------------------|-----------------------------------------------------|

### Functions

| [`answer`](_autosummary/ingest.tools.html.md#ingest.tools.answer)(key, reply, profile)                     | Close an ask with the owner's answer (the agent then acts on it).                                               |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`asks`](_autosummary/ingest.tools.html.md#ingest.tools.asks)(profile, \*[, all])                        | The asks waiting for the owner (with `all`, every ask, answered and expired included).                          |
| [`edit`](_autosummary/ingest.tools.html.md#ingest.tools.edit)(record, what, profile)                     | Record a deviation of the filed copy from what was captured (a redaction, a display-name fix), with its reason. |
| [`file`](_autosummary/ingest.tools.html.md#ingest.tools.file)(path, profile, \*[, kind, title, ...])     | File a file, or every file of a folder, verbatim as one record of the profile (idempotent).                     |
| [`gate`](_autosummary/ingest.tools.html.md#ingest.tools.gate)(findings, profile, \*[, record, write])    | Classify a tie-back's proposals into act / digest / ask, and write the run's digest.                            |
| [`index`](_autosummary/ingest.tools.html.md#ingest.tools.index)(profile)                                  | Regenerate the profile's INDEX.md, the guide to its raw material.                                               |
| [`lint`](_autosummary/ingest.tools.html.md#ingest.tools.lint)(profile)                                   | Check the knowledge base against its registers: stale, unsourced and misplaced claims, as proposals.            |
| [`pending`](_autosummary/ingest.tools.html.md#ingest.tools.pending)(profile)                                | The records not yet integrated, oldest first, with what is outstanding.                                         |
| [`profiles`](_autosummary/ingest.tools.html.md#ingest.tools.profiles)()                                      | The profiles found by name, and where.                                                                          |
| [`show`](_autosummary/ingest.tools.html.md#ingest.tools.show)(profile)                                   | The profile as ingest reads it: where raw copies go, what is tied back to (firmest first), who reads what.      |
| [`status`](_autosummary/ingest.tools.html.md#ingest.tools.status)(record, state, profile, \*[, into, ...]) | Set a record's integration status (none, partial, integrated), where it went (comma-separated), what is left.   |
| [`take`](_autosummary/ingest.tools.html.md#ingest.tools.take)(profile, \*[, payload, one, title, ...])   | File every message of a correspond payload (JSON; `-` reads stdin), each as a record, or with `one` all as one. |
| [`take_uploads`](_autosummary/ingest.tools.html.md#ingest.tools.take_uploads)(profile, \*[, queue, absorbed_by]) | File each upload that waits, verbatim, as a record of the profile, noting who sent it.                          |
| [`upload_queue`](_autosummary/ingest.tools.html.md#ingest.tools.upload_queue)(profile[, queue])                  | Where the uploads for a profile wait: `queue` (a folder, or a store), else a folder in its state folder.        |
| [`uploads`](_autosummary/ingest.tools.html.md#ingest.tools.uploads)(profile, \*[, queue])                   | What an app's users sent that waits to be filed, oldest first (`take-uploads` files it).                        |
| [`usage`](_autosummary/ingest.tools.html.md#ingest.tools.usage)(profile, \*[, since, dismiss])            | Count what came in, from the event log: received, duplicate, refused, failed, integrated, by who sent it.       |
| [`verify`](_autosummary/ingest.tools.html.md#ingest.tools.verify)(profile)                                 | Fixity check of every record: files whose bytes no longer match the hash taken when filed.                      |
| [`watch_plan`](_autosummary/ingest.tools.html.md#ingest.tools.watch_plan)(profile)                             | The correspond and whenthen commands that make the profile's channels watched (printed, not run).               |

### ingest.tools.TOOLS *= (<function file>, <function take>, <function uploads>, <function take_uploads>, <function index>, <function pending>, <function status>, <function usage>, <function edit>, <function verify>, <function lint>, <function gate>, <function asks>, <function answer>, <function watch_plan>, <function show>, <function profiles>)*

Every operation, in the order the CLI lists them.

### ingest.tools.answer(key, reply, profile)

Close an ask with the owner’s answer (the agent then acts on it).

Whether to integrate a copy again, or whether a source changed back, is acted on here, so
the reply is “yes” (the record goes back among those to integrate) or “no”, alone or before
a comma, a stop or a dash; any other leaves the ask open. A yes may correct an earlier no.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.asks(profile, `*`, all=False)

The asks waiting for the owner (with `all`, every ask, answered and expired included).

Asks past their expiry resolve to their default here too, and are told in a digest saved under the data root.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.edit(record, what, profile)

Record a deviation of the filed copy from what was captured (a redaction, a display-name fix), with its reason.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.file(path, profile, `*`, kind='document', title='', source='', sent='', authors='', url='', absorbed_by='', who='')

File a file, or every file of a folder, verbatim as one record of the profile (idempotent).

Only a folder’s own files are filed: its sub-folders are not read, and `left_out` names them.

Files that one record already holds are not filed again: the record notes that they came
again, and an ask says so (integrate them a second time? by default, no).

`source` is where it came from (a correspond reference, a URL, a Drive id); `sent`
when it was sent or held (ISO 8601); `authors` comma-separated handles. `who` sent it
in, for the event log (the user of an app, by the app’s id).
More than the profile’s `[limits] item_bytes` is refused before it is read (`error_kind`
`too_large`). A new item over what may come in on a day is refused too: `over_quota`
when another day would take it, `refused` when none would.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.gate(findings, profile, `*`, record='', write=True)

Classify a tie-back’s proposals into act / digest / ask, and write the run’s digest.

`findings` is JSON text or a JSON file: a list of proposals, or `{"record": ..., "proposals": [...]}`.
What the profile knows about each target (its kind, who reads it, whether it is
entrenched) is filled in before the gate decides, keeping whichever is stricter.
Asks are recorded in the profile’s asks ledger (so none is asked twice) and expired ones
resolve to their default. With `write` (default), the digest is saved under the data root;
without it, nothing is written: the asks ledger is left as it is, and the digest only shows what a run would do.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.index(profile)

Regenerate the profile’s INDEX.md, the guide to its raw material.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.lint(profile)

Check the knowledge base against its registers: stale, unsourced and misplaced claims, as proposals.

Reads the profile’s `facts` and `questions` targets, and compares every other page with
them (see [`ingest.lint`](_autosummary/ingest.lint.html.md#module-ingest.lint)). Nothing is written. The result has the shape `gate` takes;
a proposal about a sentence is a `candidate`, to be read before it is acted on. A register
or research folder that is missing or cannot be read is an error, never a clean result.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.pending(profile)

The records not yet integrated, oldest first, with what is outstanding.

Names too a record whose date cannot be right, when changes that came since were taken for
older versions of it because of that date.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.profiles()

The profiles found by name, and where.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.show(profile)

The profile as ingest reads it: where raw copies go, what is tied back to (firmest first), who reads what.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.status(record, state, profile, `*`, into='', outstanding=None)

Set a record’s integration status (none, partial, integrated), where it went (comma-separated), what is left.

What was left stays noted when `outstanding` is not given; an empty one clears it.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.take(profile, `*`, payload='', one=False, title='', absorbed_by='', who='')

File every message of a correspond payload (JSON; `-` reads stdin), each as a record, or with `one` all as one.

`one` files the messages as a single thread record (a multi-part message, a whole
thread), titled `title`. The payload is a rule command’s (`{"rule", "items"}`) or
`correspond read --json`’s (`{"messages"}`).

This is the `command` of a correspond processing rule: `correspond set-rule
<name> ... --command "ingest take <profile>"`. Exit status 0 settles the items. One over
the profile’s `[limits] item_bytes` is refused, and settled too: it would be refused each
time. A rule’s runner shows nothing of a run that ends well, so `pending` counts what was
refused and `usage` names it; when that log cannot be written the run fails instead. It
fails too for an item that another day would take (`over_quota`): the rule gives it again.
`who` sent them in, for the event log.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.take_uploads(profile, `*`, queue='', absorbed_by='')

File each upload that waits, verbatim, as a record of the profile, noting who sent it.

Somebody starts this; the route that takes uploads never does. An upload that is filed
leaves the queue. One that is not stays, is named, and is tried again the next time. The
caps of a day held when it was sent, so they are not applied again here; `item_bytes` is.
`queue` is the folder the app keeps uploads in, when it is not the profile’s own.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.upload_queue(profile, queue='')

Where the uploads for a profile wait: `queue` (a folder, or a store), else a folder in its state folder.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

### ingest.tools.uploads(profile, `*`, queue='')

What an app’s users sent that waits to be filed, oldest first (`take-uploads` files it).

`queue` is the folder the app keeps uploads in, when it is not the profile’s own.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.usage(profile, `*`, since='', dismiss='')

Count what came in, from the event log: received, duplicate, refused, failed, integrated, by who sent it.

`since` is a date or a time (`2031-03-04`, `2031-03-04T09:30:00Z`). Names what was
refused until it comes in from the same sender, or `dismiss` names its source, once it is
settled otherwise.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.verify(profile)

Fixity check of every record: files whose bytes no longer match the hash taken when filed.

Names too the folders whose record cannot be read or is missing, which nothing else shows.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.tools.watch_plan(profile)

The correspond and whenthen commands that make the profile’s channels watched (printed, not run).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]


# _autosummary/ingest.uploads.html.md

# ingest.uploads

Uploads that wait for a job: what an app’s users send is kept here until somebody files it.

A web request must not file anything itself: that reads the whole raw place, may ask GitHub
whether the place is private, and can take a while. So an upload is checked, stored once and
*waits* ([`accept()`](_autosummary/ingest.uploads.html.md#ingest.uploads.accept)); a job that a person starts, `ingest take-uploads`
([`ingest.tools.take_uploads()`](_autosummary/ingest.tools.html.md#ingest.tools.take_uploads)), files what waits ([`waiting()`](_autosummary/ingest.uploads.html.md#ingest.uploads.waiting), [`item_of()`](_autosummary/ingest.uploads.html.md#ingest.uploads.item_of), [`settle()`](_autosummary/ingest.uploads.html.md#ingest.uploads.settle)).
Nothing here starts that job, signs anyone in or speaks HTTP: the route is `ingest.web`.

**The queue** (seam `queue=`) is a `MutableMapping` of bytes: a folder by default
([`folder_queue()`](_autosummary/ingest.uploads.html.md#ingest.uploads.folder_queue)), a `dict` in tests, or another store that both the app and the job
reach. It has three kinds of key, so that no request reads more than a few of them:

- `content/<person>/<sha256>`: the bytes. **An upload waits as long as its content is
  there**; the job takes that away, and changes nothing else. Taking it away by hand is how
  to settle an upload that is not to be filed: the same bytes do not wait again after that.
- `people/<person>.json`: what that person sent, waiting or taken. It is how the same bytes
  are known again.
- `days/<day>.json`: what came in on a day, which its caps are counted from.

One that cannot be read counts as empty. Two uploads at once must not both be the last one
allowed, nor write one of these over the other’s: `lock=` keeps them apart. By default it
holds for every process of the machine when the queue is a folder, and for one process
otherwise: an app that runs as several processes over another store passes a lock of its own, one
that can be entered again and again.

**Stored once** means once for each person: the same bytes under any name, on any day, are
the upload that is there already. That another person sent them too is not said, since it
would tell what others have; filing finds that out.

**What may come in** is checked on the bytes, not on what the sender says of them. A file’s
name must end in one of [`TYPES`](_autosummary/ingest.uploads.html.md#ingest.uploads.TYPES), and its bytes must be of that type. The caps are the
profile’s `[limits]` ([`ingest.intake.Limits`](_autosummary/ingest.intake.html.md#ingest.intake.Limits)), and [`UPLOAD_LIMITS`](_autosummary/ingest.uploads.html.md#ingest.uploads.UPLOAD_LIMITS) for those it
does not give: an open door always has every cap. Those of a day are in UTC.

```pycon
>>> queue = {}
>>> menu, is_new = accept(b"%PDF-1.7 menu", name="menu.pdf", who="ada", queue=queue)
>>> is_new, menu["state"], accept(b"%PDF-1.7 menu", name="again.pdf", who="ada", queue=queue)[1]
(True, 'waiting', False)
>>> [u["name"] for u in uploads_of("ada", queue=queue)], uploads_of("bob", queue=queue)
(['menu.pdf'], [])
```

### Module Attributes

| [`TYPES`](_autosummary/ingest.uploads.html.md#ingest.uploads.TYPES)         | the ending of a file's name, and whether bytes are of that type.               |
|----------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`UPLOAD_LIMITS`](_autosummary/ingest.uploads.html.md#ingest.uploads.UPLOAD_LIMITS) | The caps of an open door, for those that a profile's `[limits]` does not give. |

### Functions

| [`accept`](_autosummary/ingest.uploads.html.md#ingest.uploads.accept)(data, \*, name, who, queue[, limits, ...])   | Store what `who` sent, to wait for a job: the upload, and whether it is new.                                                       |
|------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`check_name`](_autosummary/ingest.uploads.html.md#ingest.uploads.check_name)(name, \*[, types])                       | The name to show an upload by; [`WrongUpload`](_autosummary/ingest.uploads.html.md#ingest.uploads.WrongUpload) when its ending is not one of `types`. |
| [`folder_queue`](_autosummary/ingest.uploads.html.md#ingest.uploads.folder_queue)(path)                                  | The default queue: a folder, made if need be, that its owner alone can open.                                                       |
| [`item_of`](_autosummary/ingest.uploads.html.md#ingest.uploads.item_of)(entry, \*, queue)                           | An upload as the item to file; `None` when it waits no more.                                                                       |
| [`settle`](_autosummary/ingest.uploads.html.md#ingest.uploads.settle)(entry, \*, queue)                            | Take the content of an upload out of the queue: it is filed, or not to be.                                                         |
| [`upload_limits`](_autosummary/ingest.uploads.html.md#ingest.uploads.upload_limits)([limits])                             | The caps `limits`, and those of [`UPLOAD_LIMITS`](_autosummary/ingest.uploads.html.md#ingest.uploads.UPLOAD_LIMITS) where it has none.                  |
| [`unreadable`](_autosummary/ingest.uploads.html.md#ingest.uploads.unreadable)(queue)                                   | The folders of a folder queue's contents that may not be listed, as keys (`content/<person>`).                                     |
| [`uploads_of`](_autosummary/ingest.uploads.html.md#ingest.uploads.uploads_of)(who, \*, queue[, last])                  | The `last` files that one person sent, oldest first: each `waiting`, or `taken` by the job.                                        |
| [`waiting`](_autosummary/ingest.uploads.html.md#ingest.uploads.waiting)(queue)                                      | What waits to be filed, of everybody, oldest first; and the keys of contents that nobody's list has.                               |

### Exceptions

| [`WrongUpload`](_autosummary/ingest.uploads.html.md#ingest.uploads.WrongUpload)   | A file that is not taken for what it is: its name, its type, or that it is empty.   |
|----------------------------------------------------------------|-------------------------------------------------------------------------------------|

### ingest.uploads.TYPES *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[bytes](https://docs.python.org/3/builtins/stdtypes.html#bytes)], [bool](https://docs.python.org/3/builtins/functions.html#bool)]]* *= {'csv': <function \_is_text>, 'jpeg': <function \_starts.<locals>.<lambda>>, 'jpg': <function \_starts.<locals>.<lambda>>, 'md': <function \_is_text>, 'pdf': <function \_starts.<locals>.<lambda>>, 'png': <function \_starts.<locals>.<lambda>>, 'txt': <function \_is_text>, 'webp': <function <lambda>>}*

the ending of a file’s name, and whether bytes are of that type. A check
tells what a file is, not that it is harmless. Pass another mapping as `types=` to take
other files.

* **Type:**
  What may be sent

### ingest.uploads.UPLOAD_LIMITS *= Limits(item_bytes=25000000, person_items_per_day=20, person_bytes_per_day=100000000, items_per_day=500, bytes_per_day=2000000000)*

The caps of an open door, for those that a profile’s `[limits]` does not give.

### *exception* ingest.uploads.WrongUpload

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

A file that is not taken for what it is: its name, its type, or that it is empty.

### ingest.uploads.accept(data, \*, name, who, queue, limits=Limits(item_bytes=25000000, person_items_per_day=20, person_bytes_per_day=100000000, items_per_day=500, bytes_per_day=2000000000), types={'csv': <function \_is_text>, 'jpeg': <function \_starts.<locals>.<lambda>>, 'jpg': <function \_starts.<locals>.<lambda>>, 'md': <function \_is_text>, 'pdf': <function \_starts.<locals>.<lambda>>, 'png': <function \_starts.<locals>.<lambda>>, 'txt': <function \_is_text>, 'webp': <function <lambda>>}, lock=None)

Store what `who` sent, to wait for a job: the upload, and whether it is new.

`who` is the app’s own id of a person it has signed in. Raises [`WrongUpload`](_autosummary/ingest.uploads.html.md#ingest.uploads.WrongUpload),
[`ingest.items.TooLarge`](_autosummary/ingest.items.html.md#ingest.items.TooLarge) or [`ingest.items.OverQuota`](_autosummary/ingest.intake.html.md#ingest.intake.OverQuota), and stores nothing then.
What the person sent before is returned as it is, whatever the caps; sent again while it
waits, it mends a content that was damaged.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ingest.uploads.check_name(name, \*, types={'csv': <function \_is_text>, 'jpeg': <function \_starts.<locals>.<lambda>>, 'jpg': <function \_starts.<locals>.<lambda>>, 'md': <function \_is_text>, 'pdf': <function \_starts.<locals>.<lambda>>, 'png': <function \_starts.<locals>.<lambda>>, 'txt': <function \_is_text>, 'webp': <function <lambda>>})

The name to show an upload by; [`WrongUpload`](_autosummary/ingest.uploads.html.md#ingest.uploads.WrongUpload) when its ending is not one of `types`.

Only the last part of a path is kept, in letters, digits and plain punctuation. It is a
title, never the name of a file: whoever sent it chose it.

```pycon
>>> check_name("../../C:/menus/Été 2031?.PDF"), check_name(".pdf")
('Été 2031_.pdf', 'upload.pdf')
>>> check_name("menu.pdf.exe")
Traceback (most recent call last):
...
ingest.uploads.WrongUpload: a file's name must end in one of: .pdf, .png, .jpg, .jpeg, .webp, .txt, .md, .csv
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.uploads.folder_queue(path)

The default queue: a folder, made if need be, that its owner alone can open.

What is taken from it is deleted, and does not go to the system’s trash.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

### ingest.uploads.item_of(entry, `*`, queue)

An upload as the item to file; `None` when it waits no more.

The file is `upload.<ending>`, since the name was the sender’s to choose: it is the title.
A profile’s `never_commit` looks at the name shown and at the name as it was sent.
`ValueError` when the content is not what was sent.

* **Return type:**
  [`Item`](_autosummary/ingest.items.html.md#ingest.items.Item) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.uploads.settle(entry, `*`, queue)

Take the content of an upload out of the queue: it is filed, or not to be. Twice is as once.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.uploads.unreadable(queue)

The folders of a folder queue’s contents that may not be listed, as keys (`content/<person>`).

Its uploads are not seen, since a store passes over what it may not read: an app that runs
as another user, with a strict umask, makes such folders. Nothing for a queue that is no folder.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.uploads.upload_limits(limits=Limits(item_bytes=None, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None))

The caps `limits`, and those of [`UPLOAD_LIMITS`](_autosummary/ingest.uploads.html.md#ingest.uploads.UPLOAD_LIMITS) where it has none.

```pycon
>>> upload_limits(Limits(person_items_per_day=3)).person_items_per_day, upload_limits().item_bytes
(3, 25000000)
```

* **Return type:**
  [`Limits`](_autosummary/ingest.intake.html.md#ingest.intake.Limits)

### ingest.uploads.uploads_of(who, `*`, queue, last=100)

The `last` files that one person sent, oldest first: each `waiting`, or `taken` by the job.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.uploads.waiting(queue)

What waits to be filed, of everybody, oldest first; and the keys of contents that nobody’s list has.

Such a content is one whose sender’s list was damaged, or that was cut short as it came:
when it is sent again, it is there.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]


# ai-agents.html.md

# For AI agents

`ingest` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `ingest`

Absorb what arrives for a project (a message, an email, a thread, meeting notes, a transcript, a shared doc, an issue) into its records and knowledge. Use on “absorb this”, “ingest this”, “integrate this”, “process this (the usual way)”, “file this away”, “look up this email and absorb it”, “put this meeting somewhere”, “what have we not integrated”, “did we ever integrate that call”, when a correspond rule queues messages for a project, and to set up a project’s ingest profile or schedule its channels. Files it verbatim with provenance (`ingest file` / `ingest take`), writes takeaways from the fullest source, ties each claim back to decisions, plans, the knowledge base and skills (contradictions, nuances, enhancements), applies what is private and reversible, and puts the rest to the owner once, in one digest. Not for books, papers or research reports (tomes-ingest), a person’s own record (acquaint-digest), or only reading messages (correspond).

```bash
gh skill install thorwhalen/ingest ingest --agent claude-code
```

Source: [`ingest/data/skills/ingest`](https://github.com/thorwhalen/ingest/tree/HEAD/ingest/data/skills/ingest) (bundled with the pip package).

The bundled skills are also on disk after `pip install ingest`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Instruction files

Files agents read before working in this repository.

- [`.claude/CLAUDE.md`](https://github.com/thorwhalen/ingest/tree/HEAD/.claude/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://thorwhalen.github.io/ingest/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`ingest.md`](https://thorwhalen.github.io/ingest/ingest.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://thorwhalen.github.io/ingest/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-29 08:13 UTC** from commit 7953528 on branch main, for **ingest 0.0.25** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 7953528146f1969ee8aab60b54174007d4c591c2 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 52479278125                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 7953528146f1969ee8aab60b54174007d4c591c2 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme pydata_sphinx_theme) |
| accent        | #87356b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.25, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 7953528146f1969ee8aab60b54174007d4c591c2
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


