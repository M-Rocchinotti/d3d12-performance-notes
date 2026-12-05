# 08. Tools

Small, standalone tools that turn the lessons of chapters 01-07 and 09 into
something you can run. Each lives in its own repository; this page says which lesson each
one encodes. The descriptions below give each tool's purpose; its own README
is the authority on what it does and how to install and use it.

## In short

| tool | what it is for | lesson |
|---|---|---|
| [frame-judge](#frame-judge) | judge N base runs against N test runs from per-second frame times | [01 L2](01-measuring.md#l2-judge-4-vs-4-on-run-means-with-a-test-that-knows-its-own-limits), [01 L6](01-measuring.md#l6-windows-over-budget-beat-averages) |
| [godot-bench-judge](#godot-bench-judge) | the same way of judging, for Godot projects | [01 L2](01-measuring.md#l2-judge-4-vs-4-on-run-means-with-a-test-that-knows-its-own-limits) |
| [game-screenshot-diff](#game-screenshot-diff) | compare screenshots taken at fixed points across runs | [01 L9](01-measuring.md#l9-rendering-faults-vary-per-run-so-one-clean-run-proves-nothing) |
| [hlsl-wave-size-lint](#hlsl-wave-size-lint) | find wave-size assumptions in HLSL | [06 L2](06-wave-size.md#l2-what-breaks-when-wave64-code-runs-on-32-lanes) |
| [build-bench-gate](#build-bench-gate) | keep builds from running while a benchmark runs | [01 L5](01-measuring.md#l5-the-machine-must-be-quiet) |
| [input-route-replay](#input-route-replay) | replay the same input route on every run | [01 L3](01-measuring.md#l3-the-same-second-is-not-the-same-content) |
| [dirty-page-upload](#dirty-page-upload) | upload only the pages the CPU changed, with a hot/cold policy | [09 L2](09-memory-and-copies.md#l2-the-volume-is-granularity-the-size-of-the-tracking-unit-decides-it), [09 L3](09-memory-and-copies.md#l3-guard-the-cold-ask-only-about-the-hot) |
| [resource-watch](#resource-watch) | log RAM, VRAM and page faults per run and flag runs that cannot be trusted | [09 L9](09-memory-and-copies.md#l9-free-ram-decides-whether-a-run-can-be-trusted), [01 L5](01-measuring.md#l5-the-machine-must-be-quiet) |

The snippet in this repository, [compare_runs.py](../snippets/compare_runs.py),
is a minimal version of the judging step with no dependencies.

## Lessons

### frame-judge

<https://github.com/M-Rocchinotti/frame-judge>

Judges runs the way chapter 01 asks for: drop the warm-up, use every
one-second window, compare run means N vs N, count windows over a budget, and
say "inside the noise" when the data cannot tell.

### godot-bench-judge

<https://github.com/M-Rocchinotti/godot-bench-judge>

The same judging for projects built with the Godot engine, so that engine
changes and project changes are judged on several runs instead of one.

### game-screenshot-diff

<https://github.com/M-Rocchinotti/game-screenshot-diff>

Compares screenshots taken at the same points of a route across runs and
settings, so a rendering fault is counted over runs instead of judged from one
picture.

### hlsl-wave-size-lint

<https://github.com/M-Rocchinotti/hlsl-wave-size-lint>

Searches HLSL for code that silently assumes a wave size: 64-bit lane masks,
lane indices above 31, per-wave shared memory indexed by `/ 64`, and similar
patterns from chapter 06.

### build-bench-gate

<https://github.com/M-Rocchinotti/build-bench-gate>

Makes builds wait until no benchmark is running, and stops a build when a
benchmark starts, so no run is measured next to a compiler.

### input-route-replay

<https://github.com/M-Rocchinotti/input-route-replay>

Replays the same scripted input route on every run, so runs walk the same
path. It cannot make the frames identical (chapter 01, L3), but it removes the
largest difference between runs.

### dirty-page-upload

<https://github.com/M-Rocchinotti/dirty-page-upload>

A Rust crate that keeps a GPU copy of CPU-written memory up to date by
uploading only the pages that changed. Memory that has not been written for a
while is guarded ("cold") and needs no query; memory written recently is
asked about ("hot"), as chapter 09 describes.

### resource-watch

<https://github.com/M-Rocchinotti/resource-watch>

Logs RAM, VRAM and page faults beside a benchmark run and flags runs that
cannot be trusted, for example because free RAM fell too low (chapter 09, L9).

## Checklist

- [ ] Judge with run means and windows over budget, not single runs.
- [ ] Gate builds and other heavy jobs away from benchmark runs.
- [ ] Replay the same route; take screenshots at the same points.
- [ ] Lint shaders for wave-size assumptions before porting them.
- [ ] Upload only changed pages; keep cold memory guarded.
- [ ] Log free RAM, VRAM and page faults with every run; void the runs it flags.

## Not measured

- These tools are written from the lessons above; their own overhead on a
  running benchmark is described in their repositories, not here.
