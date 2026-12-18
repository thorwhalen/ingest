# About this build

This documentation was built on **2026-12-18 07:46 UTC** from commit 766621c on branch main, for **ingest 0.0.5** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.5) is behind the latest release on PyPI (0.0.6): `pip install ingest` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 766621c20fe5df623a79de7ad7f0f4ced3b4b9f8 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 50250735433                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 766621c20fe5df623a79de7ad7f0f4ced3b4b9f8 (in the history of the built commit) |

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

Latest release: 0.0.6, newer than the documented version (0.0.5).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 766621c20fe5df623a79de7ad7f0f4ced3b4b9f8
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
