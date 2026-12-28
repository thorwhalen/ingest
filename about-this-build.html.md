# About this build

This documentation was built on **2026-12-28 17:01 UTC** from commit deed8bd on branch main, for **ingest 0.0.18** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.18) is behind the latest release on PyPI (0.0.19): `pip install ingest` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | deed8bd1fd933800fefad15cc281af61b2121b51 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 52342516544                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | deed8bd1fd933800fefad15cc281af61b2121b51 (in the history of the built commit) |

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

Latest release: 0.0.19, newer than the documented version (0.0.18).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout deed8bd1fd933800fefad15cc281af61b2121b51
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
