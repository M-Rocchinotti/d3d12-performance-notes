# d3d12-performance-notes

Measured lessons from two weeks of optimizing a D3D12 renderer: how to benchmark
honestly and which D3D12 tricks did and did not move frame time.

## Why this exists

For two weeks, work went into optimizing a large D3D12 renderer: a translation layer
that runs a big, multi-threaded 3D application on Windows through Direct3D 12.
The goal was a steady 30 frames per second. It was not reached. What remained
was a large pile of careful measurements, and most of them are useful to anyone
who profiles a D3D12 renderer:

- The noise between two identical runs was about 3.75 ms. Most "wins" judged
  from single runs before that was known were noise.
- The frame was bound by one CPU submission thread and a late fence, so many
  textbook D3D12 tricks (fewer barriers, real fence waits, latency sleep)
  measured neutral, some made things worse, and upscaling was predicted
  neutral by the frame model (it was not run).
- A simple model of the frame loop would have predicted most of those
  outcomes before anything was built.

These notes keep the numbers, label each one, and say what was **not**
measured, so you can reuse the method without repeating the mistakes.

## Contents

| chapter | what you learn |
|---|---|
| [01. Measuring honestly](chapters/01-measuring.md) | run-to-run noise, 4 vs 4 judging, warm-up, quiet machines, windows over budget, faults that vary per run |
| [02. Frame-loop math](chapters/02-frame-loop-math.md) | finding the bound, the `2 x frame = A + D + T + W` loop, why savings came out at 0.2-0.4 |
| [03. CPU-GPU sync](chapters/03-cpu-gpu-sync.md) | spinning vs waiting on fences, invisible waits, latency tools, GPU idle as an upscaling test |
| [04. Barriers and memory](chapters/04-barriers-and-memory.md) | dropping barriers, write-combined reads, page guards, MB per frame, overlapping memory counts |
| [05. Pipelines](chapters/05-pipelines.md) | compile up front vs on first bind, pipeline libraries, stale caches, the driver's cache |
| [06. Wave size](chapters/06-wave-size.md) | wave64 code on 32-lane waves: what breaks, pair-in-lane mapping, its cost |
| [07. What did not work](chapters/07-what-did-not-work.md) | every idea that measured neutral or worse, with its number |
| [08. Tools](chapters/08-tools.md) | small sibling tools that put these lessons into practice, among them [dirty-page-upload](https://github.com/M-Rocchinotti/dirty-page-upload) (upload only changed pages, hot/cold policy) and [resource-watch](https://github.com/M-Rocchinotti/resource-watch) (RAM, VRAM and page-fault logger that flags untrustworthy runs) |
| [09. Memory and copies](chapters/09-memory-and-copies.md) | copy volume and ms per MB, dirty tracking and hot/cold guards, page faults, VRAM pooling, descriptor memos, pipelines in memory, free RAM and run trust |

## Features

- Nine chapters, each with the same parts: **In short**, **Lessons**,
  **Checklist**, **Not measured**.
- Every result in the **Lessons** sections carries a label (the short
  **In short** lists repeat those results without labels):

  | label | meaning |
  |---|---|
  | **MEASURED** | read from a log, a counter or a profiler of a real run |
  | **DERIVED** | computed from measured numbers; the formula is given or obvious |
  | **GUESS** | an explanation or estimate that no run has confirmed |
  | **KNOWN** | documented API or hardware behaviour, not measured here |

- Copy-paste snippets (MIT): a pipeline-library pattern, fence waits, an HLSL
  wave-size example, and [snippets/compare_runs.py](snippets/compare_runs.py),
  a dependency-free script that judges N vs N runs with a permutation test:
  exact up to 200,000 splits of the runs (10 vs 10), a seeded Monte Carlo test
  with 100,000 draws above that, so 20 vs 20 still takes seconds.
- A docs checker, [tests/check_docs.py](tests/check_docs.py), that keeps the
  chapters consistent: relative links and anchors resolve, headings and
  sections are present, labels are spelled right, and no forbidden word
  appears in any text file of the repository (Markdown, code, examples,
  metadata).

## Requirements

- To read: nothing but a Markdown viewer (GitHub renders everything).
- To run the snippet and the checks: Python 3.10 or newer, standard library only.
- To run the tests with pytest: `pytest` 7 or newer (optional; the tests are
  plain `unittest` tests and also run without it).

## Installation

```sh
git clone https://github.com/M-Rocchinotti/d3d12-performance-notes.git
cd d3d12-performance-notes
```

Optional, to get the `compare-runs` command on your path:

```sh
python -m pip install .
```

## Configuration

Nothing is required. Two things can be adjusted:

- `compare_runs.py`: `--budget` (ms per window that counts as "over budget",
  default 45.5) and `--drop` (share of each run dropped as warm-up, default 1/3).
  Input: one file per run, one frame time in ms per line. Blank lines and
  lines starting with `#` are skipped; for CSV only the first column is read
  and a first line that is not a number (a header such as `frame_ms,draws`) is
  skipped. UTF-8 with or without a byte-order mark. `nan`, `inf`, 0 and
  negative values are errors.
- `check_docs.py`: the public word list is
  [tests/forbidden_words.txt](tests/forbidden_words.txt) (local paths, unfinished
  text, secrets). For private names, keep a second list **outside** the
  repository (or in a git-ignored `*.local.txt` file) and pass it with
  `--forbidden`.

## Usage

Read the chapters in order, or jump in from [the contents](#contents).

Judge 4 base runs against 4 test runs. The files hold one frame time in ms per
second; the example data is **synthetic** and has a built-in gain of 2.5 ms
with realistic run-to-run noise:

```sh
python snippets/compare_runs.py \
  --base examples/synthetic/base1.txt examples/synthetic/base2.txt examples/synthetic/base3.txt examples/synthetic/base4.txt \
  --test examples/synthetic/test1.txt examples/synthetic/test2.txt examples/synthetic/test3.txt examples/synthetic/test4.txt
```

```text
run              windows    mean  median     p95   >45.5
base base1           160   42.84   42.34   45.02       5
base base2           160   41.20   40.58   43.11       5
base base3           160   42.73   42.72   44.88       6
base base4           160   40.06   39.64   42.05       3
test test1           160   40.52   39.83   42.84       4
test test2           160   39.13   38.74   41.39       3
test test3           160   38.41   38.24   40.84       1
test test4           160   39.28   38.80   41.62       3

mean of run means: base 41.71 ms, test 39.34 ms, difference -2.37 ms
windows over 45.5 ms: base 19, test 11
permutation p = 0.0571 (smallest possible with these run counts 0.0286)
verdict: inside the noise
```

The gain is real, but 4 vs 4 cannot prove it against that noise. With all 8
runs per side (`--base examples/synthetic/base*.txt --test examples/synthetic/test*.txt`):

```text
mean of run means: base 41.68 ms, test 39.75 ms, difference -1.92 ms
windows over 45.5 ms: base 31, test 21
permutation p = 0.00622 (smallest possible with these run counts 0.000155)
verdict: faster
```

One run against one run can never be judged:

```text
permutation p = 1 (smallest possible with these run counts 1)
verdict: too few runs: 1 vs 1 can never reach p <= 0.05; use at least 4 vs 4
```

Check the documentation (exit code 0 = clean, 1 = problems, 2 = bad input):

```sh
python tests/check_docs.py
python tests/check_docs.py --forbidden tests/forbidden_words.txt --forbidden ../private-words.txt
```

```text
checked 12 Markdown files, scanned 37 text files for 11 forbidden words: OK
```

The word scan skips binary files, the word lists you pass, the public list in
`tests/` and any git-ignored `*.local.txt` file.

Above 10 vs 10 runs the judge samples splits instead of listing them all, and
says so:

```text
permutation p = 0.357 (smallest possible with these run counts 1e-05; monte carlo, 100000 draws)
verdict: inside the noise
```

Run the tests:

```sh
python -I -m pytest          # with pytest installed
python -I -m unittest discover -s tests   # standard library only
```

```text
Ran 60 tests in 0.5s

OK
```

## Project structure

```text
README.md                 this file: index, method, usage
CHANGELOG.md              version history
LICENSE                   MIT, for code and snippets
LICENSE-DOCS.md           CC BY 4.0, for the text
chapters/01-...09-*.md    the nine chapters
snippets/compare_runs.py  N vs N run judging (stdlib only, MIT)
examples/synthetic/       synthetic run files for the usage example, and their generator
tests/check_docs.py       Markdown checker (links, anchors, headings, labels, words)
tests/forbidden_words.txt public word list for the checker
tests/test_*.py           unittest/pytest tests for the checker and the snippet
pyproject.toml            package metadata, `compare-runs` console script, pytest settings
```

## Troubleshooting

- **`check_docs.py` reports "missing anchor"**: anchors follow GitHub's rules:
  lower case, punctuation removed, spaces become `-`, repeated headings get
  `-1`, `-2`. Rename the link, not the heading, unless the heading is wrong.
- **"chapter quotes numbers but uses no evidence label"**: add **MEASURED**,
  **DERIVED**, **GUESS** or **KNOWN** where the numbers are.
- **`compare_runs.py` says "too few runs"**: with an exact permutation test,
  3 vs 3 can never reach p <= 0.05. Run at least 4 per side.
- **`compare_runs.py` says "no windows left after dropping the warm-up"**: the
  run file is too short for `--drop`; lower it or record longer runs.
- **"frame time must be a positive finite number: 'nan'"**: the logger wrote
  `nan`, `inf`, 0 or a negative value. Fix the logger or remove those lines;
  the judge refuses them instead of giving a verdict on them.
- **"not a number: '...'" on line 1 of a file written by Excel or PowerShell**:
  a byte-order mark is accepted, so check for a second header line or a
  different delimiter (only `,` is understood).
- **The p value changes slightly with the number of runs above 10 vs 10**:
  that is the Monte Carlo test (fixed seed, so the same input always gives the
  same p). Its resolution is about 1 in 100,000.
- **`No module named pytest`**: use `python -I -m unittest discover -s tests`,
  or install pytest.

## Version

v0.1.0 (see [CHANGELOG.md](CHANGELOG.md)).

## License

The text is licensed under CC BY 4.0 ([LICENSE-DOCS.md](LICENSE-DOCS.md)).
Code and snippets, including code blocks in the chapters, are licensed under
MIT ([LICENSE](LICENSE)). Copyright (c) 2026 M-Rocchinotti.
