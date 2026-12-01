#!/usr/bin/env python3
"""compound-solution.py: Create, search, and lint durable solution records (docs/solutions/).

Implements the "Compound" step described in agents/compound-engineering-knowledge.md:
a resolved defect becomes a searchable Markdown record with a problem signature,
root cause, verified fix, and an anti-recurrence check.

Usage:
  python3 scripts/compound-solution.py new --title "PgBouncer prepared statement mismatch" \
      --keywords pgbouncer,postgresql --problem "ERROR: prepared statement s0 already exists" \
      --root-cause "Transaction pooling reassigns server connections between transactions" \
      --solution "Disable named prepared statements on the pooled URL" \
      --prevention "tests/integration/db-config.test.ts asserts the pooled URL flag"
  python3 scripts/compound-solution.py search pgbouncer
  python3 scripts/compound-solution.py check

Exit codes: 0 success, 1 validation failure / no search match, 2 usage error.

The script only reads and writes inside the chosen solutions directory. It never
overwrites an existing record and refuses empty or bracketed placeholder sections,
so a record cannot be filed with the lesson left blank.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

DEFAULT_DIR = Path("docs/solutions")
REQUIRED_SECTIONS = (
    "## 1. Problem Signature",
    "## 2. Root Cause",
    "## 3. Verified Solution",
    "## 4. Anti-Recurrence Check",
)
PLACEHOLDER_RE = re.compile(r"^\s*\[[^\]]*\]\s*$")
MAX_SLUG_LENGTH = 60

SOLUTION_TEMPLATE = """# Solution: {title}

> **Identifier**: `SOL-{date}-{slug}`
> **Date**: {date}
> **Keywords**: {keywords}

---

## 1. Problem Signature
{problem}

---

## 2. Root Cause
{root_cause}

---

## 3. Verified Solution
{solution}

---

## 4. Anti-Recurrence Check
{prevention}
"""


class SolutionError(ValueError):
    """Raised when a solution record is incomplete or cannot be written safely."""


def slugify(title: str) -> str:
    """Return a filesystem-safe, lowercase, hyphenated slug (ASCII letters and digits only)."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = slug[:MAX_SLUG_LENGTH].rstrip("-")
    if not slug:
        raise SolutionError("title must contain at least one ASCII letter or digit")
    return slug


def normalize_keywords(raw: str) -> list[str]:
    """Split a comma-separated keyword string into unique lowercase keywords, preserving order."""
    seen: dict[str, None] = {}
    for part in raw.split(","):
        keyword = part.strip().lower()
        if keyword:
            seen.setdefault(keyword, None)
    if not seen:
        raise SolutionError("at least one keyword is required")
    return list(seen)


def require_content(label: str, value: str) -> str:
    """Reject empty text and bracketed placeholders such as '[describe the cause]'."""
    text = value.strip()
    if not text:
        raise SolutionError(f"{label} must not be empty")
    if PLACEHOLDER_RE.match(text):
        raise SolutionError(f"{label} is still a placeholder: {text}")
    return text


def create_solution(
    *,
    title: str,
    keywords: str,
    problem: str,
    root_cause: str,
    solution: str,
    prevention: str,
    solutions_dir: Path = DEFAULT_DIR,
    today: datetime.date | None = None,
) -> Path:
    """Write a new solution record and return its path. Never overwrites an existing file."""
    clean_title = require_content("title", title)
    date = (today or datetime.date.today()).isoformat()
    slug = slugify(clean_title)
    content = SOLUTION_TEMPLATE.format(
        title=clean_title,
        date=date,
        slug=slug,
        keywords=", ".join(normalize_keywords(keywords)),
        problem=require_content("problem", problem),
        root_cause=require_content("root cause", root_cause),
        solution=require_content("solution", solution),
        prevention=require_content("prevention", prevention),
    )
    solutions_dir.mkdir(parents=True, exist_ok=True)
    path = solutions_dir / f"{date}-{slug}.md"
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise SolutionError(f"{path} already exists; update it instead of duplicating") from exc
    return path


def lint_solution(path: Path) -> list[str]:
    """Return a list of problems found in one solution record (empty when valid)."""
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    if not text.startswith("# Solution: "):
        problems.append(f"{path}: first line must start with '# Solution: '")
    if "**Keywords**:" not in text:
        problems.append(f"{path}: missing '**Keywords**:' metadata line")
    positions = [text.find(heading) for heading in REQUIRED_SECTIONS]
    for heading, position in zip(REQUIRED_SECTIONS, positions):
        if position < 0:
            problems.append(f"{path}: missing section '{heading}'")
    if any(position < 0 for position in positions):
        return problems
    bounds = [*positions, len(text)]
    for index, heading in enumerate(REQUIRED_SECTIONS):
        body = text[bounds[index] + len(heading) : bounds[index + 1]]
        lines = [line for line in body.splitlines() if line.strip() and line.strip() != "---"]
        if not lines:
            problems.append(f"{path}: section '{heading}' is empty")
        elif all(PLACEHOLDER_RE.match(line) for line in lines):
            problems.append(f"{path}: section '{heading}' contains only a placeholder")
    return problems


def search_solutions(terms: list[str], solutions_dir: Path = DEFAULT_DIR) -> list[tuple[Path, str]]:
    """Return (path, title) for records containing every search term (case-insensitive)."""
    wanted = [term.lower() for term in terms if term.strip()]
    matches: list[tuple[Path, str]] = []
    if not solutions_dir.is_dir():
        return matches
    for path in sorted(solutions_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        haystack = text.lower()
        if all(term in haystack for term in wanted):
            first_line = text.splitlines()[0] if text else ""
            matches.append((path, first_line.removeprefix("# Solution: ").strip()))
    return matches


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create, search, and lint solution records.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="Solutions directory")
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="Create a new solution record")
    new.add_argument("--title", required=True)
    new.add_argument("--keywords", required=True, help="Comma-separated searchable keywords")
    new.add_argument("--problem", required=True, help="Symptoms and the exact error message")
    new.add_argument("--root-cause", required=True, help="The technical root cause")
    new.add_argument("--solution", required=True, help="The verified fix (diff or config change)")
    new.add_argument("--prevention", required=True, help="Test or CI check that prevents recurrence")

    search = commands.add_parser("search", help="Find records containing all given terms")
    search.add_argument("terms", nargs="+")

    commands.add_parser("check", help="Lint every record in the solutions directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "new":
        try:
            path = create_solution(
                title=args.title,
                keywords=args.keywords,
                problem=args.problem,
                root_cause=args.root_cause,
                solution=args.solution,
                prevention=args.prevention,
                solutions_dir=args.dir,
            )
        except SolutionError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Created {path}")
        return 0
    if args.command == "search":
        matches = search_solutions(args.terms, args.dir)
        for path, title in matches:
            print(f"{path}: {title}")
        return 0 if matches else 1
    problems: list[str] = []
    records = sorted(args.dir.glob("*.md")) if args.dir.is_dir() else []
    for record in records:
        problems.extend(lint_solution(record))
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"Checked {len(records)} record(s); {len(problems)} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
