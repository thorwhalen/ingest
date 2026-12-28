# About this build

This documentation was built on **2026-12-28 17:31 UTC** from commit 109a1db on branch main, for **ingest 0.0.22** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 109a1db8a2e992d0b534af127b83951a6afb8235 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 52347846413                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 109a1db8a2e992d0b534af127b83951a6afb8235 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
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

Latest release: 0.0.22, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 109a1db8a2e992d0b534af127b83951a6afb8235
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
