# ingest.kb

Read a knowledge base: the rows of its registers, and the sentences of the pages written from them.

A knowledge base laid out as the skill’s `references/knowledge-base.md` says keeps one
row per fact in a **facts register** (a Markdown table with `Id`, `Fact`, `Status`,
`Source` and `Date` columns) and one row per question in a **question register** (the
same, or a folder of qna records). [`parse_register()`](#ingest.kb.parse_register) and [`parse_question_record()`](#ingest.kb.parse_question_record)
read them as [`Row`](#ingest.kb.Row) objects; [`Page`](#ingest.kb.Page) reads any other page as [`Sentence`](#ingest.kb.Sentence)
objects that know their line, the headings above them and the ids they cite. Nothing here
judges what it reads: [`ingest.lint`](ingest.lint.html.md#module-ingest.lint) does.

```pycon
>>> page = Page("plan.md", "# Plan\n\nHire a van, the oven\narrives on Monday [F01]. Then call Ada.")
>>> [(s.line, s.said, s.cited) for s in page.sentences]
[(3, 'Hire a van, the oven arrives on Monday .', ('F1',)), (4, 'Then call Ada.', ())]
```

### Functions

| [`content_words`](#ingest.kb.content_words)(text)                      | The content words and numbers of a text, lower case, plural `s` and digit commas dropped.          |
|-------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| [`current_rows`](#ingest.kb.current_rows)(row, by_ref)                | The rows that hold now in place of a superseded one, its replacements' own replacements followed.  |
| [`find_term`](#ingest.kb.find_term)(term, text)                    | Where a name occurs in a raw text, however it is written there: case, line breaks, markup, a slug. |
| [`holds_facts`](#ingest.kb.holds_facts)(text)                        | Whether a text holds a register of facts, with rows or none yet.                                   |
| [`parse_day`](#ingest.kb.parse_day)(text)                          | The first date in a text: ISO (the day may be missing), `YYYYMMDD`, or `2 May 2031`.               |
| [`parse_question_record`](#ingest.kb.parse_question_record)(text, \*[, place]) | A qna record (flat `key: value` front matter with a `question`) as a row, or `None`.               |
| [`parse_register`](#ingest.kb.parse_register)(text, \*[, place])        | The rows of every table in `text` that has an `Id`, a `Status` and a fact or question column.      |
| [`same_id`](#ingest.kb.same_id)(text)                            | An id as compared with others: case, hyphen and leading zeros do not count.                        |

### Classes

| [`Page`](#ingest.kb.Page)(path, text[, kind, audience, name])      | One derived page: its path as shown, its text, and the kind its place has in the profile.   |
|------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| [`Row`](#ingest.kb.Row)(id, text[, status, source, date, ...])    | One register row: a fact or a question, with its status.                                    |
| [`Sentence`](#ingest.kb.Sentence)(text, line[, headings, quoted, nth]) | One sentence of a page: where it starts, the headings above it, and the ids it cites.       |

### *class* ingest.kb.Page(path, text, kind='notes', audience='private', name='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One derived page: its path as shown, its text, and the kind its place has in the profile.

#### *property* is_prose *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether it is a page to read; any other file is only searched for private terms.

#### *property* sentences *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Sentence](#ingest.kb.Sentence), ...]*

Its sentences; a paragraph is read whole. Front matter, code, comments and URLs are left out.

### *class* ingest.kb.Row(id, text, status='', source='', date='', answer='', place='', is_question=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One register row: a fact or a question, with its status.

#### evidence()

The row as a finding quotes it.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* is_answered *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether a question needs no more asking.

#### *property* is_estimate *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

its status says so, or its id is an `E` one.

* **Type:**
  Whether the row is our own reasoning

#### *property* is_general *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the fact is about the world (public, researched), not about this project.

#### *property* is_sourced *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the source column names something.

#### *property* is_superseded *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the row is kept only as history.

#### *property* ref *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

The id as compared with citations.

#### *property* replaced_by *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The ids its status names as its replacements; what is in brackets does not count.

```pycon
>>> Row("F01", "x", "superseded by F02, F03 on 2031-03-05 (see F09)").replaced_by
['F2', 'F3']
```

#### *property* words *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The content words of the row’s text.

### *class* ingest.kb.Sentence(text, line, headings=(), quoted=False, nth=1)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One sentence of a page: where it starts, the headings above it, and the ids it cites.

#### *property* citations *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

What the brackets that cite an id say, the id included.

#### *property* cited *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]*

The ids in square brackets, outside struck-out text, as [`same_id()`](#ingest.kb.same_id) writes them.

#### *property* is_history *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

it says so, quotes someone, or sits under a history or log heading.

* **Type:**
  Whether it is about the past

#### *property* said *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

citations, struck-out words and link targets removed.

* **Type:**
  The text as a claim

#### *property* words *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The content words of the claim.

### ingest.kb.content_words(text)

The content words and numbers of a text, lower case, plural `s` and digit commas dropped.

```pycon
>>> sorted(content_words("The 2 ovens cost 1,200 euros."))
['1200', '2', 'cost', 'euro', 'oven']
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.kb.current_rows(row, by_ref)

The rows that hold now in place of a superseded one, its replacements’ own replacements followed.

```pycon
>>> rows = [Row("F1", "a", "superseded by F2"), Row("F2", "b", "superseded by F3"), Row("F3", "c", "stated")]
>>> [r.id for r in current_rows(rows[0], {r.ref: r for r in rows})]
['F3']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Row`](#ingest.kb.Row)]

### ingest.kb.find_term(term, text)

Where a name occurs in a raw text, however it is written there: case, line breaks, markup, a slug.

```pycon
>>> [len(list(find_term("Ada Loaf", t))) for t in ("ask _ada loaf_", "/ada-loaf/x", "Ada\nLoaf", "Adaloafs")]
[1, 1, 1, 0]
```

* **Return type:**
  [`Iterable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterable)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### ingest.kb.holds_facts(text)

Whether a text holds a register of facts, with rows or none yet.

```pycon
>>> holds_facts("| Id | Fact | Status |\n|---|---|---|\n"), holds_facts("| Id | Fact |\n|---|---|\n")
(True, False)
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### ingest.kb.parse_day(text)

The first date in a text: ISO (the day may be missing), `YYYYMMDD`, or `2 May 2031`.

```pycon
>>> [str(parse_day(t)) for t in ("2031-03-05T10:00Z", "20310305", "2031-03", "5 March 2031", "soon")]
['2031-03-05', '2031-03-05', '2031-03-01', '2031-03-05', 'None']
```

* **Return type:**
  [`date`](https://docs.python.org/3/library/datetime.html#datetime.date) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.kb.parse_question_record(text, `*`, place='')

A qna record (flat `key: value` front matter with a `question`) as a row, or `None`.

```pycon
>>> parse_question_record("---\nid: q-1\nquestion: Which day?\nstatus: answered\n---\n").is_answered
True
```

* **Return type:**
  [`Row`](#ingest.kb.Row) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### ingest.kb.parse_register(text, `*`, place='')

The rows of every table in `text` that has an `Id`, a `Status` and a fact or question column.

```pycon
>>> parse_register("| Id | Question | Status |\n|---|---|---|\n| **Q1** | Which day? | asked |")[0].text
'Which day?'
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Row`](#ingest.kb.Row)]

### ingest.kb.same_id(text)

An id as compared with others: case, hyphen and leading zeros do not count.

```pycon
>>> same_id("q-012"), same_id("Q12"), same_id("F01")
('Q12', 'Q12', 'F1')
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
