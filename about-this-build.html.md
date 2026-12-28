# About this build

This documentation was built on **2026-12-28 17:24 UTC** from commit 4d1400e on branch main, for **ingest 0.0.21** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 4d1400e327c99ee839ae1b5c4a0a69d0331811f8 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 52346703190                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 4d1400e327c99ee839ae1b5c4a0a69d0331811f8 (in the history of the built commit) |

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

Latest release: 0.0.21, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 4d1400e327c99ee839ae1b5c4a0a69d0331811f8
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
