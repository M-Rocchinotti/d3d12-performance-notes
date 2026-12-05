"""Check the Markdown files of this repository.

Checks:
  * relative links (and images) point to files that exist inside the repository,
    and `#anchors` point to headings that exist (GitHub slug rules);
  * no forbidden word from one or more word lists appears in ANY text file of the
    repository (Markdown, code, examples, metadata); binary files, the word lists
    themselves and git-ignored *.local.txt lists are skipped;
  * headings: one H1 first, no skipped levels; chapters also need their H1 number
    to match the file name and the standard sections (In short, Lessons, Checklist,
    Not measured);
  * evidence labels: bold upper-case tags must be MEASURED, DERIVED, GUESS or KNOWN,
    and a chapter that quotes numbers with units must use at least one label;
  * README.md links every chapter.

Usage:
  python tests/check_docs.py [ROOT] [--forbidden FILE ...]

Exit code 0 = clean, 1 = problems found, 2 = bad arguments or unreadable input.
Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CHAPTER_DIR = "chapters"
REQUIRED_CHAPTER_SECTIONS = ("In short", "Lessons", "Checklist", "Not measured")
LABELS = frozenset({"MEASURED", "DERIVED", "GUESS", "KNOWN"})
SKIP_DIRS = frozenset({".git", ".venv", "venv", "build", "dist", ".pytest_cache", ".ruff_cache",
                       "__pycache__", "node_modules"})
PUBLIC_WORD_LIST = Path("tests") / "forbidden_words.txt"
LOCAL_LIST_SUFFIX = ".local.txt"

FENCE_RE = re.compile(r"^\s*(```|~~~)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK_RE = re.compile(r"!?\[(?:[^\]\\]|\\.)*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
INLINE_CODE_RE = re.compile(r"`+[^`]*`+")
BOLD_TAG_RE = re.compile(r"\*\*([A-Z][A-Z_]{3,})\*\*")
NUMBER_WITH_UNIT_RE = re.compile(r"\d\s?(ms|MB|GB|KB|%)\b")
CHAPTER_NAME_RE = re.compile(r"^(\d{2})-[a-z0-9-]+\.md$")
EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "ftp://")


@dataclass(frozen=True)
class Problem:
    path: Path
    line: int
    message: str

    def format(self, root: Path) -> str:
        try:
            shown = self.path.relative_to(root).as_posix()
        except ValueError:
            shown = self.path.as_posix()
        return f"{shown}:{self.line}: {self.message}"


def prose_lines(text: str) -> list[tuple[int, str]]:
    """Lines outside fenced code blocks, with inline code removed. 1-based numbers."""
    result = []
    in_fence = False
    fence_marker = ""
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE_RE.match(line)
        if match:
            if not in_fence:
                in_fence, fence_marker = True, match.group(1)
                continue
            if match.group(1) == fence_marker:
                in_fence = False
                continue
        if not in_fence:
            result.append((number, INLINE_CODE_RE.sub("", line)))
    return result


def slugify(heading: str) -> str:
    """GitHub-style anchor for a heading text (without the duplicate suffix)."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # [text](url) -> text
    text = text.replace("`", "").replace("*", "")
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def headings(lines: list[tuple[int, str]]) -> list[tuple[int, int, str]]:
    """(line number, level, text) for every ATX heading."""
    found = []
    for number, line in lines:
        match = HEADING_RE.match(line)
        if match:
            found.append((number, len(match.group(1)), match.group(2)))
    return found


def anchors(lines: list[tuple[int, str]]) -> set[str]:
    """All anchors of a file, with GitHub's -1, -2 suffixes for repeated headings."""
    seen: dict[str, int] = {}
    result = set()
    for _, _, text in headings(lines):
        slug = slugify(text)
        count = seen.get(slug, 0)
        result.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return result


def load_words(paths: list[Path]) -> list[str]:
    """Read word lists: one entry per line, '#' starts a comment line."""
    words = []
    for path in paths:
        for raw in path.read_text(encoding="utf-8-sig").splitlines():
            entry = raw.strip()
            if entry and not entry.startswith("#"):
                words.append(entry)
    return words


def word_pattern(entry: str) -> re.Pattern[str]:
    """Whole-word match for plain words, substring match for anything with symbols."""
    escaped = re.escape(entry)
    if re.fullmatch(r"[\w ]+", entry):
        return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def check_forbidden(path: Path, text: str, words: list[str]) -> list[Problem]:
    problems = []
    patterns = [(entry, word_pattern(entry)) for entry in words]
    for number, line in enumerate(text.splitlines(), start=1):
        for entry, pattern in patterns:
            if pattern.search(line):
                problems.append(Problem(path, number, f"forbidden word: {entry!r}"))
    return problems


class AnchorCache:
    """Anchors per Markdown file, read once."""

    def __init__(self) -> None:
        self._cache: dict[Path, set[str]] = {}

    def get(self, path: Path) -> set[str]:
        key = path.resolve()
        if key not in self._cache:
            self._cache[key] = anchors(prose_lines(key.read_text(encoding="utf-8-sig")))
        return self._cache[key]


def check_links(path: Path, lines: list[tuple[int, str]], root: Path,
                cache: AnchorCache) -> list[Problem]:
    problems = []
    root = root.resolve()
    for number, line in lines:
        for match in LINK_RE.finditer(line):
            target = match.group(1)
            if target.startswith(EXTERNAL_PREFIXES):
                continue
            file_part, _, anchor = target.partition("#")
            if file_part:
                resolved = (path.parent / file_part).resolve()
                if not resolved.is_relative_to(root):
                    problems.append(Problem(path, number, f"link leaves the repository: {target}"))
                    continue
                if not resolved.exists():
                    problems.append(Problem(path, number, f"broken link: {target}"))
                    continue
            else:
                resolved = path.resolve()
            if anchor and resolved.suffix == ".md" and anchor not in cache.get(resolved):
                problems.append(Problem(path, number, f"missing anchor: {target}"))
    return problems


def check_headings(path: Path, lines: list[tuple[int, str]], is_chapter: bool) -> list[Problem]:
    found = headings(lines)
    if not found:
        return [Problem(path, 1, "no headings")]
    problems = []
    first_line, first_level, first_text = found[0]
    if first_level != 1:
        problems.append(Problem(path, first_line, "the first heading must be a level-1 heading"))
    for number, level, _ in found[1:]:
        if level == 1:
            problems.append(Problem(path, number, "more than one level-1 heading"))
    previous = found[0][1]
    for number, level, text in found[1:]:
        if level > previous + 1:
            problems.append(Problem(path, number, f"heading level jumps from {previous} to {level}: {text}"))
        previous = level
    if is_chapter:
        problems += check_chapter_headings(path, found)
    return problems


def check_chapter_headings(path: Path, found: list[tuple[int, int, str]]) -> list[Problem]:
    problems = []
    name = CHAPTER_NAME_RE.match(path.name)
    first_line, _, first_text = found[0]
    if name is None:
        problems.append(Problem(path, 1, "chapter file name must look like 01-some-name.md"))
    elif not first_text.startswith(f"{name.group(1)}. "):
        problems.append(Problem(path, first_line,
                                f"chapter title must start with '{name.group(1)}. ' (file name)"))
    sections = [text for _, level, text in found if level == 2]
    for required in REQUIRED_CHAPTER_SECTIONS:
        if required not in sections:
            problems.append(Problem(path, 1, f"missing section: ## {required}"))
    return problems


def check_labels(path: Path, lines: list[tuple[int, str]], is_chapter: bool) -> list[Problem]:
    problems = []
    used = set()
    has_numbers = False
    for number, line in lines:
        for match in BOLD_TAG_RE.finditer(line):
            tag = match.group(1)
            if tag in LABELS:
                used.add(tag)
            else:
                allowed = ", ".join(sorted(LABELS))
                problems.append(Problem(path, number, f"unknown label **{tag}** (allowed: {allowed})"))
        if NUMBER_WITH_UNIT_RE.search(line):
            has_numbers = True
    if is_chapter and has_numbers and not used:
        problems.append(Problem(path, 1, "chapter quotes numbers but uses no evidence label"))
    return problems


def check_index(root: Path, chapters: list[Path]) -> list[Problem]:
    readme = root / "README.md"
    if not readme.exists():
        return [Problem(readme, 1, "README.md is missing")]
    lines = prose_lines(readme.read_text(encoding="utf-8-sig"))
    linked = set()
    for _, line in lines:
        for match in LINK_RE.finditer(line):
            file_part = match.group(1).partition("#")[0]
            if file_part and not file_part.startswith(EXTERNAL_PREFIXES):
                linked.add((root / file_part).resolve())
    return [Problem(readme, 1, f"README does not link the chapter {chapter.name}")
            for chapter in chapters if chapter.resolve() not in linked]


def _skipped_dir(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts[:-1]
    return bool(SKIP_DIRS.intersection(parts)) or any(part.endswith(".egg-info") for part in parts)


def markdown_files(root: Path) -> list[Path]:
    return [path for path in sorted(root.rglob("*.md")) if not _skipped_dir(path, root)]


def read_text_file(path: Path) -> str | None:
    """The file as text, or None for a binary file (NUL byte or not UTF-8)."""
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def text_files(root: Path, skip: set[Path]) -> list[tuple[Path, str]]:
    """Every text file below root, except skipped folders, word lists and binaries."""
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or _skipped_dir(path, root):
            continue
        if path.resolve() in skip or path.name.endswith(LOCAL_LIST_SUFFIX):
            continue
        text = read_text_file(path)
        if text is not None:
            found.append((path, text))
    return found


@dataclass(frozen=True)
class Report:
    markdown: list[Path]
    scanned: int          # text files scanned for forbidden words
    problems: list[Problem]


def check_repository(root: Path, words: list[str], word_lists: Sequence[Path] = ()) -> Report:
    """Run every check: structure checks on Markdown, the word scan on all text files.

    The word lists themselves (and the public list in tests/) are not scanned.
    """
    skip = {path.resolve() for path in word_lists} | {(root / PUBLIC_WORD_LIST).resolve()}
    problems: list[Problem] = []
    scanned = text_files(root, skip)
    for path, text in scanned:
        problems += check_forbidden(path, text, words)

    files = markdown_files(root)
    chapter_dir = (root / CHAPTER_DIR).resolve()
    chapters = [path for path in files if path.parent.resolve() == chapter_dir]
    cache = AnchorCache()
    for path in files:
        lines = prose_lines(path.read_text(encoding="utf-8-sig"))
        is_chapter = path in chapters
        problems += check_links(path, lines, root, cache)
        problems += check_headings(path, lines, is_chapter)
        problems += check_labels(path, lines, is_chapter)
    if chapters:
        problems += check_index(root, chapters)
    return Report(files, len(scanned), problems)


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Check the Markdown files of this repository.")
    parser.add_argument("root", nargs="?", type=Path, default=here.parent,
                        help="repository root (default: the folder above tests/)")
    parser.add_argument("--forbidden", action="append", type=Path, default=None, metavar="FILE",
                        help="word list (repeatable; default: tests/forbidden_words.txt)")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if not root.is_dir():
        print(f"error: not a folder: {root}", file=sys.stderr)
        return 2
    lists = args.forbidden or [here / "forbidden_words.txt"]
    try:
        words = load_words(lists)
        report = check_repository(root, words, lists)
    except (OSError, UnicodeDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    for problem in report.problems:
        print(problem.format(root))
    status = "OK" if not report.problems else f"{len(report.problems)} problem(s)"
    print(f"checked {len(report.markdown)} Markdown files, scanned {report.scanned} text files "
          f"for {len(words)} forbidden words: {status}")
    return 0 if not report.problems else 1


if __name__ == "__main__":
    sys.exit(main())
