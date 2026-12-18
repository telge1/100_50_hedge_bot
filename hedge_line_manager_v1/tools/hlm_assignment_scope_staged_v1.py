#!/usr/bin/env python3
"""Mandatory assignment scope guard for HLM development commits (pre-commit).

Inspects staged paths and functional working-tree drift vs an operator-approved
baseline. Does not prevent working-tree edits; it blocks commits when scope is
missing, invalid, or violated.

Scope file format (v1), UTF-8 text::

    # HLM assignment scope v1
    baseline <full-or-abbrev git commit sha>
    permit <repo-relative posix path>
    require <repo-relative posix path>   # optional: must be staged on commit

Environment:
    HLM_ASSIGNMENT_SCOPE_FILE — path to scope file (required when enforcement applies)

Optional test-only:
    HLM_ASSIGNMENT_SCOPE_MANIFEST — override functional manifest sha256 list file
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_DEFAULT_MANIFEST_REL = (
    "hedge_line_manager_v1/reports/recovery_checkpoints/"
    "HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256"
)

_HLM_PREFIXES = (
    "dashboard/research_charts/hlm_",
    "dashboard/static/js/research/hlm_",
    "hedge_line_manager_v1/",
    "research/hlm_real/",
    "src/hlm/",
)


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _posix(path: str) -> str:
    return str(PurePosixPath(path))


def _load_functional_manifest(repo_root: Path) -> frozenset[str]:
    manifest_env = os.environ.get("HLM_ASSIGNMENT_SCOPE_MANIFEST", "").strip()
    manifest_path = (
        Path(manifest_env).resolve()
        if manifest_env
        else (repo_root / _DEFAULT_MANIFEST_REL).resolve()
    )
    if not manifest_path.is_file():
        raise FileNotFoundError(f"functional manifest missing: {manifest_path}")
    paths: set[str] = set()
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        paths.add(_posix(parts[1]))
    return frozenset(paths)


def staged_paths(repo_root: Path) -> list[str]:
    proc = _run_git(repo_root, "diff", "--cached", "--name-only", "--diff-filter=ACM")
    if proc.returncode != 0:
        return []
    return [_posix(p) for p in (proc.stdout or "").splitlines() if p.strip()]


def _staged_triggers_hlm_enforcement(staged: list[str], functional: frozenset[str]) -> bool:
    if not staged:
        return False
    for path in staged:
        if path in functional:
            return True
        if any(path.startswith(prefix) for prefix in _HLM_PREFIXES):
            return True
    return False


@dataclass(frozen=True)
class AssignmentScope:
    baseline: str
    permit: frozenset[str]
    require: frozenset[str]


def _parse_scope_file(text: str) -> AssignmentScope:
    baseline = ""
    permit: set[str] = set()
    require: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"invalid scope line: {raw!r}")
        key, value = parts[0].lower(), _posix(parts[1].strip())
        if key == "baseline":
            baseline = value
        elif key == "permit":
            permit.add(value)
        elif key == "require":
            require.add(value)
        else:
            raise ValueError(f"unknown scope directive: {key!r}")
    if not baseline:
        raise ValueError("scope file missing baseline")
    if not permit:
        raise ValueError("scope file missing permit paths")
    if require - permit:
        raise ValueError("require paths must also be listed as permit")
    return AssignmentScope(baseline=baseline, permit=frozenset(permit), require=frozenset(require))


def _resolve_baseline(repo_root: Path, baseline: str) -> str:
    proc = _run_git(repo_root, "rev-parse", "--verify", f"{baseline}^{{commit}}")
    if proc.returncode != 0:
        raise ValueError(f"invalid baseline commit: {baseline!r}")
    return proc.stdout.strip()


def _functional_wt_changes(repo_root: Path, baseline_sha: str, functional: frozenset[str]) -> set[str]:
    changed: set[str] = set()
    for cmd in (
        ["diff", "--name-only", baseline_sha],
        ["diff", "--name-only", "--cached", baseline_sha],
        ["ls-files", "--others", "--exclude-standard"],
    ):
        proc = _run_git(repo_root, *cmd)
        if proc.returncode != 0:
            continue
        for line in (proc.stdout or "").splitlines():
            p = _posix(line.strip())
            if p and p in functional:
                changed.add(p)
    return changed


def resolve_scope_file(repo_root: Path) -> Path:
    explicit = os.environ.get("HLM_ASSIGNMENT_SCOPE_FILE", "").strip()
    if explicit:
        return Path(explicit).resolve()
    default = (repo_root / ".hlm_assignment_scope").resolve()
    return default


def evaluate(repo_root: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    staged = staged_paths(repo_root)
    if not staged:
        return True, []

    try:
        functional = _load_functional_manifest(repo_root)
    except FileNotFoundError as exc:
        return False, [str(exc)]

    if not _staged_triggers_hlm_enforcement(staged, functional):
        return True, []

    scope_path = resolve_scope_file(repo_root)
    if not scope_path.is_file():
        errors.append(
            "HLM assignment scope file missing "
            f"(set HLM_ASSIGNMENT_SCOPE_FILE or create {repo_root / '.hlm_assignment_scope'})"
        )
        return False, errors

    try:
        scope = _parse_scope_file(scope_path.read_text(encoding="utf-8"))
        baseline_sha = _resolve_baseline(repo_root, scope.baseline)
    except ValueError as exc:
        return False, [f"invalid assignment scope: {exc}"]

    for path in staged:
        if path not in scope.permit:
            errors.append(f"staged path not permitted by assignment scope: {path}")

    missing_required = scope.require - set(staged)
    for path in sorted(missing_required):
        errors.append(f"required staged path missing from commit: {path}")

    wt_functional = _functional_wt_changes(repo_root, baseline_sha, functional)
    for path in sorted(wt_functional):
        if path not in scope.permit:
            errors.append(
                f"functional working-tree change vs baseline not permitted: {path} "
                f"(baseline {baseline_sha[:12]})"
            )

    return (len(errors) == 0, errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="Repository root")
    args = parser.parse_args(argv)
    repo_root = args.root or Path.cwd()
    proc = _run_git(repo_root, "rev-parse", "--show-toplevel")
    if proc.returncode == 0 and proc.stdout:
        repo_root = Path(proc.stdout.strip())
    ok, errors = evaluate(repo_root)
    if ok:
        print("HLM assignment scope (staged): PASS")
        return 0
    print("HLM assignment scope (staged): BLOCKED")
    for err in errors:
        print(f"  - {err}")
    print("Operator must approve and supply HLM_ASSIGNMENT_SCOPE_FILE for each HLM assignment.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())