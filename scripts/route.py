#!/usr/bin/env python3
"""route.py: Turn a task description and a project directory into a short DevSkill reading list.

DevSkill holds far more guidance than any single task needs. This helper answers
"which few guides should I read for this task, in this project?" without reading
ROUTING.md end to end:

  1. Stack detection: looks for manifest files in the target project (package.json,
     pyproject.toml, go.mod, Gemfile, ...) and maps declared dependencies to the
     matching framework and language guides.
  2. Topic matching: matches whole words and phrases in the task description
     against the curated topic table in scripts/routes.json.
  3. Ranking: prints every match, best first, with line counts. Nothing is cut to a
     budget: every listed guide is mandatory reading under START_HERE.md. The router
     is a starting point, not the boundary: the LIBRARY_MAP.md sweep adds the areas
     keywords cannot see.

Usage:
  python3 scripts/route.py "add avatar upload to the profile page"
  python3 scripts/route.py --project ../my-app "fix slow invoice query" --json
  python3 scripts/route.py --list-topics

Exit codes: 0 guides selected, 1 nothing matched (treat the task as no-fit), 2 usage error.

The selection is keyword and manifest matching, not understanding. It can miss a
relevant guide or include an irrelevant one; the caller decides what to read. The
script only reads files: the routing table, the guides' line counts, and manifest
files at most two directory levels below --project.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
ROUTES_PATH = Path(__file__).resolve().parent / "routes.json"
DEFAULT_MAX_GUIDES = 0  # 0 = list every match; the reading list is never cut to a budget
LONG_GUIDE_LINES = 300
MAX_MANIFEST_BYTES = 512_000
MAX_GLOB_MATCHES = 25
SKIP_DIRS = {"node_modules", ".git", "vendor", "dist", "build", "target", ".venv", "venv", "__pycache__"}
TOPIC_BASE = 2.0
PHRASE_WEIGHT = 2.0
WORD_WEIGHT = 1.0
SECONDARY_DECAY = 0.6
EXTRA_REASON_BONUS = 0.25
FRAMEWORK_ON_SIDE = 2.5
FRAMEWORK_NO_SIDE_SIGNAL = 2.0
FRAMEWORK_OFF_SIDE = 0.4
STYLING_SCORE = 1.0
LANGUAGE_SCORE = 1.0
MIN_SCORE = 1.0
NAMED_IN_TASK_BONUS = 3.0
MAX_FRAMEWORK_GUIDES = 2
MAX_LANGUAGE_GUIDES = 1
SIDE_MARKERS = {
    "frontend": ("/frontend/", "FRONTEND.md"),
    "backend": ("/backend/", "/database/"),
    "mobile": ("/mobile/",),
    "desktop": ("/desktop/", "/tui/"),
}


@dataclass
class Selection:
    """One guide chosen for the reading list, with the evidence that selected it."""

    path: str
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)


def load_routes(path: Path = ROUTES_PATH) -> dict[str, Any]:
    """Load the curated routing table."""
    return json.loads(path.read_text(encoding="utf-8"))


def keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Compile a keyword into a whole-word, case-insensitive pattern tolerant of a plural 's'."""
    escaped = re.escape(keyword.lower()).replace(r"\ ", r"[\s_-]+")
    return re.compile(rf"(?<![a-z0-9]){escaped}s?(?![a-z0-9])")


def match_topics(task: str, routes: dict[str, Any]) -> list[tuple[str, float, list[str]]]:
    """Return (topic_id, score, matched_keywords) for every topic matching the task, best first."""
    text = task.lower()
    results: list[tuple[str, float, list[str]]] = []
    for topic in routes["topics"]:
        matched = [kw for kw in topic["keywords"] if keyword_pattern(kw).search(text)]
        if matched:
            score = sum(PHRASE_WEIGHT if " " in kw or "-" in kw else WORD_WEIGHT for kw in matched)
            results.append((topic["id"], score, matched))
    results.sort(key=lambda item: (-item[1], item[0]))
    return results


def _manifest_candidates(project: Path, pattern: str) -> list[Path]:
    """Expand one manifest glob beneath the project, skipping dependency and build directories."""
    found: list[Path] = []
    for candidate in sorted(project.glob(pattern)):
        relative_parts = candidate.relative_to(project).parts
        if any(part in SKIP_DIRS for part in relative_parts):
            continue
        found.append(candidate)
        if len(found) >= MAX_GLOB_MATCHES:
            break
    return found


def _read_manifest(path: Path) -> str:
    """Read a manifest as text, bounded in size; unreadable or directory entries read as empty."""
    try:
        if not path.is_file():
            return ""
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_MANIFEST_BYTES)
    except OSError:
        return ""


def detect_stacks(project: Path, routes: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the stack entries whose manifest files (and required substrings) exist in the project."""
    detected: list[dict[str, Any]] = []
    if not project.is_dir():
        return detected
    for stack in routes["stacks"]:
        needles = [needle.lower() for needle in stack.get("contains", [])]
        evidence: str | None = None
        for pattern in stack["files"]:
            for candidate in _manifest_candidates(project, pattern):
                if not needles:
                    evidence = candidate.relative_to(project).as_posix()
                    break
                content = _read_manifest(candidate).lower()
                hit = next((needle for needle in needles if needle in content), None)
                if hit is not None:
                    evidence = f"{candidate.relative_to(project).as_posix()} mentions {hit.strip(chr(34))}"
                    break
            if evidence is not None:
                break
        if evidence is not None:
            detected.append({**stack, "evidence": evidence})
    return detected


def guide_sides(path: str) -> set[str]:
    """Return which product surfaces (frontend, backend, mobile, desktop) a guide path belongs to."""
    return {side for side, markers in SIDE_MARKERS.items() if any(m in f"/{path}" for m in markers)}


def select_guides(
    task: str,
    project: Path | None,
    routes: dict[str, Any],
    max_guides: int = DEFAULT_MAX_GUIDES,
) -> tuple[list[Selection], list[Selection]]:
    """Return (selected, overflow): ranked guides within the budget and the ones cut by it.

    Ranking intent: the primary guide of each matched topic comes first, then the
    detected framework guides for the surface the task touches, then secondary
    topic guides, then the language guide. Framework and language guides are
    capped so a monorepo with many manifests cannot crowd out topic guidance.
    """
    chosen: dict[str, Selection] = {}

    def add(path: str, score: float, reason: str) -> None:
        # Best single reason wins; further reasons add only a small bonus, so a guide that is
        # secondary for several topics cannot outrank the primary guide of the best-matching topic.
        selection = chosen.setdefault(path, Selection(path=path))
        selection.score = max(selection.score, score) + (EXTRA_REASON_BONUS if selection.reasons else 0.0)
        selection.reasons.append(reason)

    topics_by_id = {topic["id"]: topic for topic in routes["topics"]}
    task_sides: set[str] = set()
    for topic_id, score, matched in match_topics(task, routes):
        for position, guide in enumerate(topics_by_id[topic_id]["guides"]):
            weight = (TOPIC_BASE + score) * (SECONDARY_DECAY**position)
            add(guide, weight, f"topic {topic_id}: {', '.join(matched)}")
            if position == 0:
                task_sides |= guide_sides(guide)

    if project is not None:
        task_text = task.lower()
        stacks = detect_stacks(project, routes)
        superseded = {old for stack in stacks for old in stack.get("supersedes", [])}
        scored: dict[str, list[tuple[float, dict[str, Any]]]] = {}
        for stack in stacks:
            if stack["id"] in superseded:
                continue
            kind = stack["kind"]
            if kind == "language":
                score = LANGUAGE_SCORE
            elif kind == "styling":
                score = STYLING_SCORE if "frontend" in task_sides else FRAMEWORK_OFF_SIDE
            elif not task_sides:
                score = FRAMEWORK_NO_SIDE_SIGNAL
            elif guide_sides(stack["guide"]) & task_sides:
                score = FRAMEWORK_ON_SIDE
            else:
                score = FRAMEWORK_OFF_SIDE
            # A stack the task names outright outranks one merely present in the repository.
            if keyword_pattern(stack["id"].replace("-", " ")).search(task_text):
                score += NAMED_IN_TASK_BONUS
            scored.setdefault("language" if kind == "language" else "framework", []).append((score, stack))
        caps = {"framework": MAX_FRAMEWORK_GUIDES, "language": MAX_LANGUAGE_GUIDES}
        for group, entries in scored.items():
            entries.sort(key=lambda entry: (-entry[0], entry[1]["id"]))
            for score, stack in entries[: caps[group]]:
                add(stack["guide"], score, f"{stack['kind']} {stack['id']}: {stack['evidence']}")

    # Guides below the floor (frameworks for a surface the task does not touch) are dropped
    # rather than listed: an irrelevant 1000-line guide costs more than it can return.
    ranked = sorted(
        (item for item in chosen.values() if item.score >= MIN_SCORE),
        key=lambda item: (-item.score, item.path),
    )
    if max_guides <= 0:
        return ranked, []
    return ranked[:max_guides], ranked[max_guides:]


def line_count(path: str, skill_root: Path = SKILL_ROOT) -> int | None:
    """Count lines in a guide, or None when the file is absent from this checkout."""
    try:
        return len((skill_root / path).read_text(encoding="utf-8").splitlines())
    except OSError:
        return None


KEY_SECTION_RE = re.compile(r"golden rule|philosophy|pitfall|anti-pattern|checklist|decision", re.IGNORECASE)
HEADING_RE = re.compile(r"^(#{2,3})\s+(.*\S)\s*$")


def key_sections(path: str, skill_root: Path = SKILL_ROOT) -> list[dict[str, Any]]:
    """Return the line ranges of a guide's rules, decision, pitfall and checklist sections.

    Long guides are mostly reference material. These sections carry the decisions and the
    mistakes to avoid, so a reader with a small context budget should start there.
    """
    try:
        lines = (skill_root / path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    for number, line in enumerate(lines, start=1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        match = None if in_fence else HEADING_RE.match(line)
        if match:
            headings.append((number, len(match.group(1)), match.group(2)))
    sections: list[dict[str, Any]] = []
    for index, (start, level, title) in enumerate(headings):
        if not KEY_SECTION_RE.search(title):
            continue
        end = len(lines)
        for later_start, later_level, _ in headings[index + 1 :]:
            if later_level <= level:
                end = later_start - 1
                break
        if sections and start <= sections[-1]["end"]:
            continue  # nested inside a section already listed
        sections.append({"title": title, "start": start, "end": end})
    return sections


def render_text(
    task: str, selected: list[Selection], overflow: list[Selection], baseline: list[str]
) -> str:
    """Render the reading list for a terminal or an agent transcript."""
    lines = [f"Task: {task}", ""]
    if not selected:
        lines += [
            "No topic or stack matched. Treat this task as no-fit: apply the core rules in",
            "SKILL.md, the target project's own conventions, and its tests.",
        ]
        return "\n".join(lines)
    total = 0
    lines.append("Read every one of these in full, in order (paths are relative to the DevSkill root):")
    for index, item in enumerate(selected, start=1):
        count = line_count(item.path)
        total += count or 0
        size = f"{count} lines" if count is not None else "missing from this checkout"
        lines.append(f"  {index}. {item.path}  ({size})")
        for reason in item.reasons:
            lines.append(f"       - {reason}")
        spans = [f"{s['start']}-{s['end']}" for s in key_sections(item.path)]
        if spans and (count or 0) > LONG_GUIDE_LINES:
            lines.append(f"       re-check lines {', '.join(spans)} before done (rules, decisions, pitfalls, checklist)")
    lines += ["", f"Total: {total} lines across {len(selected)} guide(s)."]
    if overflow:
        names = ", ".join(item.path for item in overflow)
        lines.append(f"Also matched (also required reading): {names}")
    lines += [
        "",
        "Before these, read the core tier in full (START_HERE.md lists it; core: LIBRARY_MAP.md, FIELD_MANUAL.md, "
        + ", ".join(baseline) + ", AGENT_PROTOCOLS.md, MISTAKES.md, RULES.md, security.md, DEFINITION_OF_DONE.md).",
        "Read each file to its devskill:eof marker and record READ <path> <code>.",
        "Matching is by keyword and manifest: a plainly irrelevant guide may be skipped only with",
        "a receipt line SKIPPED <path> <reason>. Full list: scripts/read-receipt.py manifest --tier task.",
        "Keyword matching cannot see everything: also walk every area in LIBRARY_MAP.md and add",
        "the guides of each area your change touches.",
    ]
    return "\n".join(lines)


def render_json(
    task: str, selected: list[Selection], overflow: list[Selection], baseline: list[str]
) -> str:
    """Render the reading list as JSON for programmatic callers."""

    def encode(item: Selection) -> dict[str, Any]:
        return {
            "path": item.path,
            "lines": line_count(item.path),
            "score": round(item.score, 3),
            "reasons": item.reasons,
            "key_sections": key_sections(item.path),
        }

    payload = {
        "task": task,
        "baseline": baseline,
        "guides": [encode(item) for item in selected],
        "overflow": [encode(item) for item in overflow],
        "total_lines": sum(line_count(item.path) or 0 for item in selected),
    }
    return json.dumps(payload, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Select DevSkill guides for a task.")
    parser.add_argument("task", nargs="*", help="Task description in plain language")
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Target project directory")
    parser.add_argument("--no-detect", action="store_true", help="Skip stack detection")
    parser.add_argument("--max-guides", type=int, default=DEFAULT_MAX_GUIDES)
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    parser.add_argument("--list-topics", action="store_true", help="List topic ids and their guides")
    args = parser.parse_args(argv)

    routes = load_routes()
    if args.list_topics:
        for topic in routes["topics"]:
            print(f"{topic['id']}: {', '.join(topic['guides'])}")
        return 0
    task = " ".join(args.task).strip()
    if not task:
        parser.print_usage(sys.stderr)
        print("error: a task description is required", file=sys.stderr)
        return 2
    if args.max_guides < 0:
        print("error: --max-guides must be 0 (no limit) or more", file=sys.stderr)
        return 2

    project = None if args.no_detect else args.project
    selected, overflow = select_guides(task, project, routes, args.max_guides)
    render = render_json if args.json else render_text
    print(render(task, selected, overflow, routes["baseline"]))
    return 0 if selected else 1


if __name__ == "__main__":
    sys.exit(main())
