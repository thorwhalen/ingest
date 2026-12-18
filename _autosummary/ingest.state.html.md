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

| [`answer_ask`](#ingest.state.answer_ask)(key, answer, \*, asks)            | Close an ask with the owner's answer.                                                      |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`data_root`](#ingest.state.data_root)()                                  | The package's state folder: `$INGEST_DATA_DIR`, else `~/.local/share/ingest`.              |
| [`expire_asks`](#ingest.state.expire_asks)(\*, asks[, now])                 | Resolve every open ask past its expiry to its default; return the ones resolved now.       |
| [`open_ask`](#ingest.state.open_ask)(proposal, \*, record_id, asks, ...) | Record an ask as open (a no-op returning the existing entry when its key is already open). |
| [`open_keys`](#ingest.state.open_keys)(asks)                              | The keys of asks still open.                                                               |

### Classes

| [`JsonFile`](#ingest.state.JsonFile)(path)   | A `MutableMapping` kept as one JSON file, written whole on every change.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------------|

### *class* ingest.state.JsonFile(path)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

A `MutableMapping` kept as one JSON file, written whole on every change.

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

### ingest.state.open_ask(proposal, `*`, record_id, asks, expiry_days, now=None)

Record an ask as open (a no-op returning the existing entry when its key is already open).

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.state.open_keys(asks)

The keys of asks still open.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
