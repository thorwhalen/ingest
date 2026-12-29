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

| [`decide`](#ingest.decide)(proposals, \*[, overrides, asked, ...])   | Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.                                                                         |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`file_item`](#ingest.file_item)(item, \*, store[, profile, ...])       | File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.                                                               |
| [`items_from_payload`](#ingest.items_from_payload)(payload)                      | Items from a correspond rule command's payload (`{"rule", "items"}`), `correspond read --json` (`{"messages"}`), a list of work items or messages, or one. |
| [`iter_records`](#ingest.iter_records)(\*, store[, also_read])             | Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.                                                         |
| [`load_profile`](#ingest.load_profile)(name_or_path)                       | Load a profile by name or path (a [`Profile`](#ingest.Profile) is returned as is).                                             |
| [`render_digest`](#ingest.render_digest)(\*, profile[, filed, ...])         | The owner's digest of one run, as markdown: asks first, then what was done and told.                                                                       |
| [`render_index`](#ingest.render_index)(records, \*, profile)               | The guide to the raw material of one profile, as markdown.                                                                                                 |
| [`set_status`](#ingest.set_status)(record_id, status, \*, store[, ...])  | Move a record's integration status, adding where it went and what is still outstanding.                                                                    |
| [`verify`](#ingest.verify)(record_id, \*, store)                     | Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).                                                             |

### Classes

| [`Decision`](#ingest.Decision)(proposal, mode, reason[, priority, ...])   | A proposal with its mode and the reason for it.       |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| [`Item`](#ingest.Item)(source, parts[, kind, title, sent, ...])       | One incoming object, its parts verbatim.              |
| [`Profile`](#ingest.Profile)(name, root, raw[, distil_path, ...])        | One project's or person's ingest settings.            |
| [`Proposal`](#ingest.Proposal)(verb, target, summary[, ...])              | One change the new material suggests to what we hold. |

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
  [`Item`](ingest.items.html.md#ingest.items.Item)

#### *classmethod* from_path(path, `*`, kind='document', title=None, source=None, sent=None, authors=(), url=None, max_bytes=None)

An item from a file, or from every file of a folder (one level: its sub-folders, named by
`sub_folders()`, are not read; hidden files skipped).

`TooLarge` when they weigh more than `max_bytes` together, before any is read;
a file that grows meanwhile is not read further than that.

* **Return type:**
  [`Item`](ingest.items.html.md#ingest.items.Item)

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

One project’s or person’s ingest settings. Build it with [`from_dict()`](#ingest.Profile.from_dict) or [`load_profile()`](#ingest.load_profile).

#### audience_of(target)

The audience of a target path: that of the knowledge entry holding it ([`knowledge_of()`](#ingest.Profile.knowledge_of)), else private.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* distil_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

beside each raw copy).

* **Type:**
  Where curated records go (default

#### *classmethod* from_dict(data, `*`, root=None, source_file=None)

A profile from parsed TOML; `root` is used when the data has none.

* **Return type:**
  [`Profile`](ingest.profile.html.md#ingest.profile.Profile)

#### knowledge_of(target, `*`, follow_links=True)

The knowledge entry that holds a target path, or None: of [`places_of()`](#ingest.Profile.places_of), the one read most widely.

* **Return type:**
  [`Knowledge`](ingest.profile.html.md#ingest.profile.Knowledge) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### places_of(target, `*`, follow_links=True)

The knowledge entries that hold a target path, one for each way the path reaches a place.

As spelt (`..` resolved as text), the most specific entry holding it; with `follow_links`
(default) also the most specific holding the place the file system reaches (links followed,
`..` as the disk takes it, and a name spelt in another case where the disk ignores case).
A change there is seen from each of them, so the strictest of them decides who reads it.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Knowledge`](ingest.profile.html.md#ingest.profile.Knowledge), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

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
  [`Proposal`](ingest.gate.html.md#ingest.gate.Proposal)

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
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Decision`](ingest.gate.html.md#ingest.gate.Decision)]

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
as [`ingest.tools`](ingest.tools.html.md#module-ingest.tools) does.

* **Return type:**
  [`Filed`](ingest.record.html.md#ingest.record.Filed)

### ingest.items_from_payload(payload)

Items from a correspond rule command’s payload (`{"rule", "items"}`), `correspond read --json`
(`{"messages"}`), a list of work items or messages, or one.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Item`](ingest.items.html.md#ingest.items.Item)]

### ingest.iter_records(`*`, store, also_read=())

Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### ingest.load_profile(name_or_path)

Load a profile by name or path (a [`Profile`](#ingest.Profile) is returned as is).

* **Return type:**
  [`Profile`](ingest.profile.html.md#ingest.profile.Profile)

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

| [`gate`](ingest.gate.html.md#module-ingest.gate)       | The gate: which proposals are done now, which are told in the digest, which wait for the owner.         |
|--------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| [`guard`](ingest.guard.html.md#module-ingest.guard)     | Guards that keep verbatim material out of places it must not reach.                                     |
| [`intake`](ingest.intake.html.md#module-ingest.intake)   | Intake: how much one item may weigh, how much may come in a day, and the log of what came in.           |
| [`items`](ingest.items.html.md#module-ingest.items)     | Items: whatever arrives, normalised before it is filed.                                                 |
| [`kb`](ingest.kb.html.md#module-ingest.kb)           | Read a knowledge base: the rows of its registers, and the sentences of the pages written from them.     |
| [`lint`](ingest.lint.html.md#module-ingest.lint)       | Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.            |
| [`profile`](ingest.profile.html.md#module-ingest.profile) | Profiles: where one project's (or person's) material goes, and what it is checked against.              |
| [`record`](ingest.record.html.md#module-ingest.record)   | Accession: file an item verbatim, once, with its provenance and fixity.                                 |
| [`report`](ingest.report.html.md#module-ingest.report)   | The two generated documents: the index (a guide to the raw material) and the digest of a run.           |
| [`state`](ingest.state.html.md#module-ingest.state)     | The asks ledger: questions put to the owner, kept so none is asked twice and none stays open forever.   |
| [`tools`](ingest.tools.html.md#module-ingest.tools)     | The single source of truth for every surface: plain functions, flat arguments in, JSON-ready dicts out. |
| [`uploads`](ingest.uploads.html.md#module-ingest.uploads) | Uploads that wait for a job: what an app's users send is kept here until somebody files it.             |
