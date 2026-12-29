# About this build

This documentation was built on **2026-12-29 07:25 UTC** from commit 202b3ff on branch main, for **ingest 0.0.24** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.24) is ahead of the latest release on PyPI (0.0.23): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 202b3ff09cbe75d084243830c3656279874566ba |
| Branch              | main                                     |
| Tags at this commit | 0.0.24                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/ingest     |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/ingest                                                             |
| Run          | 52472284971                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | dcbbf55537865209a8233435d5a8b992c2fbd049 (in the history of the built commit) |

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

Latest release: 0.0.23, older than the documented version (0.0.24).

## Reproduce

```bash
git clone https://github.com/thorwhalen/ingest && cd ingest
git checkout 202b3ff09cbe75d084243830c3656279874566ba
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
