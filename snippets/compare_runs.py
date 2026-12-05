"""compare_runs.py: judge N base runs against N test runs on per-second frame times.

Each input file holds one run: one frame time in milliseconds per line, one line
per measured window (for example one per second). Blank lines and lines starting
with '#' are ignored; for CSV input only the first column is read.

What it does, and why (see chapters/01-measuring.md):
  * drops the first third of every run (warm-up and pipeline compiles),
  * summarises each run: mean, median, 95th percentile, windows over a budget,
  * compares the run MEANS of both sides with an exact permutation test, so a
    difference is only called real when it is unlikely to be run-to-run noise.

Standard library only. Python >= 3.10.
"""

from __future__ import annotations

import argparse
import itertools
import statistics
import sys
from math import comb
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BUDGET_MS = 45.5   # one window over this counts as "over budget"
DEFAULT_DROP = 1 / 3       # share of each run thrown away as warm-up
MIN_RUNS_PER_SIDE = 4


@dataclass(frozen=True)
class RunSummary:
    name: str
    windows: int
    mean: float
    median: float
    p95: float
    over_budget: int


@dataclass(frozen=True)
class Comparison:
    base_mean: float
    test_mean: float
    difference: float      # test - base, in ms; negative = test is faster
    p_value: float         # exact two-sided permutation test on run means
    smallest_p: float      # the best p these run counts can ever give
    verdict: str


def read_run(path: Path) -> list[float]:
    """Read one run file. Raises ValueError naming the line that is not a number."""
    values = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        field = line.split(",", 1)[0].strip()
        try:
            value = float(field)
        except ValueError:
            raise ValueError(f"{path}:{number}: not a number: {field!r}") from None
        if value <= 0:
            raise ValueError(f"{path}:{number}: frame time must be positive: {value}")
        values.append(value)
    return values


def steady_part(values: list[float], drop: float = DEFAULT_DROP) -> list[float]:
    """The run without its first `drop` share (warm-up)."""
    if not 0 <= drop < 1:
        raise ValueError(f"drop must be in [0, 1): {drop}")
    return values[int(len(values) * drop):]


def percentile(values: list[float], share: float) -> float:
    """Linear-interpolated percentile, share in [0, 1]."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("no values")
    position = (len(ordered) - 1) * share
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def summarise(name: str, values: list[float], budget_ms: float) -> RunSummary:
    if not values:
        raise ValueError(f"{name}: no windows left after dropping the warm-up")
    return RunSummary(
        name=name,
        windows=len(values),
        mean=statistics.fmean(values),
        median=statistics.median(values),
        p95=percentile(values, 0.95),
        over_budget=sum(1 for v in values if v > budget_ms),
    )


def permutation_p(base: list[float], test: list[float]) -> float:
    """Exact two-sided permutation test on the difference of group means.

    Every way of splitting all run means into a 'test' group of the same size is
    tried; p is the share of splits whose |difference| is at least the observed one.
    """
    pooled = base + test
    observed = abs(statistics.fmean(test) - statistics.fmean(base))
    total = sum(pooled)
    k, n = len(test), len(pooled)
    hits = splits = 0
    for chosen in itertools.combinations(range(n), k):
        test_sum = sum(pooled[i] for i in chosen)
        difference = abs(test_sum / k - (total - test_sum) / (n - k))
        splits += 1
        if difference >= observed - 1e-12:
            hits += 1
    return hits / splits


def compare(base: list[RunSummary], test: list[RunSummary], alpha: float = 0.05) -> Comparison:
    if not base or not test:
        raise ValueError("need at least one run on each side")
    base_means = [run.mean for run in base]
    test_means = [run.mean for run in test]
    p_value = permutation_p(base_means, test_means)
    smallest_p = smallest_possible_p(len(base), len(test))
    difference = statistics.fmean(test_means) - statistics.fmean(base_means)
    if smallest_p > alpha:
        verdict = (f"too few runs: {len(base)} vs {len(test)} can never reach p <= {alpha}; "
                   f"use at least {MIN_RUNS_PER_SIDE} vs {MIN_RUNS_PER_SIDE}")
    elif p_value <= alpha:
        verdict = "faster" if difference < 0 else "slower"
    else:
        verdict = "inside the noise"
    return Comparison(statistics.fmean(base_means), statistics.fmean(test_means),
                      difference, p_value, smallest_p, verdict)


def smallest_possible_p(a: int, b: int) -> float:
    """Best p the permutation test can give for a vs b runs.

    Only the most extreme split (and, for equal sides, its mirror) can match the
    observed difference, so p can never fall below this, whatever the data.
    """
    return (2 if a == b else 1) / comb(a + b, b)


def format_report(base: list[RunSummary], test: list[RunSummary], result: Comparison,
                  budget_ms: float) -> str:
    lines = [f"{'run':<16}{'windows':>8}{'mean':>8}{'median':>8}{'p95':>8}{'>' + format(budget_ms, 'g'):>8}"]
    for side, runs in (("base", base), ("test", test)):
        for run in runs:
            lines.append(f"{side + ' ' + run.name:<16}{run.windows:>8}{run.mean:>8.2f}"
                         f"{run.median:>8.2f}{run.p95:>8.2f}{run.over_budget:>8}")
    over_base = sum(run.over_budget for run in base)
    over_test = sum(run.over_budget for run in test)
    lines += [
        "",
        f"mean of run means: base {result.base_mean:.2f} ms, test {result.test_mean:.2f} ms, "
        f"difference {result.difference:+.2f} ms",
        f"windows over {budget_ms:g} ms: base {over_base}, test {over_test}",
        f"permutation p = {result.p_value:.3g} (smallest possible with these run counts {result.smallest_p:.3g})",
        f"verdict: {result.verdict}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Judge base runs against test runs.")
    parser.add_argument("--base", nargs="+", type=Path, required=True, help="base run files")
    parser.add_argument("--test", nargs="+", type=Path, required=True, help="test run files")
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET_MS,
                        help=f"window budget in ms (default {DEFAULT_BUDGET_MS})")
    parser.add_argument("--drop", type=float, default=DEFAULT_DROP,
                        help="share of each run dropped as warm-up (default 1/3)")
    args = parser.parse_args(argv)
    try:
        base = [summarise(p.stem, steady_part(read_run(p), args.drop), args.budget) for p in args.base]
        test = [summarise(p.stem, steady_part(read_run(p), args.drop), args.budget) for p in args.test]
        result = compare(base, test)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(format_report(base, test, result, args.budget))
    return 0


if __name__ == "__main__":
    sys.exit(main())
