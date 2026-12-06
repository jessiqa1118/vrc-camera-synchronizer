#!/usr/bin/env python3
"""Deterministic helpers for the standard review workflows.

Managed by jessiqa1118/standards. Do not edit in a target repository: local
edits are reported as drift and overwritten by the next sync.

Workflows run this file from the trusted base revision of the pull request,
never from the branch that Claude edits. Standard library only.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SCRATCH = ".std-work/"
# claude-code-action restores policy files from the base branch itself and keeps
# the pull request's copies here, outside git, for the agent to read as data.
ACTION_SNAPSHOT = ".claude-pr/"
LOCAL_CONFIG = ".github/standards.local.json"
MANIFEST = ".github/standards/manifest.json"

# Paths that automation may never change. A pull request that touches them is
# also excluded from automatic merge, so a person merges it.
PROTECTED_PREFIXES = (
    ".github/",
    ".claude/",
    ".codex/",
    "scripts/check.sh",
)
PROTECTED_NAMES = (
    "AGENTS.md",
    "AGENTS.override.md",
    "CLAUDE.md",
    "CLAUDE.local.md",
    "REPO_RULES.md",
    "CODEOWNERS",
    ".gitmodules",
    ".mcp.json",
    ".standards-version",
)

SEVERITIES = ("important", "nit")
MAX_FINDINGS = 30
MAX_TEXT = 2000
MAX_BODY = 30000
REVIEW_MARKER = "<!-- std-review -->"
AUTOFIX_TRAILER = "Std-Autofix: true"


# --- configuration -------------------------------------------------------


def load_local_config(root: Path = Path(".")) -> dict:
    """Read the repository-owned settings; missing file means defaults."""

    path = root / LOCAL_CONFIG
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{LOCAL_CONFIG} must be a JSON object")
    for key in ("protected", "manual_merge"):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError(f"{LOCAL_CONFIG}: {key} must be a list of glob strings")
    return data


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def protected(path: str, extra: list[str] | None = None) -> bool:
    """Return whether automation may not change this repository path."""

    parts = path.split("/")
    if parts[-1] in PROTECTED_NAMES:
        return True
    if ".claude" in parts[:-1] or ".codex" in parts[:-1]:
        return True
    if any(path == prefix or path.startswith(prefix) for prefix in PROTECTED_PREFIXES):
        return True
    return matches(path, extra or [])


# --- git helpers ---------------------------------------------------------


def git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], check=True, capture_output=True, text=True
    ).stdout


def git_paths(*arguments: str) -> set[str]:
    return {line for line in git(*arguments).split("\0") if line}


def changed_paths(base: str, include_worktree: bool) -> list[str]:
    """Paths changed since base. Renames count as delete plus add, so moving
    a protected file away is still reported under its protected name."""

    paths = git_paths("diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD")
    if include_worktree:
        pending = git_paths("diff", "--name-only", "--no-renames", "-z", "HEAD")
        pending |= git_paths("ls-files", "--others", "--exclude-standard", "-z")
        paths |= {path for path in pending if not path.startswith(SCRATCH)}
    return sorted(paths)


def autofix_rounds(ref: str) -> int:
    """Count consecutive autofix commits at the tip of ref (first parent)."""

    rounds = 0
    for commit in git("rev-list", "--first-parent", "--max-count=50", ref).split():
        if AUTOFIX_TRAILER not in git("log", "-1", "--format=%B", commit).splitlines():
            break
        rounds += 1
    return rounds


# --- policy pinning ------------------------------------------------------
#
# Claude Code loads CLAUDE.md, .claude/ and .mcp.json from the working tree,
# and the prompts tell it to read AGENTS.md and REPO_RULES.md. During a run
# these must be the base revision's copies, not the ones the pull request
# proposes. `pin` swaps them in, `unpin` checks Claude left them alone and
# puts the pull request's versions back.

POLICY_FILES = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "REPO_RULES.md", ".mcp.json")
POLICY_DIRS = (".claude",)
PIN_STATE = SCRATCH + "pin.json"


def is_policy(path: str) -> bool:
    parts = path.split("/")
    return parts[-1] in POLICY_FILES or any(part in POLICY_DIRS for part in parts[:-1])


def tree_files(ref: str) -> set[str]:
    return {name for name in git_paths("ls-tree", "-r", "--name-only", "-z", ref) if is_policy(name)}


def worktree_files() -> set[str]:
    found = set()
    for path in Path(".").rglob("*"):
        name = path.as_posix()
        if name.startswith((".git/", SCRATCH, ACTION_SNAPSHOT)) or not path.is_file():
            continue
        if is_policy(name):
            found.add(name)
    return found


def digest_or_none(path: Path) -> str | None:
    return sha256(path) if path.is_file() else None


def remove_empty_dirs(names: set[str]) -> None:
    for name in sorted(names, key=lambda n: -n.count("/")):
        parent = Path(name).parent
        while parent != Path(".") and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent


def pin(base: str) -> dict:
    base_files = tree_files(base)
    paths = sorted(base_files | worktree_files())
    state = {}
    for name in paths:
        path = Path(name)
        if path.exists():
            path.unlink()
        if name in base_files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.run(
                ["git", "show", f"{base}:{name}"], check=True, capture_output=True
            ).stdout)
        state[name] = digest_or_none(path)
    remove_empty_dirs(set(paths))
    Path(PIN_STATE).parent.mkdir(parents=True, exist_ok=True)
    Path(PIN_STATE).write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def unpin() -> list[str]:
    state = json.loads(Path(PIN_STATE).read_text(encoding="utf-8"))
    current = worktree_files()
    errors = [f"policy file changed during the run: {name}"
              for name, digest in sorted(state.items())
              if digest is not None and digest_or_none(Path(name)) != digest]
    errors += [f"policy file added during the run: {name}"
               for name in sorted(current) if state.get(name) is None]
    head = tree_files("HEAD")
    touched = set(state) | current
    for name in sorted(touched):
        if Path(name).exists():
            Path(name).unlink()
    remove_empty_dirs(touched)
    for name in sorted(touched & head):
        subprocess.run(["git", "checkout", "HEAD", "--", name], check=True, capture_output=True)
    return errors


# --- review result -------------------------------------------------------


def neutralize(text: str, limit: int = MAX_TEXT) -> str:
    """Keep model text from mentioning people or closing the comment early."""

    return text[:limit].replace("@", "@​").replace("<!--", "&lt;!--")


def load_review(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("summary"), str):
        raise ValueError("review must be an object with a string summary")
    findings = data.get("findings")
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        raise ValueError(f"findings must be a list of at most {MAX_FINDINGS} items")
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict):
            raise ValueError(f"finding {index} must be an object")
        if finding.get("severity") not in SEVERITIES:
            raise ValueError(f"finding {index} has an invalid severity")
        if not isinstance(finding.get("file"), str) or not isinstance(finding.get("summary"), str):
            raise ValueError(f"finding {index} needs string file and summary")
        line = finding.get("line")
        if line is not None and (not isinstance(line, int) or isinstance(line, bool)):
            raise ValueError(f"finding {index} line must be an integer or null")
    return data


def important_count(review: dict) -> int:
    return sum(1 for finding in review["findings"] if finding["severity"] == "important")


def render_review(review: dict, title: str) -> str:
    lines = [REVIEW_MARKER, f"### {neutralize(title)}", "", neutralize(review["summary"]), ""]
    if not review["findings"]:
        lines.append("No findings.")
    for finding in review["findings"]:
        location = neutralize(finding["file"])
        if finding.get("line") is not None:
            location += f":{finding['line']}"
        lines.append(f"- **{finding['severity']}** `{location}`: {neutralize(finding['summary'])}")
    lines += ["", f"Important findings: {important_count(review)}"]
    return "\n".join(lines) + "\n"


# --- drift ---------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def drift(root: Path = Path(".")) -> list[str]:
    """Compare managed files with the manifest written by the last sync."""

    manifest_path = root / MANIFEST
    if not manifest_path.exists():
        return [f"{MANIFEST} is missing; this repository was not synced from standards"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    version_file = root / ".standards-version"
    recorded = version_file.read_text(encoding="utf-8").strip() if version_file.exists() else ""
    if recorded != manifest.get("version"):
        problems.append(
            f".standards-version is '{recorded}' but the manifest is '{manifest.get('version')}'"
        )
    for name, digest in sorted(manifest.get("files", {}).items()):
        path = root / name
        if not path.exists():
            problems.append(f"managed file removed: {name}")
        elif sha256(path) != digest:
            problems.append(f"managed file edited locally: {name}")
    return problems


# --- command line --------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    guard_parser = commands.add_parser("guard", help="reject changes to protected paths")
    guard_parser.add_argument("--base", required=True)
    guard_parser.add_argument("--worktree", action="store_true", help="include uncommitted changes")
    guard_parser.add_argument("--require-changes", action="store_true")

    classify_parser = commands.add_parser("classify", help="decide whether a PR may merge automatically")
    classify_parser.add_argument("--base", required=True)

    review_parser = commands.add_parser("review", help="validate and render a review result")
    review_parser.add_argument("--input", type=Path, required=True)
    review_parser.add_argument("--comment", type=Path, required=True)
    review_parser.add_argument("--title", required=True)

    rounds_parser = commands.add_parser("autofix-rounds")
    rounds_parser.add_argument("--ref", required=True)

    pin_parser = commands.add_parser("pin", help="swap in the base revision's policy files")
    pin_parser.add_argument("--base", required=True)
    commands.add_parser("unpin", help="verify and restore the pull request's policy files")

    commands.add_parser("drift", help="report local edits to managed files")
    commands.add_parser("sanitize", help="neutralize model text read from stdin")

    arguments = parser.parse_args(argv)

    if arguments.command in ("guard", "classify"):
        config = load_local_config()
        extra = config.get("protected", [])
        if arguments.command == "guard":
            paths = changed_paths(arguments.base, arguments.worktree)
            errors = [f"protected path changed: {path}" for path in paths
                      if protected(path, extra) or path.startswith(SCRATCH)]
            if arguments.require_changes and not paths:
                errors.append("no repository changes were produced")
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            if errors:
                return 1
            print("\n".join(paths))
            return 0
        paths = changed_paths(arguments.base, False)
        manual = [path for path in paths
                  if protected(path, extra) or matches(path, config.get("manual_merge", []))]
        print(f"auto_merge_allowed={'false' if manual else 'true'}")
        print(f"manual_paths={len(manual)}")
        return 0

    if arguments.command == "review":
        try:
            review = load_review(arguments.input)
        except (OSError, ValueError) as error:
            print(f"ERROR: invalid review result: {error}", file=sys.stderr)
            return 1
        arguments.comment.write_text(render_review(review, arguments.title), encoding="utf-8")
        print(f"important={important_count(review)}")
        print(f"findings={len(review['findings'])}")
        return 0

    if arguments.command == "autofix-rounds":
        print(f"autofix_rounds={autofix_rounds(arguments.ref)}")
        return 0

    if arguments.command == "pin":
        pin(arguments.base)
        return 0

    if arguments.command == "unpin":
        errors = unpin()
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1 if errors else 0

    if arguments.command == "drift":
        problems = drift()
        for problem in problems:
            print(f"::warning::standards drift: {problem}")
        print(f"drift={len(problems)}", file=sys.stderr)
        return 0

    sys.stdout.write(neutralize(sys.stdin.read(), MAX_BODY))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
