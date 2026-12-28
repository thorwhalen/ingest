# ingest.gate

The gate: which proposals are done now, which are told in the digest, which wait for the owner.

The tie-back step (an agent) returns **proposals**: one per thing the new material changes
in what we hold. A proposal has a closed verb (`VERBS`): `new`, `confirms`,
`refines` (a nuance), `extends` (an enhancement), `contradicts`, `supersedes`
(staleness: the world changed), `noop`; and it names its `target` (a file, an issue, a
skill), what it says now, what it should say, why, and the quote it rests on.

[`decide()`](#ingest.gate.decide) gives each proposal one of three **modes**:

- `act`: private, reversible, additive work. Do it, and list it in the digest.
- `digest`: worth telling, not worth stopping for (an enhancement to a shared place
  already proposed, a skill proposal, a low-confidence contradiction). Told, not asked.
- `ask`: consequential. Contradicts or supersedes something entrenched (a decision, an
  ADR, a standing instruction), changes anything a client, partner or the public reads,
  sends anything, deletes anything, or touches money or a commitment; or would integrate
  the same bytes a second time. Asked once, in one digest, with a recommendation and a
  default that applies when the ask expires.

Following the owner’s standing rule (reversible and routine writes run without asking;
gates only on the irreversible, costly, outward-facing or secret-bearing) and Horvitz’s
mixed-initiative rule (act, ask or do nothing by expected cost, and do the cheap
reversible part even when unsure). The defaults are data ([`DEFAULT_POLICY`](#ingest.gate.DEFAULT_POLICY)); a
profile’s `[gate]` table overrides any of them, and `policy=` replaces the whole rule.

To keep it quiet: asks are capped per run (`max_asks`; the rest are demoted to the
digest, lowest priority first), an ask already open (same `key`) is not asked again,
and an ask unanswered after `ask_expiry_days` resolves to its default.

```pycon
>>> p = Proposal(verb="contradicts", target="docs/decisions/0003.md", summary="x",
...              target_kind="decision", entrenched=True, confidence=0.8)
>>> decide([p])[0].mode
'ask'
>>> decide([Proposal(verb="extends", target="notes/glossary.md", summary="add a term")])[0].mode
'act'
>>> decide([p], asked={p.key: {"state": "answered", "answer": "yes"}})[0].notes
("settled: the owner answered 'yes'",)
```

### Module Attributes

| [`DEFAULT_POLICY`](#ingest.gate.DEFAULT_POLICY)   | The default policy; a profile's `[gate]` table overrides any key.   |
|-------------------------------------------------------------------|---------------------------------------------------------------------|

### Functions

| [`decide`](#ingest.gate.decide)(proposals, \*[, overrides, asked, ...])   | Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.                           |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`default_rule`](#ingest.gate.default_rule)(p, policy)                          | The default classification of one proposal: `(mode, reason)`.                                                |
| [`read_answer`](#ingest.gate.read_answer)(reply)                               | How the owner's reply to an asked change reads: `"yes"`, `"limited"`, `"no"` or `"unclear"`.                 |
| [`said_yes_or_no`](#ingest.gate.said_yes_or_no)(reply)                            | `"yes"` or `"no"` when a reply opens with one of them alone (before a comma, a stop or a dash), else `None`. |

### Classes

| [`Decision`](#ingest.gate.Decision)(proposal, mode, reason[, priority, ...])   | A proposal with its mode and the reason for it.       |
|------------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| [`Proposal`](#ingest.gate.Proposal)(verb, target, summary[, ...])              | One change the new material suggests to what we hold. |

### ingest.gate.DEFAULT_POLICY *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Any](https://docs.python.org/3/library/typing.html#typing.Any)]* *= {'ask_audiences': ['shared', 'public'], 'ask_confidence': 0.5, 'ask_expiry_days': 7, 'digest_kinds': ['skill'], 'entrenched_kinds': ['decision', 'spec'], 'max_asks': 5}*

The default policy; a profile’s `[gate]` table overrides any key.

### *class* ingest.gate.Decision(proposal, mode, reason, priority=0.0, notes=tuple())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A proposal with its mode and the reason for it.

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* ingest.gate.Proposal(verb, target, summary, target_kind='notes', current='', proposed='', why='', evidence=(), confidence=1.0, weight='medium', audience='private', entrenched=False, sends=False, deletes=False, money=False, duplicate=False, candidate=False, default='leave as a proposal', place='', may_be_shown_to='', sent='', key='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One change the new material suggests to what we hold.

#### *classmethod* from_dict(data)

A proposal from JSON, ignoring keys it does not know (so findings may carry more).

* **Return type:**
  [`Proposal`](#ingest.gate.Proposal)

#### to_dict()

JSON-ready.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### ingest.gate.decide(proposals, `*`, overrides=None, asked=None, policy=None, complete=None)

Classify proposals into act / digest / ask, quietly: capped, deduplicated, ranked.

`overrides` is a profile’s `[gate]` table. `asked` maps the keys of earlier asks to
their ledger entries: an open one is not asked again, an answered or expired one is
settled (its answer or default stands) and is never reopened. Only a plain yes ([`read_answer()`](#ingest.gate.read_answer))
lets such a change be done (`act`); an open ask, a no, a yes with conditions or any other
answer keeps it from being done (`digest`, with the answer), whatever the rule says now;
so does an expired ask, whatever its default said, until the owner answers it with a yes. `complete` fills what
the profile knows about a proposal’s target (its kind, audience, entrenchment) before
the rule runs, so the agent never has to repeat it. `policy` replaces [`default_rule()`](#ingest.gate.default_rule).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Decision`](#ingest.gate.Decision)]

### ingest.gate.default_rule(p, policy)

The default classification of one proposal: `(mode, reason)`. Ordered: the first rule that fires wins.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### ingest.gate.read_answer(reply)

How the owner’s reply to an asked change reads: `"yes"`, `"limited"`, `"no"` or `"unclear"`.

`"yes"` is a plain yes, made only of words that agree (“yes, update it”, “ok, go ahead”, “sure”, “👍”):
the change is done. `"limited"` agrees but says more, which may limit or change the ask (“yes, but
only the title”, “yes for now”): told with its words, never done as asked. A wrong “done” costs more
than a wrong “told”, so a word or a sign not known to agree, a question or a trailing “…” keeps a reply
from being a plain yes.

```pycon
>>> [read_answer(r) for r in ("Yes, update it", "ok, go ahead", "yes, only the date", "no, thanks", "ok?")]
['yes', 'yes', 'limited', 'no', 'unclear']
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### ingest.gate.said_yes_or_no(reply)

`"yes"` or `"no"` when a reply opens with one of them alone (before a comma, a stop or a dash), else `None`.

```pycon
>>> said_yes_or_no("No, keep it"), said_yes_or_no("no problem, go ahead")
('no', None)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)
