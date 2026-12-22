# ingest.report

The two generated documents: the index (a guide to the raw material) and the digest of a run.

Both are generated, never edited by hand, so they cannot drift from the records.

- [`render_index()`](#ingest.report.render_index): one table of every record of a profile: date, record, kind, title,
  integration status and what is outstanding, newest first; then the records still to
  integrate. Written as `INDEX.md` at the profile’s raw path.
- [`render_digest()`](#ingest.report.render_digest): what one run did, for the owner, in the order he reads it: the
  asks (each with its recommendation and its default), then what was filed, what was
  done, what was told, and the asks that expired into their defaults.

```pycon
>>> rows = [{"id": "20310311__a", "title": "A", "kind": "message", "sent": "2031-03-11T10:00:00Z",
...          "integration": {"status": "none", "outstanding": ""}}]
>>> print(render_index(rows, profile="demo").splitlines()[0])
# Ingested material: demo
```

### Functions

| [`filing_state`](#ingest.report.filing_state)(filed)                      | What filing one item did, in the words of the digest and of the command's output.    |
|-------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`pending`](#ingest.report.pending)(records, \*[, schema])           | Records of this schema not yet integrated and not superseded, oldest first.          |
| [`render_digest`](#ingest.report.render_digest)(\*, profile[, filed, ...]) | The owner's digest of one run, as markdown: asks first, then what was done and told. |
| [`render_index`](#ingest.report.render_index)(records, \*, profile)       | The guide to the raw material of one profile, as markdown.                           |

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
