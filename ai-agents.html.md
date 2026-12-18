# For AI agents

`ingest` ships artifacts for coding agents alongside its code. This page lists
them, says where each lives in the repository, and points at the
machine-readable copies of this documentation.

## Skills

Skills are folders holding a `SKILL.md` (the [Agent Skills](https://agentskills.io) format): a description that tells an agent when to use it and a body with the procedure. Install one into your agent with `gh skill` (any host: `--agent claude-code`, `copilot`, `cursor`, `codex`, `gemini`), or use the copy bundled in the wheel.

### `ingest`

Absorb what arrives for a project (a message, an email, a thread, meeting notes, a transcript, a shared doc, an issue) into its records and knowledge. Use on “absorb this”, “ingest this”, “integrate this”, “process this (the usual way)”, “file this away”, “look up this email and absorb it”, “put this meeting somewhere”, “what have we not integrated”, “did we ever integrate that call”, when a correspond rule queues messages for a project, and to set up a project’s ingest profile or schedule its channels. Files it verbatim with provenance (`ingest file` / `ingest take`), writes takeaways from the fullest source, ties each claim back to decisions, plans, the knowledge base and skills (contradictions, nuances, enhancements), applies what is private and reversible, and puts the rest to the owner once, in one digest. Not for books, papers or research reports (tomes-ingest), a person’s own record (acquaint-digest), or only reading messages (correspond).

```bash
gh skill install thorwhalen/ingest ingest --agent claude-code
```

Source: [`ingest/data/skills/ingest`](https://github.com/thorwhalen/ingest/tree/HEAD/ingest/data/skills/ingest) (bundled with the pip package).

The bundled skills are also on disk after `pip install ingest`, under the package’s `data/skills/` directory; link them into an agent without network access with `skill link-skills <that directory>`.

## Instruction files

Files agents read before working in this repository.

- [`.claude/CLAUDE.md`](https://github.com/thorwhalen/ingest/tree/HEAD/.claude/CLAUDE.md): read by Claude Code

## Machine-readable documentation

This site publishes the same documentation in forms that fit an agent’s context window:

- [`llms.txt`](https://thorwhalen.github.io/ingest/llms.txt): an index of every page with a one-line description ([llms.txt](https://llmstxt.org) format)
- [`ingest.md`](https://thorwhalen.github.io/ingest/ingest.md): the whole documentation as one Markdown file
- `<page>.html.md`: a rendered Markdown twin of every page, advertised from each page’s `<head>` with `<link rel="alternate" type="text/markdown">`
- [`objects.inv`](https://thorwhalen.github.io/ingest/objects.inv): the Sphinx inventory: a symbol-to-URL index (`sphobjinv convert plain objects.inv -`)
