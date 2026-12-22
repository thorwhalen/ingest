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

| [`one_at_a_time`](#ingest.state.one_at_a_time)(place)                         | Let one run at a time, on this machine, read and change what is in the folder `place`; others wait.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| [`answer_ask`](#ingest.state.answer_ask)(key, answer, \*, asks)            | Close an ask with the owner's answer.                                                                 |
| [`data_root`](#ingest.state.data_root)()                                  | The package's state folder: `$INGEST_DATA_DIR`, else `~/.local/share/ingest`.                         |
| [`expire_asks`](#ingest.state.expire_asks)(\*, asks[, now])                 | Resolve every open ask past its expiry to its default; return the ones resolved now.                  |
| [`open_ask`](#ingest.state.open_ask)(proposal, \*, record_id, asks, ...) | Record an ask as open (a no-op returning the existing entry when its key is already open).            |
| [`open_keys`](#ingest.state.open_keys)(asks)                              | The keys of asks still open.                                                                          |

### Classes

| [`JsonFile`](#ingest.state.JsonFile)(path)   | A `MutableMapping` kept as one JSON file, written whole on every change.   |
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
