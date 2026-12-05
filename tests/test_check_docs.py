"""Tests for check_docs.py. Written with unittest so they run under pytest and plain unittest."""

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_docs  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

GOOD_CHAPTER = textwrap.dedent("""\
    # 01. Measuring

    ## In short
    Noise was 3.75 ms **MEASURED**.

    ## Lessons
    ### L1: judge many runs
    See [the tools](02-tools.md#in-short) and [below](#checklist).

    ## Checklist
    - run 4 vs 4

    ## Not measured
    - nothing
    """)

GOOD_TOOLS = textwrap.dedent("""\
    # 02. Tools

    ## In short
    Links only.

    ## Lessons
    None.

    ## Checklist
    - none

    ## Not measured
    - none
    """)

README = "# Notes\n\n- [Measuring](chapters/01-measuring.md)\n- [Tools](chapters/02-tools.md)\n"


class RepoCase(unittest.TestCase):
    """A temporary repository with two clean chapters and a README."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "chapters").mkdir()
        self.write("README.md", README)
        self.write("chapters/01-measuring.md", GOOD_CHAPTER)
        self.write("chapters/02-tools.md", GOOD_TOOLS)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def problems(self, words=()):
        report = check_docs.check_repository(self.root, list(words))
        return [p.format(self.root) for p in report.problems]


class CleanRepo(RepoCase):
    def test_clean_repository_has_no_problems(self):
        self.assertEqual(self.problems(), [])


class Links(RepoCase):
    def test_broken_file_link(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nSee [x](03-missing.md).\n")
        self.assertIn("chapters/02-tools.md:15: broken link: 03-missing.md", self.problems())

    def test_missing_anchor_in_other_file(self):
        text = GOOD_CHAPTER.replace("02-tools.md#in-short", "02-tools.md#no-such-part")
        self.write("chapters/01-measuring.md", text)
        self.assertEqual(self.problems(),
                         ["chapters/01-measuring.md:8: missing anchor: 02-tools.md#no-such-part"])

    def test_missing_anchor_in_same_file(self):
        self.write("chapters/01-measuring.md", GOOD_CHAPTER.replace("(#checklist)", "(#checklists)"))
        self.assertEqual(self.problems(), ["chapters/01-measuring.md:8: missing anchor: #checklists"])

    def test_link_outside_repository(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n[x](../../outside.md)\n")
        self.assertTrue(any("leaves the repository" in p for p in self.problems()))

    def test_external_links_are_not_fetched(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n[x](https://example.invalid/none)\n")
        self.assertEqual(self.problems(), [])

    def test_links_in_code_are_ignored(self):
        block = "\n```md\n[x](missing.md)\n```\n\nInline `[y](missing.md)` too.\n"
        self.write("chapters/02-tools.md", GOOD_TOOLS + block)
        self.assertEqual(self.problems(), [])

    def test_image_links_are_checked(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n![chart](img/none.png)\n")
        self.assertIn("chapters/02-tools.md:15: broken link: img/none.png", self.problems())


class Slugs(unittest.TestCase):
    def test_github_style_slugs(self):
        self.assertEqual(check_docs.slugify("L1: Judge 4 vs 4, not 1 vs 1"), "l1-judge-4-vs-4-not-1-vs-1")
        self.assertEqual(check_docs.slugify("`Signal` and **fences**"), "signal-and-fences")
        self.assertEqual(check_docs.slugify("Read [the docs](x.md) first"), "read-the-docs-first")

    def test_repeated_headings_get_suffixes(self):
        lines = check_docs.prose_lines("# A\n## Notes\n## Notes\n## Notes\n")
        self.assertEqual(check_docs.anchors(lines), {"a", "notes", "notes-1", "notes-2"})


class Forbidden(RepoCase):
    def test_whole_word_and_case_insensitive(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nA Secret word here.\n")
        found = self.problems(["secret"])
        self.assertEqual(found, ["chapters/02-tools.md:15: forbidden word: 'secret'"])

    def test_part_of_a_longer_word_is_allowed(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nsecretary\n")
        self.assertEqual(self.problems(["secret"]), [])

    def test_entries_with_symbols_match_anywhere(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nsaved in D:\\work\\x\n")
        self.assertEqual(len(self.problems(["D:\\work\\"])), 1)

    def test_code_blocks_are_checked_too(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n```\nsecret\n```\n")
        self.assertEqual(len(self.problems(["secret"])), 1)

    def test_word_list_comments_and_blanks(self):
        path = self.write("words.txt", "# comment\n\n  alpha \nbeta\n")
        self.assertEqual(check_docs.load_words([path]), ["alpha", "beta"])

    def test_word_list_with_byte_order_mark(self):
        path = self.root / "words.txt"
        path.write_bytes("\ufeffalpha\r\nbeta\r\n".encode("utf-8"))
        self.assertEqual(check_docs.load_words([path]), ["alpha", "beta"])

    def test_code_examples_and_metadata_are_scanned(self):
        (self.root / "snippets").mkdir()
        (self.root / "examples").mkdir()
        self.write("snippets/tool.py", "x = 1\n# a secret here\n")
        self.write("examples/run1.txt", "40\nsecret\n")
        self.write("pyproject.toml", "name = 'secret'\n")
        self.assertEqual(sorted(self.problems(["secret"])), [
            "examples/run1.txt:2: forbidden word: 'secret'",
            "pyproject.toml:1: forbidden word: 'secret'",
            "snippets/tool.py:2: forbidden word: 'secret'",
        ])

    def test_binary_files_and_word_lists_are_skipped(self):
        (self.root / "img.png").write_bytes(b"\x89PNG\0secret")
        self.write("private.local.txt", "secret\n")
        words = self.write("words.txt", "secret\n")
        report = check_docs.check_repository(self.root, ["secret"], [words])
        self.assertEqual(report.problems, [])
        self.assertEqual(report.scanned, 3)  # README and the two chapters


class Headings(RepoCase):
    def test_missing_section(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS.replace("## Checklist", "## Steps"))
        self.assertIn("chapters/02-tools.md:1: missing section: ## Checklist", self.problems())

    def test_title_number_must_match_file_name(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS.replace("# 02. Tools", "# 2. Tools"))
        self.assertTrue(any("must start with '02. '" in p for p in self.problems()))

    def test_level_jump(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n#### Too deep\n")
        self.assertTrue(any("jumps from 2 to 4" in p for p in self.problems()))

    def test_second_h1(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n# Again\n")
        self.assertIn("chapters/02-tools.md:15: more than one level-1 heading", self.problems())

    def test_heading_inside_code_is_not_a_heading(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n```\n# not a heading\n```\n")
        self.assertEqual(self.problems(), [])

    def test_bad_chapter_file_name(self):
        self.write("chapters/notes.md", GOOD_TOOLS)
        self.assertTrue(any("01-some-name.md" in p for p in self.problems()))


class Labels(RepoCase):
    def test_unknown_label(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nIt took 3 ms **MEASUERD**.\n")
        self.assertTrue(any("unknown label **MEASUERD**" in p for p in self.problems()))

    def test_numbers_without_any_label(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nIt took 3 ms.\n")
        self.assertIn("chapters/02-tools.md:1: chapter quotes numbers but uses no evidence label",
                      self.problems())

    def test_numbers_in_code_do_not_need_a_label(self):
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\n```\nsleep 3 ms\n```\n")
        self.assertEqual(self.problems(), [])


class Index(RepoCase):
    def test_readme_must_link_every_chapter(self):
        self.write("README.md", "# Notes\n\n- [Measuring](chapters/01-measuring.md)\n")
        self.assertEqual(self.problems(), ["README.md:1: README does not link the chapter 02-tools.md"])


class CommandLine(RepoCase):
    def test_exit_codes(self):
        words = self.write("words.txt", "secret\n")
        self.assertEqual(check_docs.main([str(self.root), "--forbidden", str(words)]), 0)
        self.write("chapters/02-tools.md", GOOD_TOOLS + "\nsecret\n")
        self.assertEqual(check_docs.main([str(self.root), "--forbidden", str(words)]), 1)

    def test_missing_word_list_is_a_usage_error(self):
        missing = self.root / "nope.txt"
        self.assertEqual(check_docs.main([str(self.root), "--forbidden", str(missing)]), 2)


class RealRepository(unittest.TestCase):
    def test_this_repository_passes(self):
        lists = [REPO / "tests" / "forbidden_words.txt"]
        report = check_docs.check_repository(REPO, check_docs.load_words(lists), lists)
        self.assertGreaterEqual(len(report.markdown), 10)
        self.assertGreater(report.scanned, len(report.markdown))
        self.assertEqual([p.format(REPO) for p in report.problems], [])


if __name__ == "__main__":
    unittest.main()
