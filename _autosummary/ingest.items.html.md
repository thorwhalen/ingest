# ingest.items

Items: whatever arrives, normalised before it is filed.

An [`Item`](#ingest.items.Item) is one incoming object (a message, a thread, a meeting’s files, an
email, a document) with its parts kept as they came: `parts` maps a file name to the
exact bytes or text to file. Nothing here interprets the content; the item only says
where it came from (`source`), when (`sent`, `received`) and by whom (`authors`,
handles as the platform gives them: people are acquaint’s business, not this package’s).

Three ways in:

- [`Item.from_correspond()`](#ingest.items.Item.from_correspond): one work item of a correspond processing rule (the JSON a
  rule’s `command` receives on stdin, or one entry of `correspond pending --json`).
  The message record is filed whole, as `message.json`, so the copy loses nothing.
- [`Item.from_path()`](#ingest.items.Item.from_path): a file or a folder dropped somewhere (a transcript, a PDF, a
  meeting’s notes), each file’s bytes filed as they are.
- [`items_from_payload()`](#ingest.items.items_from_payload): a rule command’s whole payload, a list, or one item.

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

| [`KINDS`](#ingest.items.KINDS)   | What an item can be.   |
|----------------------------------------------------------|------------------------|

### Functions

| [`items_from_payload`](#ingest.items.items_from_payload)(payload)        | Items from a correspond rule command's payload (`{"rule", "items"}`), `correspond read --json` (`{"messages"}`), a list of work items or messages, or one.   |
|-------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`now_iso`](#ingest.items.now_iso)()                          | The current UTC time, to the second, ISO 8601 with a `Z`.                                                                                                    |
| [`one_item`](#ingest.items.one_item)(items, \*[, title, kind]) | Several messages filed as one record (a thread, a multi-part message): all of them verbatim, in order.                                                       |
| [`slugify`](#ingest.items.slugify)(text, \*[, max_len])       | A short lowercase slug for a record id.                                                                                                                      |
| [`sub_folders`](#ingest.items.sub_folders)(folder)                | The names of a folder's sub-folders that filing it leaves out (hidden ones aside), sorted.                                                                   |

### Classes

| [`Item`](#ingest.items.Item)(source, parts[, kind, title, sent, ...])   | One incoming object, its parts verbatim.   |
|--------------------------------------------------------------------------------------------------|--------------------------------------------|

### Exceptions

| [`TooLarge`](#ingest.items.TooLarge)(size, cap)   | An item over a cap.   |
|------------------------------------------------------------------------|-----------------------|

### *class* ingest.items.Item(source, parts, kind='other', title='', sent=None, received=now_iso(), authors=(), url=None, native=dict(), sent_as='', sent_also_as=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One incoming object, its parts verbatim.

#### *classmethod* from_correspond(work_item, `*`, kind=None)

An item from one correspond work item (or a bare message record).

* **Return type:**
  [`Item`](#ingest.items.Item)

#### *classmethod* from_path(path, `*`, kind='document', title=None, source=None, sent=None, authors=(), url=None, max_bytes=None)

An item from a file, or from every file of a folder (one level: its sub-folders, named by
[`sub_folders()`](#ingest.items.sub_folders), are not read; hidden files skipped).

[`TooLarge`](#ingest.items.TooLarge) when they weigh more than `max_bytes` together, before any is read;
a file that grows meanwhile is not read further than that.

* **Return type:**
  [`Item`](#ingest.items.Item)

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
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Item`](#ingest.items.Item)]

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
  [`Item`](#ingest.items.Item)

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
