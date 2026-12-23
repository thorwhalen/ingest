# ingest.intake

Intake: how much one item may weigh, how much may come in a day, and the log of what came in.

Both sit where `ingest file` and `ingest take` ([`ingest.tools`](ingest.tools.html.md#module-ingest.tools)) let an item in,
whether a person ran it, a correspond rule, or an app for its users. Which user it was is
for that caller to say (`who=`); nothing here signs anyone in. Library code that calls
[`ingest.record.file_item()`](ingest.record.html.md#ingest.record.file_item) itself passes neither.

**The caps** are data, a profile’s `[limits]` table ([`Limits`](#ingest.intake.Limits)); without one there
is no cap. An item over its cap is refused whole, before anything of it is filed. Those of a
day ([`DayCount`](#ingest.intake.DayCount)) count, from the log, the new records of that day, in UTC: what was
filed already takes nothing. A person is the one that `who=` names; an item that names
nobody (the owner’s own) counts only in the day’s total. An author is not a person here:
anyone can choose a handle. The name is compared as it is given: an app passes its own id of
the person, not what they typed. A refusal says how much came in, of everybody when that is
the cap: an app words its own for its users.

**The log** is append-only ([`JsonLines`](#ingest.intake.JsonLines), a file per profile in the state folder): one
event per thing that happened to an item ([`EVENTS`](#ingest.intake.EVENTS)), with who sent it, where from, its
size and its record. The content of an item is never in it; the words of a title can be, as a
record’s id is made of them, and a file’s name is where it came from. So it is as private as
the index. [`usage()`](#ingest.intake.usage) counts it, or any other events.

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

| [`EVENTS`](#ingest.intake.EVENTS)   | what it holds was filed already, by the same source or another.   |
|-----------------------------------------------------------|-------------------------------------------------------------------|

### Functions

| [`check_size`](#ingest.intake.check_size)(size, limits)                           | [`TooLarge`](#ingest.intake.TooLarge) when an item of `size` bytes, all its parts together, is over its cap.   |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`event`](#ingest.intake.event)(what, \*[, who, author, source, bytes, ...]) | One line of the log; what is not known is left out.                                                                                |
| [`usage`](#ingest.intake.usage)(events, \*[, since, date_of, record_of])     | How many events of each kind, and the bytes received, since a date or a time.                                                      |

### Classes

| [`DayCount`](#ingest.intake.DayCount)(events, limits, \*[, day])             | What came in on one day, and whether one more item may.                           |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`JsonLines`](#ingest.intake.JsonLines)(path)                                 | An append-only log in one file, a JSON object a line, readable by its owner only. |
| [`Limits`](#ingest.intake.Limits)([item_bytes, person_items_per_day, ...]) | The caps of a profile, its `[limits]` table; `None` is no cap.                    |

### Exceptions

| [`OverQuota`](#ingest.intake.OverQuota)(why, \*, size[, ever])   | An item over what may come in on one day.   |
|-------------------------------------------------------------------------------------|---------------------------------------------|
| [`TooLarge`](#ingest.intake.TooLarge)(size, cap)                | An item over a cap.                         |

### *class* ingest.intake.DayCount(events, limits, `*`, day='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What came in on one day, and whether one more item may.

Give it what was filed as it is filed ([`add()`](#ingest.intake.DayCount.add)): the log is read once.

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

[`OverQuota`](#ingest.intake.OverQuota) when one more item, of `size` bytes, would be over a cap of the day.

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
  [`Limits`](#ingest.intake.Limits)

#### *property* of_a_day *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether any of them is about a whole day.

### *exception* ingest.intake.OverQuota(why, `*`, size, ever=True)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

An item over what may come in on one day. `ever` is false when no other day would take it either.

### *exception* ingest.intake.TooLarge(size, cap)

Bases: [`ValueError`](https://docs.python.org/3/builtins/exceptions.html#ValueError)

An item over a cap. `size` is what it weighs, in bytes (at least, when it was not read to its end).

### ingest.intake.check_size(size, limits)

[`TooLarge`](#ingest.intake.TooLarge) when an item of `size` bytes, all its parts together, is over its cap.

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
