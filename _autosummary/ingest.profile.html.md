# ingest.profile

Profiles: where one project’s (or person’s) material goes, and what it is checked against.

A profile is data, written by hand, one TOML file per project or person, kept wherever
that project’s private material lives (it names private paths, so it never belongs in this
package). It is found by name under `$INGEST_PROFILES` or `~/.config/ingest/profiles/`,
or given as a path. Relative paths in it resolve against `root` (default: the profile
file’s own folder).

```toml
name = "example"
root = "~/work/example-hub"          # optional; default: this file's folder

[raw]                                 # behaviour 1: the verbatim copies
path = "docs/priv/comms"              # one folder per record: <YYYYMMDD>__<slug>/
commit = true                         # this place is a private git repository
never_commit = ["transcript*"]        # patterns that must stay out of git even so
also_read_schemas = []                # older record schemas to show in the same index
retention = ""                        # the retention class recorded with each record

[distil]                              # behaviour 2: the curated record
path = "docs/priv/comms"              # default: beside the raw copy, as takeaways.md
template = ""                         # optional path to a template the agent follows

[[knowledge]]                         # behaviour 3: what to tie back to, firmest first
path = "docs/decisions"
kind = "decision"                     # decision | spec | facts | questions | kb | plan | focus | research
                                      # | skill | notes
audience = "private"                  # private | shared | public
entrenched = true                     # only a proposal to the owner may change it

[people]
acquaint_project = "example"          # people are resolved by acquaint, never here

[gate]                                # behaviour 4: overrides of the default policy
max_asks = 5
ask_expiry_days = 7

[limits]                              # caps on what is filed; without them, none
item_bytes = 25_000_000               # one item, all its files together
person_items_per_day = 20             # new records of one `--who`; also person_bytes_per_day
bytes_per_day = 500_000_000           # of everybody together; also items_per_day

[lint]                                # overrides of ingest.lint.DEFAULT_SETTINGS
private_terms = ["Example Client"]    # names that must never appear in kind = "research"

[watch]                               # behaviour 5: what correspond follows for it
refs = ["github:example/demo"]
every = "2h"
```

```pycon
>>> p = Profile.from_dict({"name": "demo", "raw": {"path": "comms"}}, root="/tmp/hub")
>>> p.raw_path.as_posix(), p.raw.commit, p.knowledge
('/tmp/hub/comms', False, ())
```

### Functions

| [`find_profile`](#ingest.profile.find_profile)(name_or_path)   | The profile file for a name (`<profiles_dir>/<name>.toml`) or an existing path.                                |
|-------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|
| [`load_profile`](#ingest.profile.load_profile)(name_or_path)   | Load a profile by name or path (a [`Profile`](#ingest.profile.Profile) is returned as is). |
| [`profiles_dir`](#ingest.profile.profiles_dir)()               | Where profiles are found by name: `$INGEST_PROFILES`, else `~/.config/ingest/profiles`.                        |

### Classes

| [`Knowledge`](#ingest.profile.Knowledge)(path[, kind, audience, ...])       | One place to tie back to: a folder or file, its kind, who reads it, how firm it is.   |
|-----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`Profile`](#ingest.profile.Profile)(name, root, raw[, distil_path, ...]) | One project's or person's ingest settings.                                            |
| [`RawPlace`](#ingest.profile.RawPlace)(path[, commit, never_commit, ...])  | Where verbatim copies go, and whether that place is a git repository to commit to.    |

### *class* ingest.profile.Knowledge(path, kind='notes', audience='private', entrenched=False, description='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One place to tie back to: a folder or file, its kind, who reads it, how firm it is.

### *class* ingest.profile.Profile(name, root, raw, distil_path='', template='', knowledge=(), acquaint_project='', gate=dict(), watch=dict(), lint=dict(), limits=Limits(item_bytes=None, person_items_per_day=None, person_bytes_per_day=None, items_per_day=None, bytes_per_day=None), description='', source_file=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One project’s or person’s ingest settings. Build it with [`from_dict()`](#ingest.profile.Profile.from_dict) or [`load_profile()`](#ingest.profile.load_profile).

#### audience_of(target)

The audience of a target path: that of the knowledge entry holding it ([`knowledge_of()`](#ingest.profile.Profile.knowledge_of)), else private.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* distil_dir *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

beside each raw copy).

* **Type:**
  Where curated records go (default

#### *classmethod* from_dict(data, `*`, root=None, source_file=None)

A profile from parsed TOML; `root` is used when the data has none.

* **Return type:**
  [`Profile`](#ingest.profile.Profile)

#### knowledge_of(target, `*`, follow_links=True)

The knowledge entry that holds a target path, or None: of [`places_of()`](#ingest.profile.Profile.places_of), the one read most widely.

* **Return type:**
  [`Knowledge`](#ingest.profile.Knowledge) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### places_of(target, `*`, follow_links=True)

The knowledge entries that hold a target path, one for each way the path reaches a place.

As spelt (`..` resolved as text), the most specific entry holding it; with `follow_links`
(default) also the most specific holding the place the file system reaches (links followed,
`..` as the disk takes it, and a name spelt in another case where the disk ignores case).
A change there is seen from each of them, so the strictest of them decides who reads it.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Knowledge`](#ingest.profile.Knowledge), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

#### *property* raw_path *: [Path](https://docs.python.org/3/library/pathlib.html#pathlib.Path)*

The folder that holds one sub-folder per record.

#### resolve(path)

A profile path made absolute against `root` (`~` expanded).

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### *class* ingest.profile.RawPlace(path, commit=False, never_commit=(), also_read_schemas=(), retention='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Where verbatim copies go, and whether that place is a git repository to commit to.

#### may_commit(name)

Whether a file of this name may be committed (`commit` on, no `never_commit` match).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ingest.profile.find_profile(name_or_path)

The profile file for a name (`<profiles_dir>/<name>.toml`) or an existing path.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### ingest.profile.load_profile(name_or_path)

Load a profile by name or path (a [`Profile`](#ingest.profile.Profile) is returned as is).

* **Return type:**
  [`Profile`](#ingest.profile.Profile)

### ingest.profile.profiles_dir()

Where profiles are found by name: `$INGEST_PROFILES`, else `~/.config/ingest/profiles`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)
