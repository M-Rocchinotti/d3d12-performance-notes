# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-05

### Added

- Chapters 01-09: measuring, frame-loop math, CPU-GPU sync, barriers and
  memory, pipelines, wave size, what did not work, tools, memory and copies.
- Chapter 09: copy volume and ms per MB, tracking granularity, hot/cold
  guarding, page-fault cost, GPU reads of system memory, pooled and placed
  VRAM, descriptor table memos and slot rings, pipelines in memory, free RAM
  and run trust, and the risk of "nothing compared, nothing read back"; each
  item with its number and verdict (kept, neutral, dropped).
- Chapter 08 and the README link the sibling repositories dirty-page-upload
  and resource-watch.
- Evidence labels MEASURED, DERIVED, GUESS and KNOWN on every result in the
  Lessons sections.
- `snippets/compare_runs.py`: N vs N run judging with warm-up drop, windows
  over budget and a permutation test, exact up to 200,000 splits and seeded
  Monte Carlo (100,000 draws) above that (standard library only). Rejects
  `nan`, `inf`, 0 and negative frame times; reads UTF-8 with a byte-order mark
  and skips a CSV header line.
- Synthetic example runs and their generator.
- `tests/check_docs.py`: Markdown checker for links, anchors, headings,
  sections and labels, and a forbidden-word scan over every text file of the
  repository, with unittest/pytest tests.
- Licences: CC BY 4.0 for the text, MIT for the code (snippets, tests,
  examples, code blocks).

### Fixed before the first release

- Chapter 02: the loop table and its check now use the same runs, name every
  term and say which ones are measured; the floor in L6 is recomputed from
  those numbers.
- Chapters 01, 04 and 07: one description and one number for the same
  diagnostic and the same change; no synthetic number labelled as derived.
- Chapter 05: the pipeline-library snippet checks every HRESULT, works
  without library support and explains why names must include a desc hash.
- Chapters 03 and 05: wording about the workload kept generic.
