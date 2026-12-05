"""Tests for snippets/compare_runs.py (unittest style, also collected by pytest)."""

import io
import random
import sys
import time
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "snippets"))

import compare_runs as cr  # noqa: E402


def run(name, mean, n=10):
    return cr.RunSummary(name, n, mean, mean, mean, 0)


class Reading(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, text):
        path = self.dir / "run.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_comments_blank_lines_and_csv(self):
        path = self.write("# header\n\n40.5\n41.0, extra column\n  42 \n")
        self.assertEqual(cr.read_run(path), [40.5, 41.0, 42.0])

    def test_bad_line_names_file_and_line(self):
        path = self.write("40\nabc\n")
        with self.assertRaisesRegex(ValueError, r"run.txt:2: not a number: 'abc'"):
            cr.read_run(path)

    def test_non_positive_frame_time_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "must be a positive finite number"):
            cr.read_run(self.write("40\n0\n"))

    def test_nan_and_inf_are_rejected(self):
        for bad in ("nan", "NaN", "inf", "-inf", "Infinity"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"run.txt:2: frame time must be a positive finite"):
                    cr.read_run(self.write(f"30\n{bad}\n30\n"))

    def test_nan_runs_give_an_error_not_a_verdict(self):
        base = [self.dir / f"b{i}.txt" for i in range(4)]
        test = [self.dir / f"t{i}.txt" for i in range(4)]
        for path in base:
            path.write_text("30\n" * 6, encoding="utf-8")
        for path in test:
            path.write_text("nan\n" * 6, encoding="utf-8")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = cr.main(["--base", *map(str, base), "--test", *map(str, test)])
        self.assertEqual(code, 2)
        self.assertIn("positive finite", err.getvalue())

    def test_utf8_byte_order_mark_is_accepted(self):
        path = self.dir / "bom.txt"
        path.write_bytes("﻿30\r\n31.5\r\n".encode("utf-8"))
        self.assertEqual(cr.read_run(path), [30.0, 31.5])

    def test_csv_header_line_is_skipped(self):
        path = self.write("frame_ms,draws\n40.5,7600\n41,8650\n")
        self.assertEqual(cr.read_run(path), [40.5, 41.0])

    def test_header_is_only_skipped_on_the_first_data_line(self):
        with self.assertRaisesRegex(ValueError, r"run.txt:3: not a number: 'frame_ms'"):
            cr.read_run(self.write("40\n41\nframe_ms\n"))


class Statistics(unittest.TestCase):
    def test_steady_part_drops_first_third(self):
        self.assertEqual(cr.steady_part(list(range(9))), [3, 4, 5, 6, 7, 8])
        self.assertEqual(cr.steady_part([1, 2], drop=0), [1, 2])
        with self.assertRaises(ValueError):
            cr.steady_part([1], drop=1)

    def test_percentile_interpolates(self):
        self.assertEqual(cr.percentile([10, 20, 30, 40, 50], 0.5), 30)
        self.assertAlmostEqual(cr.percentile([10, 20], 0.95), 19.5)
        self.assertEqual(cr.percentile([7], 0.95), 7)

    def test_summary_counts_windows_over_budget(self):
        s = cr.summarise("a", [40, 46, 45.5, 50], budget_ms=45.5)
        self.assertEqual((s.windows, s.over_budget), (4, 2))
        self.assertAlmostEqual(s.mean, 45.375)

    def test_empty_run_after_warmup_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no windows left"):
            cr.summarise("a", [], 45.5)


class Permutation(unittest.TestCase):
    def test_complete_separation_four_vs_four(self):
        p = cr.permutation_p([41, 42, 43, 44], [37, 38, 39, 40])
        self.assertAlmostEqual(p, 2 / 70)

    def test_identical_groups_give_p_one(self):
        self.assertEqual(cr.permutation_p([40, 41], [40, 41]), 1.0)

    def test_p_never_falls_below_the_smallest_possible(self):
        rng = random.Random(7)
        for a, b in ((4, 4), (3, 5), (5, 5), (6, 4)):
            floor = cr.smallest_possible_p(a, b)
            for _ in range(30):
                base = [rng.gauss(42, 1.5) for _ in range(a)]
                test = [rng.gauss(41, 1.5) for _ in range(b)]
                p = cr.permutation_p(base, test)
                self.assertGreaterEqual(p, floor - 1e-12)
                self.assertLessEqual(p, 1.0)

    def test_monte_carlo_agrees_with_exact(self):
        base, test = [41, 42.5, 43, 44, 42], [39, 40.5, 41, 40, 41.5]
        exact = cr.permutation_p(base, test)
        sampled = cr.monte_carlo_p(base, test, draws=20_000, seed=1)
        self.assertAlmostEqual(sampled, exact, delta=0.01)

    def test_monte_carlo_p_is_never_zero(self):
        base, test = [50.0] * 12, [30.0] * 12
        self.assertGreater(cr.monte_carlo_p(base, test, draws=1000), 0)

    def test_large_inputs_switch_to_monte_carlo_and_stay_fast(self):
        rng = random.Random(3)
        base = [rng.gauss(42, 1.5) for _ in range(20)]
        test = [rng.gauss(40, 1.5) for _ in range(20)]
        start = time.perf_counter()
        p, method = cr.permutation_test(base, test, draws=20_000)
        self.assertLess(time.perf_counter() - start, 30)
        self.assertTrue(method.startswith("monte carlo"))
        self.assertLess(p, 0.05)
        _, small_method = cr.permutation_test([1, 2, 3, 4], [5, 6, 7, 8])
        self.assertEqual(small_method, "exact")

    def test_smallest_possible_p(self):
        self.assertAlmostEqual(cr.smallest_possible_p(4, 4), 2 / 70)
        self.assertAlmostEqual(cr.smallest_possible_p(3, 3), 0.1)
        self.assertAlmostEqual(cr.smallest_possible_p(1, 1), 1.0)
        self.assertAlmostEqual(cr.smallest_possible_p(3, 5), 1 / 56)


class Verdicts(unittest.TestCase):
    def test_clear_win_with_four_runs(self):
        base = [run("b", m) for m in (41, 42, 43, 44)]
        test = [run("t", m) for m in (37, 38, 39, 40)]
        result = cr.compare(base, test)
        self.assertEqual(result.verdict, "faster")
        self.assertAlmostEqual(result.difference, -4.0)

    def test_clear_loss(self):
        base = [run("b", m) for m in (37, 38, 39, 40)]
        test = [run("t", m) for m in (41, 42, 43, 44)]
        self.assertEqual(cr.compare(base, test).verdict, "slower")

    def test_overlapping_runs_are_noise(self):
        base = [run("b", m) for m in (40, 42, 39, 41)]
        test = [run("t", m) for m in (39.5, 41.5, 40.5, 38.5)]
        self.assertEqual(cr.compare(base, test).verdict, "inside the noise")

    def test_one_vs_one_can_never_win(self):
        result = cr.compare([run("b", 45)], [run("t", 35)])
        self.assertTrue(result.verdict.startswith("too few runs"))

    def test_three_vs_three_can_never_win_either(self):
        base = [run("b", m) for m in (50, 51, 52)]
        test = [run("t", m) for m in (30, 31, 32)]
        self.assertTrue(cr.compare(base, test).verdict.startswith("too few runs"))

    def test_empty_side_is_an_error(self):
        with self.assertRaises(ValueError):
            cr.compare([], [run("t", 40)])


class CommandLine(unittest.TestCase):
    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cr.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def synthetic(self, runs):
        examples = REPO / "examples" / "synthetic"
        base = [str(examples / f"base{i}.txt") for i in range(1, runs + 1)]
        test = [str(examples / f"test{i}.txt") for i in range(1, runs + 1)]
        return self.call("--base", *base, "--test", *test)

    def test_synthetic_four_vs_four_cannot_prove_the_built_in_gain(self):
        code, out, _ = self.synthetic(4)
        self.assertEqual(code, 0)
        self.assertIn("verdict: inside the noise", out)
        self.assertIn("smallest possible with these run counts 0.0286", out)

    def test_synthetic_eight_vs_eight_finds_it(self):
        code, out, _ = self.synthetic(8)
        self.assertEqual(code, 0)
        self.assertIn("verdict: faster", out)

    def test_report_names_the_monte_carlo_method(self):
        base = [run("b", 42 + i % 3) for i in range(12)]
        test = [run("t", 38 + i % 3) for i in range(12)]
        result = cr.compare(base, test)
        self.assertTrue(result.method.startswith("monte carlo"))
        self.assertEqual(result.verdict, "faster")
        self.assertIn("monte carlo", cr.format_report(base, test, result, 45.5))

    def test_missing_file_is_reported(self):
        code, _, err = self.call("--base", "no-such-file.txt", "--test", "no-such-file.txt")
        self.assertEqual(code, 2)
        self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()
