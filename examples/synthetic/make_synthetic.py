"""Write the SYNTHETIC example runs used in the README (not measurements).

Base runs: steady level 41 ms, a slower warm-up, per-run offsets of a few ms
(run-to-run noise), per-second jitter and rare spikes.
Test runs: the same, 2.5 ms faster. Eight runs per side.

    python examples/synthetic/make_synthetic.py
"""

import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECONDS = 240


def make_run(rng: random.Random, level: float) -> list[float]:
    offset = rng.gauss(0, 1.3)               # run-to-run noise
    values = []
    for second in range(SECONDS):
        warmup = 9.0 * max(0.0, 1 - second / 60)
        spike = rng.choice((0.0,) * 60 + (25.0,))
        values.append(level + offset + warmup + rng.gauss(0, 1.5) + spike)
    return values


def main() -> None:
    rng = random.Random(20261205)
    for side, level in (("base", 41.0), ("test", 38.5)):
        for index in range(1, 9):
            lines = ["# SYNTHETIC example data, not a measurement: one frame time (ms) per second"]
            lines += [f"{v:.2f}" for v in make_run(rng, level)]
            (HERE / f"{side}{index}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
