#!/usr/bin/env python3
"""done-gate.py: Refuse to let an agent stop while the work is not done.

Agents stop early: they report "done" with failing tests, leave features half-built,
or hand the user a list of "next steps" they could have done themselves. Rules in a
prompt reduce this; a gate the harness runs at the moment the agent tries to stop
removes most of it. This script is that gate.

Configuration lives in the target project at .devskill/done.json:

    {
      "checks": [
        {"name": "tests", "command": ["pytest", "-q"], "timeout": 900},
        {"name": "types", "command": ["mypy", "src"]},
        {"name": "build", "command": "npm run build", "shell": true}
      ],
      "ledger": ".devskill/requirements.json",
      "max_blocks": 8
    }

`command` is an argument list (run without a shell) or, with "shell": true, a string.
`ledger` is optional; when present, `req-ledger.py gate --require-frozen` must pass.

An agent may stop with the gate failing only for an allowed reason, written to
.devskill/blocked.md with a first line such as:

    REASON: missing-credentials
    The Stripe test key is not available; checkout cannot be verified. Asked the user.

Allowed reasons: needs-approval, missing-credentials, contradictory-requirements,
user-stopped, external-outage, budget-exhausted, decision-required.

Commands:
  init   write a starter .devskill/done.json from the project's manifests (review it)
  run    run every check and print a report; exit 0 when all pass, 1 otherwise
  hook   Claude Code "Stop" hook mode: reads the hook JSON on stdin; exit 2 (block,
         reason on stderr) while checks fail, exit 0 when they pass, when a valid
         blocker is recorded, or after max_blocks consecutive blocks (loop guard)

Exit codes: 0 pass or allowed stop, 1 checks failed (run), 2 stop blocked (hook),
3 configuration error. The gate runs commands from the project's own config: review
.devskill/done.json like any script before enabling the hook.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
CONFIG_REL = Path(".devskill/done.json")
STATE_REL = Path(".devskill/done-gate-state.json")
BLOCKER_REL = Path(".devskill/blocked.md")
ALLOWED_REASONS = {
    "needs-approval",
    "missing-credentials",
    "contradictory-requirements",
    "user-stopped",
    "external-outage",
    "budget-exhausted",
    "decision-required",
}
DEFAULT_TIMEOUT = 900
DEFAULT_MAX_BLOCKS = 8
OUTPUT_TAIL_LINES = 25


class ConfigError(Exception):
    """The gate configuration is missing or malformed."""


@dataclass
class CheckResult:
    name: str
    command: str
    exit_code: int | None
    seconds: float
    tail: str

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


def load_config(project: Path) -> dict[str, Any]:
    path = project / CONFIG_REL
    if not path.is_file():
        raise ConfigError(f"{CONFIG_REL} not found; run `done-gate.py init` and review it")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{CONFIG_REL} is not valid JSON: {exc}") from exc
    checks = config.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ConfigError(f"{CONFIG_REL} needs a non-empty 'checks' list")
    for index, check in enumerate(checks):
        if not isinstance(check, dict) or not check.get("name") or not check.get("command"):
            raise ConfigError(f"check #{index + 1} needs 'name' and 'command'")
        command = check["command"]
        if check.get("shell"):
            if not isinstance(command, str):
                raise ConfigError(f"check '{check['name']}': a shell command must be a string")
        elif not (isinstance(command, list) and all(isinstance(part, str) for part in command)):
            if isinstance(command, str):
                check["command"] = shlex.split(command)
            else:
                raise ConfigError(f"check '{check['name']}': command must be a list of strings")
    max_blocks = config.get("max_blocks", DEFAULT_MAX_BLOCKS)
    if not isinstance(max_blocks, int) or max_blocks < 1:
        raise ConfigError("'max_blocks' must be a positive integer")
    return config


def run_check(project: Path, check: dict[str, Any]) -> CheckResult:
    command = check["command"]
    shell = bool(check.get("shell"))
    shown = command if isinstance(command, str) else shlex.join(command)
    timeout = int(check.get("timeout", DEFAULT_TIMEOUT))
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=project,
            shell=shell,
            env={**os.environ, "CI": "true"},  # non-interactive: test runners exit instead of watching
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        exit_code: int | None = proc.returncode
        output = (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        exit_code, output = None, f"timed out after {timeout}s"
    except FileNotFoundError as exc:
        exit_code, output = 127, f"command not found: {exc.filename}"
    tail = "\n".join(output.strip().splitlines()[-OUTPUT_TAIL_LINES:])
    return CheckResult(check["name"], shown, exit_code, time.monotonic() - started, tail)


def ledger_check(project: Path, ledger: str) -> CheckResult:
    command = [sys.executable, str(SKILL_ROOT / "scripts" / "req-ledger.py"), "gate", ledger, "--require-frozen"]
    if not (project / ledger).is_file():
        return CheckResult("ledger", shlex.join(command), 1, 0.0, f"ledger {ledger} not found")
    return run_check(project, {"name": "ledger", "command": command})


def run_all(project: Path, config: dict[str, Any]) -> list[CheckResult]:
    results = [run_check(project, check) for check in config["checks"]]
    if config.get("ledger"):
        results.append(ledger_check(project, str(config["ledger"])))
    return results


def read_blocker(project: Path) -> tuple[str, str] | None:
    """Return (reason, detail) from .devskill/blocked.md when it names an allowed reason."""
    path = project / BLOCKER_REL
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    if not lines or not lines[0].upper().startswith("REASON:"):
        return None
    reason = lines[0].split(":", 1)[1].strip().lower()
    detail = "\n".join(lines[1:]).strip()
    if reason not in ALLOWED_REASONS or not detail:
        return None
    return reason, detail


def load_state(project: Path) -> dict[str, Any]:
    try:
        return json.loads((project / STATE_REL).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(project: Path, state: dict[str, Any]) -> None:
    path = project / STATE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def report(results: list[CheckResult]) -> str:
    lines = []
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        code = "timeout" if result.exit_code is None else f"exit {result.exit_code}"
        lines.append(f"[{status}] {result.name}: `{result.command}` ({code}, {result.seconds:.1f}s)")
        if not result.passed and result.tail:
            lines += ["    " + line for line in result.tail.splitlines()]
    return "\n".join(lines)


def block_message(results: list[CheckResult], blocks: int, max_blocks: int) -> str:
    failing = ", ".join(r.name for r in results if not r.passed)
    return "\n".join(
        [
            f"DONE GATE: not done. Failing: {failing}. (block {blocks}/{max_blocks})",
            report(results),
            "",
            "Keep working: fix the cause of each failure (do not weaken, skip or delete checks),",
            "then try to finish again. If you truly cannot continue, write .devskill/blocked.md",
            "with a first line 'REASON: <reason>' (" + ", ".join(sorted(ALLOWED_REASONS)) + ")",
            "and the evidence below it, and tell the user exactly what you need.",
        ]
    )


def cmd_run(project: Path) -> int:
    config = load_config(project)
    results = run_all(project, config)
    print(report(results))
    passed = all(r.passed for r in results)
    print("DONE GATE: " + ("PASS" if passed else "FAIL"))
    return 0 if passed else 1


def cmd_hook(project: Path, stdin_text: str) -> int:
    try:
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    config = load_config(project)
    max_blocks = int(config.get("max_blocks", DEFAULT_MAX_BLOCKS))
    state = load_state(project)
    if not payload.get("stop_hook_active"):
        state["blocks"] = 0  # a fresh attempt to stop, not a continuation forced by this hook

    blocker = read_blocker(project)
    results = run_all(project, config)
    if all(r.passed for r in results):
        save_state(project, {"blocks": 0, "last": "pass"})
        print("DONE GATE: PASS\n" + report(results), file=sys.stderr)
        return 0
    if blocker:
        save_state(project, {"blocks": 0, "last": f"blocked:{blocker[0]}"})
        print(
            f"DONE GATE: stopping with failing checks for an allowed reason ({blocker[0]}).\n"
            "Report the work as NOT DONE, with this reason and the failing checks:\n" + report(results),
            file=sys.stderr,
        )
        return 0
    blocks = int(state.get("blocks", 0)) + 1
    if blocks > max_blocks:
        save_state(project, {"blocks": 0, "last": "loop-guard"})
        print(
            f"DONE GATE: still failing after {max_blocks} attempts; allowing stop to avoid a loop.\n"
            "Report the work as NOT DONE and list every failing check:\n" + report(results),
            file=sys.stderr,
        )
        return 0
    save_state(project, {"blocks": blocks, "last": "blocked"})
    print(block_message(results, blocks, max_blocks), file=sys.stderr)
    return 2


def detect_checks(project: Path) -> list[dict[str, Any]]:
    """Propose checks from the project's manifests. The result must be reviewed by a person or agent."""
    checks: list[dict[str, Any]] = []
    package = project / "package.json"
    if package.is_file():
        try:
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
        except json.JSONDecodeError:
            scripts = {}
        runner = "pnpm" if (project / "pnpm-lock.yaml").is_file() else "yarn" if (project / "yarn.lock").is_file() else "npm"
        for name in ("lint", "typecheck", "type-check", "check", "test", "build"):
            if name in scripts:
                command = [runner, "run", name] if runner != "yarn" else ["yarn", name]
                checks.append({"name": name, "command": command})
    if (project / "pyproject.toml").is_file() or (project / "setup.py").is_file():
        text = (project / "pyproject.toml").read_text(encoding="utf-8") if (project / "pyproject.toml").is_file() else ""
        if "ruff" in text:
            checks.append({"name": "lint", "command": ["ruff", "check", "."]})
        if "mypy" in text:
            checks.append({"name": "types", "command": ["mypy", "."]})
        checks.append({"name": "tests", "command": ["python3", "-m", "pytest", "-q"]})
    if (project / "go.mod").is_file():
        checks += [
            {"name": "vet", "command": ["go", "vet", "./..."]},
            {"name": "tests", "command": ["go", "test", "./..."]},
        ]
    if (project / "Cargo.toml").is_file():
        checks += [
            {"name": "clippy", "command": ["cargo", "clippy", "--all-targets", "--", "-D", "warnings"]},
            {"name": "tests", "command": ["cargo", "test"]},
        ]
    return checks


def cmd_init(project: Path, force: bool) -> int:
    path = project / CONFIG_REL
    if path.exists() and not force:
        print(f"{CONFIG_REL} already exists (use --force to overwrite)", file=sys.stderr)
        return 3
    checks = detect_checks(project)
    if not checks:
        checks = [{"name": "tests", "command": "echo 'configure the project test command' && false", "shell": True}]
    config: dict[str, Any] = {"checks": checks, "max_blocks": DEFAULT_MAX_BLOCKS}
    if (project / ".devskill" / "requirements.json").is_file():
        config["ledger"] = ".devskill/requirements.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {CONFIG_REL} with {len(checks)} check(s); review every command before enabling the hook")
    for check in checks:
        shown = check["command"] if isinstance(check["command"], str) else shlex.join(check["command"])
        print(f"  {check['name']}: {shown}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Block an agent from stopping while the work is not done.")
    parser.add_argument("command", choices=["init", "run", "hook"])
    parser.add_argument(
        "--project",
        type=Path,
        default=Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")),
        help="Target project (default: $CLAUDE_PROJECT_DIR or the current directory)",
    )
    parser.add_argument("--force", action="store_true", help="init: overwrite an existing config")
    args = parser.parse_args(argv)
    project = args.project.resolve()
    try:
        if args.command == "init":
            return cmd_init(project, args.force)
        if args.command == "run":
            return cmd_run(project)
        load_config(project)  # validate before blocking on stdin
        return cmd_hook(project, sys.stdin.read())
    except ConfigError as exc:
        print(f"done-gate: {exc}", file=sys.stderr)
        # In hook mode a missing config must not trap the agent; it only means the gate is not set up.
        return 0 if args.command == "hook" else 3


if __name__ == "__main__":
    sys.exit(main())
