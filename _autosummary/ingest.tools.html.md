# ingest.tools

The single source of truth for every surface: plain functions, flat arguments in, JSON-ready dicts out.

The CLI is `cw` over [`TOOLS`](#ingest.tools.TOOLS); the shipped skill describes these verbs. Each result
carries `ok` and a one-line `summary`; longer output is in `text`. Library code that
wants objects uses [`ingest.record`](ingest.record.html.md#module-ingest.record), [`ingest.gate`](ingest.gate.html.md#module-ingest.gate) and [`ingest.report`](ingest.report.html.md#module-ingest.report).

The deterministic half of ingesting lives here: filing (`file`, `take`), the guide
(`index`, `pending`, `status`, `verify`), the count of what came in (`usage`), what an
app’s users sent (`uploads`, `take_uploads`), the gate (`gate`, `asks`,
`answer`), the knowledge base’s lint (`lint`) and the plan for watching channels
(`watch_plan`). The other half, reading the material and tying it back, is an agent’s,
following the shipped `ingest` skill.

### Module Attributes

| [`TOOLS`](#ingest.tools.TOOLS)   | Every operation, in the order the CLI lists them.   |
|----------------------------------------------------------|-----------------------------------------------------|

### Functions

| [`answer`](#ingest.tools.answer)(key, reply, profile)                     | Close an ask with the owner's answer (the agent then acts on it).                                               |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| [`asks`](#ingest.tools.asks)(profile, \*[, all])                        | The asks waiting for the owner (with `all`, every ask, answered and expired included).                          |
| [`edit`](#ingest.tools.edit)(record, what, profile)                     | Record a deviation of the filed copy from what was captured (a redaction, a display-name fix), with its reason. |
| [`file`](#ingest.tools.file)(path, profile, \*[, kind, title, ...])     | File a file, or every file of a folder, verbatim as one record of the profile (idempotent).                     |
| [`gate`](#ingest.tools.gate)(findings, profile, \*[, record, write])    | Classify a tie-back's proposals into act / digest / ask, and write the run's digest.                            |
| [`index`](#ingest.tools.index)(profile)                                  | Regenerate the profile's INDEX.md, the guide to its raw material.                                               |
| [`lint`](#ingest.tools.lint)(profile)                                   | Check the knowledge base against its registers: stale, unsourced and misplaced claims, as proposals.            |
| [`pending`](#ingest.tools.pending)(profile)                                | The records not yet integrated, oldest first, with what is outstanding.                                         |
| [`profiles`](#ingest.tools.profiles)()                                      | The profiles found by name, and where.                                                                          |
| [`show`](#ingest.tools.show)(profile)                                   | The profile as ingest reads it: where raw copies go, what is tied back to (firmest first), who reads what.      |
| [`status`](#ingest.tools.status)(record, state, profile, \*[, into, ...]) | Set a record's integration status (none, partial, integrated), where it went (comma-separated), what is left.   |
| [`take`](#ingest.tools.take)(profile, \*[, payload, one, title, ...])   | File every message of a correspond payload (JSON; `-` reads stdin), each as a record, or with `one` all as one. |
| [`take_uploads`](#ingest.tools.take_uploads)(profile, \*[, queue, absorbed_by]) | File each upload that waits, verbatim, as a record of the profile, noting who sent it.                          |
| [`upload_queue`](#ingest.tools.upload_queue)(profile[, queue])                  | Where the uploads for a profile wait: `queue` (a folder, or a store), else a folder in its state folder.        |
| [`uploads`](#ingest.tools.uploads)(profile, \*[, queue])                   | What an app's users sent that waits to be filed, oldest first (`take-uploads` files it).                        |
| [`usage`](#ingest.tools.usage)(profile, \*[, since, dismiss])            | Count what came in, from the event log: received, duplicate, refused, failed, integrated, by who sent it.       |
| [`verify`](#ingest.tools.verify)(profile)                                 | Fixity check of every record: files whose bytes no longer match the hash taken when filed.                      |
| [`watch_plan`](#ingest.tools.watch_plan)(profile)                             | The correspond and whenthen commands that make the profile's channels watched (printed, not run).               |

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
them (see [`ingest.lint`](ingest.lint.html.md#module-ingest.lint)). Nothing is written. The result has the shape `gate` takes;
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
