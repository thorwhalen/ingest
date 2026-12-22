# About this build

This documentation was built on **2026-12-22 17:01 UTC** from commit 64bb68c on branch main, for **ingest 0.0.10** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.10) is behind the latest release on PyPI (0.0.11): `pip install ingest` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 64bb68c41831893c7baf41f1a8b058a8bb4270b0 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 51116694927                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 64bb68c41831893c7baf41f1a8b058a8bb4270b0 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme pydata_sphinx_theme) |
| accent        | #87356b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.11, newer than the documented version (0.0.10).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 64bb68c41831893c7baf41f1a8b058a8bb4270b0
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
