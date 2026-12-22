# ingest.lint

Lint a knowledge base: claims that are stale, unsourced or in the wrong place, as proposals.

This module compares the pages of a knowledge base with its registers ([`ingest.kb`](ingest.kb.html.md#module-ingest.kb)
reads both) and returns [`Proposal`](ingest.gate.html.md#ingest.gate.Proposal) objects. The checks (`CHECKS`):

- `superseded`: a page states what the register has marked superseded;
- `estimate`: a page states an estimate with nothing that says it is one;
- `answered`: a page’s “to ask” list holds a question the register marks answered;
- `specific`: a page of generic research states a fact of this project, or a private term;
- `unregistered`: a page cites an id the register lacks, or gives a figure no row holds;
- `unsourced`: a register row with no source that is not marked an estimate;
- `behind`: material kept arriving after the register’s last change.

Code cannot tell what a sentence means: it matches wording by shared words, and even a
sentence that cites a superseded id may be telling the change. A finding about a sentence is
therefore a **candidate**: the gate tells it and changes nothing until someone has read it
and cleared the flag. Only a private term, a row with no source and a register that is
behind are found for certain.

```pycon
>>> facts = parse_register('''
... | Id | Fact | Status | Source | Date |
... |---|---|---|---|---|
... | F01 | ~~The oven arrives on Monday~~ | superseded by F02 on 2031-03-05 | a | 2031-03-01 |
... | F02 | The oven arrives on Thursday | stated (ada) | b | 2031-03-05 |
... ''')
>>> [f] = check_superseded(Page("plan.md", "Hire a van: the oven arrives on Monday."), facts=facts)
>>> f.check, f.proposal.verb, f.proposal.place, f.proposal.proposed
('superseded', 'supersedes', 'line 1', 'The oven arrives on Thursday [F02]')
>>> f.proposal.candidate
True
```

### Module Attributes

| [`DEFAULT_SETTINGS`](#ingest.lint.DEFAULT_SETTINGS)   | The defaults; a profile's `[lint]` table overrides any key.   |
|---------------------------------------------------------------------|---------------------------------------------------------------|

### Functions

| [`check_answered`](#ingest.lint.check_answered)(page, \*, questions[, min_overlap])   | Items of a "to ask" or "open questions" list that the question register marks answered.             |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`check_behind`](#ingest.lint.check_behind)(facts, \*, pending[, stale_days])       | One finding when unintegrated records came in `stale_days` or more after the register's newest row. |
| [`check_estimates`](#ingest.lint.check_estimates)(page, \*, facts[, min_overlap])      | Sentences that state an estimate as if it were known.                                               |
| [`check_private`](#ingest.lint.check_private)(page, \*, private_terms)               | Every line of a generic research page, or its path, that holds a private term.                      |
| [`check_specific`](#ingest.lint.check_specific)(page, \*, facts[, min_overlap])       | Sentences of a generic research page that hold a fact of this project.                              |
| [`check_superseded`](#ingest.lint.check_superseded)(page, \*, facts[, min_overlap])     | Sentences that cite a superseded row, or still say what its replacement changed.                    |
| [`check_unregistered`](#ingest.lint.check_unregistered)(page, \*, facts[, questions])     | Cited ids no register has, and figures that no row holds.                                           |
| [`check_unsourced`](#ingest.lint.check_unsourced)(facts)                               | Fact rows with an empty source that nothing marks as our own estimate.                              |
| [`lint_pages`](#ingest.lint.lint_pages)(pages, \*[, facts, questions, ...])       | Every check over the registers and pages, in `CHECKS` order, surest first within a check.           |
| [`lint_settings`](#ingest.lint.lint_settings)([overrides])                           | The defaults with a profile's `[lint]` table over them; a wrong key or type is a `ValueError`.      |

### Classes

| [`Finding`](#ingest.lint.Finding)(check, proposal)   | What a check found: its name and the change it proposes.   |
|-----------------------------------------------------------------------------|------------------------------------------------------------|

### ingest.lint.DEFAULT_SETTINGS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]* *= {'min_overlap': 0.6, 'private_terms': [], 'stale_days': 14}*

The defaults; a profile’s `[lint]` table overrides any key.

### *class* ingest.lint.Finding(check, proposal)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a check found: its name and the change it proposes.

#### to_dict()

A proposal as `findings.json` holds it, with the check’s name added.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.lint.check_answered(page, `*`, questions, min_overlap=0.6)

Items of a “to ask” or “open questions” list that the question register marks answered.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_behind(facts, `*`, pending, stale_days=14)

One finding when unintegrated records came in `stale_days` or more after the register’s newest row.

`pending` is what [`ingest.report.pending()`](ingest.report.html.md#ingest.report.pending) returns: the records not yet integrated.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_estimates(page, `*`, facts, min_overlap=0.6)

Sentences that state an estimate as if it were known.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_private(page, `*`, private_terms)

Every line of a generic research page, or its path, that holds a private term.

It reads the raw text, headings, comments, code and links included: whatever is in the
file is published with it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_specific(page, `*`, facts, min_overlap=0.6)

Sentences of a generic research page that hold a fact of this project.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_superseded(page, `*`, facts, min_overlap=0.6)

Sentences that cite a superseded row, or still say what its replacement changed.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_unregistered(page, `*`, facts, questions=())

Cited ids no register has, and figures that no row holds.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.check_unsourced(facts)

Fact rows with an empty source that nothing marks as our own estimate.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.lint_pages(pages, `*`, facts=(), questions=(), pending=(), settings=None)

Every check over the registers and pages, in `CHECKS` order, surest first within a check.

A page of kind `research` is generic: it is checked for what does not belong there, and
not for what a derived page owes the registers. `settings` is as [`lint_settings()`](#ingest.lint.lint_settings) takes.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Finding`](#ingest.lint.Finding)]

### ingest.lint.lint_settings(overrides=None)

The defaults with a profile’s `[lint]` table over them; a wrong key or type is a `ValueError`.

```pycon
>>> lint_settings({"private_terms": "Ada"})
Traceback (most recent call last):
...
ValueError: private_terms must be a list of names, not 'Ada'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
