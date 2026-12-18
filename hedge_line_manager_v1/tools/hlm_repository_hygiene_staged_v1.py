#!/usr/bin/env python3
"""Pre-commit staged-path repository hygiene guard (HLM V2 lineage).

Inspects **staged** paths and blob content only. Never prints secret values.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

# Staged blob size limit (bytes). Recovery fixture paths may use RECOVERY_LARGE_ALLOWLIST.
MAX_STAGED_BYTES = 262_144
MAX_RECOVERY_FIXTURE_BYTES = 524_288

FORBIDDEN_PATH_SUBSTRINGS = (
    "/post_recovery/",
    "/.pytest_cache/",
    "/__pycache__/",
    "/.venv/",
    "/hlm_v2_observability/",
    "/node_modules/",
    "/.worktrees/",
)

FORBIDDEN_STAGED_SUFFIXES = (
    ".log",
    ".jsonl",
    ".pid",
    ".sqlite3",
    ".db",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".zip",
    ".7z",
    ".pyc",
    ".pyo",
)

RECOVERY_SESSION_ALLOWLIST_PREFIXES = (
    "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/",
    "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG23_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/",
    "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_CANONICAL_LIFECYCLE_ACCOUNTING_PROJECTION_20261212/pre_arm/",
)

DETERMINISTIC_FIXTURE_PREFIXES = (
    "tests/hlm_v2/fixtures/",
    "tests/hlm_v2/architecture_fixtures/",
    "tests/hlm_v2/baseline_oracle/",
)

# Dashboard research bundles (monolithic; incremental edits only — size guard exempt).
KNOWN_LARGE_DASHBOARD_JS = frozenset(
    {
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
        "dashboard/static/research_trp/chart.js",
    }
)

# Operator-approved embedded recovery archives (exact production bytes under source/).
RECOVERY_RUNTIME_ARCHIVE_PREFIXES = (
    "hedge_line_manager_v1/reports/recovery_archives/"
    "HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/recovery_runtime_20261218/source/",
)
MAX_RECOVERY_RUNTIME_ARCHIVE_BYTES = 1_048_576

# Synthetic credential patterns only (see test_repository_hygiene_protection.py).
SECRET_SCAN_EXEMPT_PATHS = frozenset(
    {
        "tests/hlm_v2/test_repository_hygiene_protection.py",
    }
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key_id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----")),
    (
        "api_secret_assignment",
        re.compile(
            r"(?i)(api[_-]?secret|api[_-]?key|access[_-]?token)\s*[:=]\s*['\"][^'\"]{12,}['\"]"
        ),
    ),
)

SENSITIVE_BASENAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        "config_telge.yaml",
        "config.local.yaml",
    }
)

RUNTIME_SESSION_GLOBS = (
    "live_real_exec.json",
    "ledger_hlm-",
)


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def staged_paths(repo_root: Path) -> list[str]:
    proc = _run_git(repo_root, "diff", "--cached", "--name-only", "--diff-filter=ACM")
    if proc.returncode != 0:
        return []
    return [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]


def staged_blob_bytes(repo_root: Path, path: str) -> bytes | None:
    proc = _run_git(repo_root, "show", f":{path}")
    if proc.returncode != 0:
        return None
    return (proc.stdout or "").encode("utf-8", errors="replace")


def _posix(path: str) -> str:
    return str(PurePosixPath(path))


def _under_prefix(path: str, prefix: str) -> bool:
    p = _posix(path)
    return p == prefix.rstrip("/") or p.startswith(prefix)


def _is_allowed_recovery_session(path: str) -> bool:
    return any(_under_prefix(path, p) for p in RECOVERY_SESSION_ALLOWLIST_PREFIXES)


def _is_deterministic_fixture(path: str) -> bool:
    return any(_under_prefix(path, p) for p in DETERMINISTIC_FIXTURE_PREFIXES)


def _is_checkpoint_doc(path: str) -> bool:
    p = _posix(path)
    return p.startswith("hedge_line_manager_v1/reports/recovery_checkpoints/") and (
        p.endswith("/CHECKPOINT.md") or p.endswith("CHECKPOINT.md")
    )


def check_path_rules(path: str) -> list[str]:
    errors: list[str] = []
    posix = _posix(path)
    basename = PurePosixPath(posix).name
    for sub in FORBIDDEN_PATH_SUBSTRINGS:
        if sub in f"/{posix}/":
            errors.append(f"forbidden path segment {sub!r}: {path}")
    lower = posix.lower()
    if basename in SENSITIVE_BASENAMES or basename.startswith(".env"):
        errors.append(f"sensitive env/config file must not be committed: {path}")
    if "/live_bots/" in f"/{posix}/" and (
        "/config/" in f"/{posix}/" or basename.endswith(".yaml") or basename.endswith(".yml")
    ):
        if not basename.endswith("fixed_cycle_config.json") and basename not in ("bots.json",):
            errors.append(f"live bot credential/config path blocked: {path}")
    for suf in FORBIDDEN_STAGED_SUFFIXES:
        if lower.endswith(suf) and not _is_checkpoint_doc(path):
            errors.append(f"forbidden generated/runtime suffix {suf!r}: {path}")
    if basename.endswith(".json"):
        if any(token in basename for token in RUNTIME_SESSION_GLOBS):
            if not (_is_allowed_recovery_session(path) or _is_deterministic_fixture(path)):
                errors.append(
                    f"runtime session/ledger JSON outside allowlist (use external archive or tests/hlm_v2/fixtures): {path}"
                )
    return errors


def check_blob_rules(path: str, blob: bytes) -> list[str]:
    errors: list[str] = []
    size = len(blob)
    max_sz = MAX_STAGED_BYTES
    if _is_allowed_recovery_session(path) or _is_deterministic_fixture(path):
        max_sz = MAX_RECOVERY_FIXTURE_BYTES
    if any(_under_prefix(path, p) for p in RECOVERY_RUNTIME_ARCHIVE_PREFIXES):
        max_sz = MAX_RECOVERY_RUNTIME_ARCHIVE_BYTES
    if _is_checkpoint_doc(path):
        max_sz = max(max_sz, MAX_STAGED_BYTES)
    if _posix(path) not in KNOWN_LARGE_DASHBOARD_JS and size > max_sz:
        errors.append(
            f"staged file too large ({size} bytes > {max_sz}): {path} "
            "(use external recovery archive; see docs/hlm_v2/REPOSITORY_HYGIENE.md)"
        )
    if b"\x00" in blob[:8192] and not path.endswith((".png", ".jpg", ".webp", ".gif", ".ico")):
        errors.append(f"unexpected binary content in staged file: {path}")
    try:
        text = blob.decode("utf-8")
    except UnicodeDecodeError:
        if not path.endswith(
            (".png", ".jpg", ".webp", ".gif", ".ico", ".woff", ".woff2", ".ttf")
        ):
            errors.append(f"non-text staged file not in image/font allowlist: {path}")
        return errors
    if _posix(path) not in SECRET_SCAN_EXEMPT_PATHS:
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(
                    f"potential secret pattern ({label}) in staged file: {path} "
                    "(redact or move to external secure storage)"
                )
    return errors


def evaluate_staged(repo_root: Path) -> tuple[bool, list[str]]:
    errors: list[str] = []
    paths = staged_paths(repo_root)
    if not paths:
        return True, []
    for path in paths:
        errors.extend(check_path_rules(path))
        blob = staged_blob_bytes(repo_root, path)
        if blob is not None:
            errors.extend(check_blob_rules(path, blob))
    return (len(errors) == 0, errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="Repository root")
    args = parser.parse_args(argv)
    repo_root = args.root or Path.cwd()
    proc = _run_git(repo_root, "rev-parse", "--show-toplevel")
    if proc.returncode == 0 and proc.stdout:
        repo_root = Path(proc.stdout.strip())
    ok, errors = evaluate_staged(repo_root)
    if ok:
        print("HLM repository hygiene (staged): PASS")
        return 0
    print("HLM repository hygiene (staged): BLOCKED")
    for err in errors:
        print(f"  - {err}")
    print("See docs/hlm_v2/REPOSITORY_HYGIENE.md")
    return 1


if __name__ == "__main__":
    sys.exit(main())