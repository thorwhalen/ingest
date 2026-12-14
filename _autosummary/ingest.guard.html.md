# ingest.guard

Guards that keep verbatim material out of places it must not reach.

Verbatim copies of other people’s messages are private by default. Two rules, checked
every time something is filed, never left to prose:

- **A place that is not committed is ignored by git.** When a profile says `commit =
  false`, the raw folder gets a `.gitignore` holding `*`, so a `git add -A` in an
  enclosing work tree picks nothing up.
- **A place that is committed must be a private repository.** When `commit = true`,
  the enclosing repository’s visibility is checked (seam `visibility=`, default: the
  `gh` CLI), and filing is refused unless it is `PRIVATE`. It fails closed: no
  repository, no remote, no `gh`, or any answer but `PRIVATE` refuses.

```pycon
>>> gitignore_line("notes #1.md")
'/notes\\ \\#1.md'
```

### Functions

| [`check_commit_place`](#ingest.guard.check_commit_place)(path, \*[, visibility])   | Refuse (`UnsafePlace`) unless `path` is in a private repository; return the visibility.             |
|-----------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`gitignore_line`](#ingest.guard.gitignore_line)(name)                         | A `.gitignore` line that matches exactly this file name in its folder (special characters escaped). |
| [`github_visibility`](#ingest.guard.github_visibility)(path)                      | The visibility (`PRIVATE`, `INTERNAL`, `PUBLIC`) of the GitHub repository holding `path`.           |

### Exceptions

| [`UnsafePlace`](#ingest.guard.UnsafePlace)   | Filing here could put verbatim material where it must not go.   |
|----------------------------------------------------------------|-----------------------------------------------------------------|

### *exception* ingest.guard.UnsafePlace

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Filing here could put verbatim material where it must not go.

### ingest.guard.check_commit_place(path, \*, visibility=<function github_visibility>)

Refuse (`UnsafePlace`) unless `path` is in a private repository; return the visibility.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.guard.github_visibility(path)

The visibility (`PRIVATE`, `INTERNAL`, `PUBLIC`) of the GitHub repository holding `path`.

Raises [`UnsafePlace`](#ingest.guard.UnsafePlace) when it cannot be established.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.guard.gitignore_line(name)

A `.gitignore` line that matches exactly this file name in its folder (special characters escaped).

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
