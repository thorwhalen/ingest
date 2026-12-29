# ingest.uploads

Uploads that wait for a job: what an app’s users send is kept here until somebody files it.

A web request must not file anything itself: that reads the whole raw place, may ask GitHub
whether the place is private, and can take a while. So an upload is checked, stored once and
*waits* ([`accept()`](#ingest.uploads.accept)); a job that a person starts, `ingest take-uploads`
([`ingest.tools.take_uploads()`](ingest.tools.html.md#ingest.tools.take_uploads)), files what waits ([`waiting()`](#ingest.uploads.waiting), [`item_of()`](#ingest.uploads.item_of), [`settle()`](#ingest.uploads.settle)).
Nothing here starts that job, signs anyone in or speaks HTTP: the route is `ingest.web`.

**The queue** (seam `queue=`) is a `MutableMapping` of bytes: a folder by default
([`folder_queue()`](#ingest.uploads.folder_queue)), a `dict` in tests, or another store that both the app and the job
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
name must end in one of [`TYPES`](#ingest.uploads.TYPES), and its bytes must be of that type. The caps are the
profile’s `[limits]` ([`ingest.intake.Limits`](ingest.intake.html.md#ingest.intake.Limits)), and [`UPLOAD_LIMITS`](#ingest.uploads.UPLOAD_LIMITS) for those it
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

| [`TYPES`](#ingest.uploads.TYPES)         | the ending of a file's name, and whether bytes are of that type.               |
|----------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`UPLOAD_LIMITS`](#ingest.uploads.UPLOAD_LIMITS) | The caps of an open door, for those that a profile's `[limits]` does not give. |

### Functions

| [`accept`](#ingest.uploads.accept)(data, \*, name, who, queue[, limits, ...])   | Store what `who` sent, to wait for a job: the upload, and whether it is new.                                                       |
|------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`check_name`](#ingest.uploads.check_name)(name, \*[, types])                       | The name to show an upload by; [`WrongUpload`](#ingest.uploads.WrongUpload) when its ending is not one of `types`. |
| [`folder_queue`](#ingest.uploads.folder_queue)(path)                                  | The default queue: a folder, made if need be, that its owner alone can open.                                                       |
| [`item_of`](#ingest.uploads.item_of)(entry, \*, queue)                           | An upload as the item to file; `None` when it waits no more.                                                                       |
| [`settle`](#ingest.uploads.settle)(entry, \*, queue)                            | Take the content of an upload out of the queue: it is filed, or not to be.                                                         |
| [`upload_limits`](#ingest.uploads.upload_limits)([limits])                             | The caps `limits`, and those of [`UPLOAD_LIMITS`](#ingest.uploads.UPLOAD_LIMITS) where it has none.                  |
| [`unreadable`](#ingest.uploads.unreadable)(queue)                                   | The folders of a folder queue's contents that may not be listed, as keys (`content/<person>`).                                     |
| [`uploads_of`](#ingest.uploads.uploads_of)(who, \*, queue[, last])                  | The `last` files that one person sent, oldest first: each `waiting`, or `taken` by the job.                                        |
| [`waiting`](#ingest.uploads.waiting)(queue)                                      | What waits to be filed, of everybody, oldest first; and the keys of contents that nobody's list has.                               |

### Exceptions

| [`WrongUpload`](#ingest.uploads.WrongUpload)   | A file that is not taken for what it is: its name, its type, or that it is empty.   |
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

`who` is the app’s own id of a person it has signed in. Raises [`WrongUpload`](#ingest.uploads.WrongUpload),
[`ingest.items.TooLarge`](ingest.items.html.md#ingest.items.TooLarge) or [`ingest.items.OverQuota`](ingest.intake.html.md#ingest.intake.OverQuota), and stores nothing then.
What the person sent before is returned as it is, whatever the caps; sent again while it
waits, it mends a content that was damaged.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)], [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### ingest.uploads.check_name(name, \*, types={'csv': <function \_is_text>, 'jpeg': <function \_starts.<locals>.<lambda>>, 'jpg': <function \_starts.<locals>.<lambda>>, 'md': <function \_is_text>, 'pdf': <function \_starts.<locals>.<lambda>>, 'png': <function \_starts.<locals>.<lambda>>, 'txt': <function \_is_text>, 'webp': <function <lambda>>})

The name to show an upload by; [`WrongUpload`](#ingest.uploads.WrongUpload) when its ending is not one of `types`.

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
  [`Item`](ingest.items.html.md#ingest.items.Item) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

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

The caps `limits`, and those of [`UPLOAD_LIMITS`](#ingest.uploads.UPLOAD_LIMITS) where it has none.

```pycon
>>> upload_limits(Limits(person_items_per_day=3)).person_items_per_day, upload_limits().item_bytes
(3, 25000000)
```

* **Return type:**
  [`Limits`](ingest.intake.html.md#ingest.intake.Limits)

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
