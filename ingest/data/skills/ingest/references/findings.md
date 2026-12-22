# findings.json: the tie-back, as proposals

```json
{
  "record": "20310303__bakery-launch-call",
  "proposals": [
    {
      "verb": "contradicts",
      "target": "docs/decisions/0004-launch-date.md",
      "target_kind": "decision",
      "summary": "the bakery moved the launch to March",
      "current": "launch on 15 January",
      "proposed": "launch in the first week of March",
      "why": "both sides agreed on the call; recommend updating the decision and the plan",
      "evidence": ["transcript.md 00:41: \"March works better for both of us\""],
      "confidence": 0.9,
      "weight": "high",
      "audience": "private",
      "default": "leave the decision unchanged and note the call in the record"
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `verb` | `new` (not held anywhere), `confirms`, `refines` (a nuance, a difference of scope), `extends` (an enhancement), `contradicts` (a real disagreement), `supersedes` (staleness: the world changed), `noop` |
| `target`, `target_kind` | the file, issue or skill concerned; its kind as in the profile (`decision`, `spec`, `facts`, `questions`, `kb`, `plan`, `focus`, `research`, `skill`, `notes`) |
| `current`, `proposed`, `why` | what it says now, what it should say, and your recommendation |
| `evidence` | short quotes or references into the record's raw parts |
| `confidence` | 0 to 1: how sure you are the claim and the classification are right |
| `weight` | `low`, `medium`, `high`: how much it matters if this is wrong |
| `audience` | `private`, `shared`, `public`: who reads the target. The gate also looks the target up in the profile and keeps the stricter of the two, so leaving it out is safe |
| `entrenched`, `sends`, `deletes`, `money` | flags that force an `ask` |
| `candidate` | `true` when code matched it and nobody has read it yet (`ingest lint`): the gate puts it in the digest and nothing is changed or asked. Read it, then drop the finding or remove the flag |
| `default` | what happens if the owner never answers (the ask expires into it) |
| `place` | where in the target the change goes (a heading, a line, a claim id) |
| `may_be_shown_to` | who may see this finding (the source's own limit, e.g. `owner` for a third party's private figures) |
| `key` | optional; derived from verb, target and `proposed` (or `place`), so the same change, worded otherwise, is never asked twice; an answered or expired ask stays settled |

Outcomes a checker may return besides the verbs ("no evidence", "could not tell", "refused") are not proposals: list them under `"unresolved": [...]` with what is missing, and they go into the takeaways' open questions. The gate (`ingest gate`) reads only the fields above; extra fields are kept in the file and ignored.
