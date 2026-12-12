#!/usr/bin/env python3
"""HLM byte-deploy preflight: canonical lineage, authorized SHA, checkpoint, manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from hlm_canonical_development_preflight_v1 import (  # noqa: E402
    CANONICAL_BRANCH,
    CANONICAL_WORKTREE,
    OVERRIDE_ENV,
    OVERRIDE_REASON_ENV,
    candidate_on_canonical_lineage,
    format_report,
    git_identity,
    override_active,
    resolved_repo_root,
    evaluate_development,
)

PRODUCTION_RUNTIME_ROOT = Path(
    "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev"
).resolve()


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_manifest(manifest_path: Path) -> list[tuple[str, str, str]]:
    """Return list of (sha256, path) from manifest lines."""
    rows: list[tuple[str, str, str]] = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, rel = parts[0], parts[1].strip()
        if rel.startswith(str(CANONICAL_WORKTREE)):
            rel = rel[len(str(CANONICAL_WORKTREE)) + 1 :]
        if rel.startswith(str(PRODUCTION_RUNTIME_ROOT)):
            rel = rel[len(str(PRODUCTION_RUNTIME_ROOT)) + 1 :]
        rows.append((digest, rel, line))
    return rows


def evaluate_deployment(
    source_root: Path,
    candidate_sha: str,
    *,
    mode: str,
    authorized_sha: str | None,
    checkpoint_path: Path | None,
    manifest_path: Path | None,
    runtime_root: Path | None,
) -> dict:
    blockers: list[str] = []
    production_mode = mode == "production"
    dev = evaluate_development(source_root)
    if not dev["ok"]:
        blockers.extend(dev["blockers"])
    if git_identity(source_root)["head"] != candidate_sha:
        verify = _run_git(source_root, "cat-file", "-e", f"{candidate_sha}^{{commit}}")
        if verify.returncode != 0:
            blockers.append("CANDIDATE_SHA_UNKNOWN")
    lineage_ok, lineage_detail = candidate_on_canonical_lineage(source_root, candidate_sha)
    if not lineage_ok:
        blockers.append("CANDIDATE_NOT_ON_CANONICAL_INTEGRATION_LINEAGE")
    if production_mode:
        if not authorized_sha:
            blockers.append("DEPLOY_AUTHORIZED_SHA_MISSING")
        if checkpoint_path is None:
            blockers.append("DEPLOY_CHECKPOINT_NOT_PROVIDED")
        if manifest_path is None:
            blockers.append("RUNTIME_MANIFEST_NOT_PROVIDED")
    if authorized_sha and candidate_sha != authorized_sha:
        blockers.append("CANDIDATE_SHA_NOT_AUTHORIZED")
    checkpoint_detail: dict | None = None
    if checkpoint_path is not None:
        if not checkpoint_path.is_file():
            blockers.append("DEPLOY_CHECKPOINT_MISSING")
        else:
            text = checkpoint_path.read_text(encoding="utf-8", errors="replace")
            checkpoint_detail = {"path": str(checkpoint_path), "mentions_candidate": candidate_sha in text}
            if candidate_sha not in text and authorized_sha and authorized_sha in text:
                checkpoint_detail["mentions_authorized"] = True
            elif candidate_sha not in text:
                blockers.append("DEPLOY_CHECKPOINT_DOES_NOT_REFERENCE_CANDIDATE")
    manifest_detail: dict | None = None
    if manifest_path is not None:
        if not manifest_path.is_file():
            blockers.append("RUNTIME_MANIFEST_MISSING")
        else:
            mismatches: list[str] = []
            rows = parse_manifest(manifest_path)
            base = runtime_root or PRODUCTION_RUNTIME_ROOT
            for digest, rel, _raw in rows:
                target = base / rel
                if not target.is_file():
                    mismatches.append(f"missing:{rel}")
                    continue
                actual = sha256_file(target)
                if actual != digest:
                    mismatches.append(f"hash:{rel}")
            manifest_detail = {
                "path": str(manifest_path),
                "files_checked": len(rows),
                "mismatches": mismatches[:30],
            }
            if mismatches:
                blockers.append("RUNTIME_MANIFEST_INCONSISTENT")
    return {
        "ok": not blockers,
        "blockers": blockers,
        "mode": mode,
        "development": dev,
        "candidate_sha": candidate_sha,
        "authorized_sha": authorized_sha,
        "lineage": lineage_detail,
        "checkpoint": checkpoint_detail,
        "manifest": manifest_detail,
        "source_root": str(source_root),
        "production_runtime_root_note": (
            "Production runtime Git HEAD is not required to equal candidate SHA "
            "(byte-deploy architecture)."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=CANONICAL_WORKTREE)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument(
        "--mode",
        choices=("production", "inspect"),
        default="inspect",
        help="production=fail-closed byte-deploy; inspect=read-only candidate checks",
    )
    parser.add_argument("--authorized-sha", default=os.environ.get("HLM_DEPLOY_AUTHORIZED_SHA"))
    parser.add_argument("--checkpoint", type=Path, default=None)
    parser.add_argument("--manifest-sha256", type=Path, default=None)
    parser.add_argument("--runtime-root", type=Path, default=PRODUCTION_RUNTIME_ROOT)
    args = parser.parse_args(argv)
    overridden, reason = override_active()
    try:
        source_root = resolved_repo_root(args.source_root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    result = evaluate_deployment(
        source_root,
        args.candidate_sha.strip(),
        mode=args.mode,
        authorized_sha=(args.authorized_sha or "").strip() or None,
        checkpoint_path=args.checkpoint,
        manifest_path=args.manifest_sha256,
        runtime_root=args.runtime_root.resolve() if args.runtime_root else None,
    )
    print(format_report(result["development"]))
    print(f"  deploy mode: {result['mode']}")
    print(f"  deploy candidate: {result['candidate_sha']}")
    if result.get("authorized_sha"):
        print(f"  authorized SHA: {result['authorized_sha']}")
    if result["ok"]:
        print("  deploy preflight: PASS")
    else:
        print("  deploy preflight: BLOCKED")
        for b in result["blockers"]:
            print(f"  deploy blocker: {b}")
    if overridden:
        print(f"  override: ACTIVE reason={reason!r}")
        return 0
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())