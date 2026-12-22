# About this build

This documentation was built on **2026-12-22 17:12 UTC** from commit 8e144a5 on branch main, for **ingest 0.0.12** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.12) is ahead of the latest release on PyPI (0.0.11): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 8e144a54bca7761fe17ea90400b218c87032f914 |
| Branch              | main                                     |
| Tags at this commit | 0.0.12                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 51119182069                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 23d93dfe45ab35e98f25c25812d695bcc431f01f (in the history of the built commit) |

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

Latest release: 0.0.11, older than the documented version (0.0.12).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 8e144a54bca7761fe17ea90400b218c87032f914
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
