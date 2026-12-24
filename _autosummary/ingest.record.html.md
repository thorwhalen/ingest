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
never edited after the fact except through [`set_status()`](#ingest.record.set_status), [`add_edit()`](#ingest.record.add_edit),
[`reopen()`](#ingest.record.reopen) and a second arrival, which keep a dated trail.

A source may also **go back** to what it said before. The record of that content is then
put back among those to integrate, with a line in its `returned` (when, and `over`
which record), and the other one is superseded. An old payload sent again looks the same,
so only a date later than what the source said last decides it; when the dates cannot
tell, `Filed.in_doubt` is set and nothing changes ([`go_back()`](#ingest.record.go_back) acts on a yes).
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

| [`STATUSES`](#ingest.record.STATUSES)   | takeaways written, or tie-back incomplete; integrated: takeaways and tie-back done (`outstanding` says what is left to act on).   |
|-------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------|

### Functions

| [`add_edit`](#ingest.record.add_edit)(record_id, what, \*, store)            | Record a deviation of the copy from what was captured (a redaction, a display-name fix).                  |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| [`damaged`](#ingest.record.damaged)(\*, store)                              | The folders of records that cannot be read, or that were not filed to the end, with what is wrong.        |
| [`date_of`](#ingest.record.date_of)(record_id, \*, store)                   | The last of the dates that a record carries (`""`: none, or no record that can be read).                  |
| [`dated`](#ingest.record.dated)(item)                                     | The last of the dates that `item` carries, as it is written there (`""`: none).                           |
| [`file_item`](#ingest.record.file_item)(item, \*, store[, profile, ...])      | File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.              |
| [`folder_store`](#ingest.record.folder_store)(path, \*[, delete_func])           | The default store: files under `path`, keys `"<record id>/<file>"`, folders made as needed.               |
| [`go_back`](#ingest.record.go_back)(record_id, \*, store[, sent])           | Take it that the source of a record says again what that record holds, whatever it said last.             |
| [`is_older`](#ingest.record.is_older)(date, than)                            | Whether `date` is surely before `than`; not when either is missing or cannot be read.                     |
| [`iter_records`](#ingest.record.iter_records)(\*, store[, also_read])            | Every readable record in the store, oldest id first: this schema, plus those named in `also_read`.        |
| [`read_record`](#ingest.record.read_record)(record_id, \*, store)               | The parsed `record.yaml` of one record.                                                                   |
| [`reopen`](#ingest.record.reopen)(record_id, why, \*, store)               | Put a record back among those to integrate, whatever became of it.                                        |
| [`said_last`](#ingest.record.said_last)(ref, records)                         | Which of `records` holds what the source `ref` said last (`None` for an unknown source).                  |
| [`set_status`](#ingest.record.set_status)(record_id, status, \*, store[, ...]) | Move a record's integration status, adding where it went and what is still outstanding.                   |
| [`taken_for_older`](#ingest.record.taken_for_older)(records)                        | The records with a date that cannot be right, each with what may have been taken for older because of it. |
| [`verify`](#ingest.record.verify)(record_id, \*, store)                    | Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).            |

### Classes

| [`Filed`](#ingest.record.Filed)(record, created[, superseded, again, ...])   | The result of filing one item: the record, and whether this call created it.   |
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

the date the item has, for [`go_back()`](#ingest.record.go_back)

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
otherwise (see [`Filed`](#ingest.record.Filed)).

No record is ever written over, whatever is in the store, and no file is deleted: what a
run that was cut short began is taken up when the same item is filed again. But two runs
at once can each miss what the other files: let one at a time read `existing` and file,
as [`ingest.tools`](ingest.tools.html.md#module-ingest.tools) does.

* **Return type:**
  [`Filed`](#ingest.record.Filed)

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

An edit recorded with [`add_edit()`](#ingest.record.add_edit) does not excuse a mismatch: an edited copy is
filed again, so the original’s hash keeps meaning the original.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
