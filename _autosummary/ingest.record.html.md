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
so filing the same item twice changes nothing, and a changed item (an edited message, a
fuller transcript) becomes a new record that `supersedes` the old one. The record is
never edited after the fact except through [`set_status()`](#ingest.record.set_status), [`add_edit()`](#ingest.record.add_edit),
[`reopen()`](#ingest.record.reopen) and a second arrival, which keep a dated trail.

The same bytes are filed once per place. An item from another source whose every file is
already held by one record adds a line to that record’s `received_again` and creates
nothing: whether to integrate it a second time is a question for the gate. Records of another schema are read too when the profile lists it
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

| [`add_edit`](#ingest.record.add_edit)(record_id, what, \*, store)            | Record a deviation of the copy from what was captured (a redaction, a display-name fix).           |
|--------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`file_item`](#ingest.record.file_item)(item, \*, store[, profile, ...])      | File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.       |
| [`folder_store`](#ingest.record.folder_store)(path)                              | The default store: files under `path`, keys `"<record id>/<file>"`, folders made as needed.        |
| [`iter_records`](#ingest.record.iter_records)(\*, store[, also_read])            | Every readable record in the store, oldest id first: this schema, plus those named in `also_read`. |
| [`read_record`](#ingest.record.read_record)(record_id, \*, store)               | The parsed `record.yaml` of one record.                                                            |
| [`reopen`](#ingest.record.reopen)(record_id, why, \*, store)               | Put a record back among those to integrate, whatever became of it.                                 |
| [`set_status`](#ingest.record.set_status)(record_id, status, \*, store[, ...]) | Move a record's integration status, adding where it went and what is still outstanding.            |
| [`verify`](#ingest.record.verify)(record_id, \*, store)                    | Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).     |

### Classes

| [`Filed`](#ingest.record.Filed)(record, created[, superseded, again])   | The result of filing one item: the record, and whether this call created it.   |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|

### *class* ingest.record.Filed(record, created, superseded=None, again=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The result of filing one item: the record, and whether this call created it.

`again` is set when the item is a second copy of what `record` already holds: the
line of the record’s `received_again` that says where and when it came.

#### *property* id *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The record’s id (its folder name).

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

### ingest.record.file_item(item, `*`, store, profile='', absorbed_by='', title_visible=True, retention='', also_read=(), existing=None)

File `item` verbatim with its `record.yaml`; a no-op when the same content is already filed.

`title_visible=False` keeps the item’s own words out of the record’s id and title (used
when some of its parts must stay out of git: a first line is content too). `retention`
names the profile’s retention class, recorded with the record. `existing` is the list of
records already in the store, when the caller files a batch (read once, appended to here).

A changed item supersedes the earlier record of the same source, unless the source is
only a file name (`file:...`), which says nothing about identity.

An item from another source whose files one record already holds is not filed again: that
record is returned, with `Filed.again` set. (A known source that now holds what
another one does is a change to that source, so it is filed.)

* **Return type:**
  [`Filed`](#ingest.record.Filed)

### ingest.record.folder_store(path)

The default store: files under `path`, keys `"<record id>/<file>"`, folders made as needed.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]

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

### ingest.record.set_status(record_id, status, `*`, store, into=(), outstanding=None)

Move a record’s integration status, adding where it went and what is still outstanding.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.record.verify(record_id, `*`, store)

Fixity check: the files whose bytes no longer match their recorded sha256 (empty when intact).

An edit recorded with [`add_edit()`](#ingest.record.add_edit) does not excuse a mismatch: an edited copy is
filed again, so the original’s hash keeps meaning the original.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
