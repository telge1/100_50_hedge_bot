#!/usr/bin/env python3
"""HLM canonical development worktree + branch preflight (read-only; no git mutations)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

# Active single-source HLM development (operator-approved 2026-12-18).
CANONICAL_BRANCH = "hlm-v2"
CANONICAL_WORKTREE = Path(
    "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev"
).resolve()
SINGLE_SOURCE_FUNCTIONAL_RECOVERY_SHA = "b624027770272e868d131dd722fd29a9e4d2ddb8"

INTEGRATION_BRANCH = "feature/hlm-unified-direction-integration-v1"
INTEGRATION_WORKTREE = Path(
    "/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev"
).resolve()

# Historical modular V2 worktree (preservation only).
MODULAR_V2_WORKTREE = Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev").resolve()
MODULAR_V2_BRANCH = "feature/hlm-modular-v2-v1"
MODULAR_V2_FUNCTIONAL_BASE = "599d08ef8f1f3ced73caf3e1bbf532481d50c840"

MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST_ID = "MODULAR_V2_CLIENT_BYTE_DEPLOY_v1"
MODULAR_V2_CLIENT_BYTE_DEPLOY_SCOPE = "v2_client_byte_deploy"
MODULAR_V2_CLIENT_DISARMED_CLASSIFICATION = "DISARMED_CHART_ONLY"

MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST: frozenset[str] = frozenset(
    {
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
        "dashboard/static/js/research/research_charts.js",
        "dashboard/templates/research_charts.html",
    }
)

MODULAR_V2_MIXED_BYTE_DEPLOY_ALLOWLIST_ID = "MODULAR_V2_MIXED_BYTE_DEPLOY_v1"
MODULAR_V2_MIXED_BYTE_DEPLOY_SCOPE = "v2_mixed_byte_deploy"
MODULAR_V2_MIXED_BYTE_DEPLOY_ALLOWLIST: frozenset[str] = frozenset(
    {
        "dashboard/research_charts/hlm_live_service_v1.py",
        "dashboard/research_charts/hlm_live_preview_sync_v1.py",
        "dashboard/research_charts/hlm_live_setup_reset_state_v1.py",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
        "dashboard/static/js/research/research_charts.js",
        "dashboard/templates/research_charts.html",
    }
)
# Immutable functional candidate for the sole authorized six-path mixed byte-deploy.
MODULAR_V2_MIXED_BYTE_DEPLOY_AUTHORIZED_CANDIDATE_SHA = (
    "b935c510d08abda68e96502cb530d5087a410a6a"
)

MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS = "static/js/research/research_charts.js?v="
MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER = "static/js/research/hlm_hedge_manager_v1.js?v="

# Integration lineage: commits must be on the approved canonical integration history
# (anchored baseline), not merely on an arbitrarily rewritten branch tip.
CANONICAL_LINEAGE_REF = f"refs/heads/{INTEGRATION_BRANCH}"
CANONICAL_LINEAGE_ANCHOR_TAG = (
    "recovery-hlm-cross-lock-economic-fee-correction-verified-20261212T1315Z"
)
CANONICAL_LINEAGE_ANCHOR_SHA = "7076c08a40cf54a1d9ce9c4f5012a7d2e67ce444"

# Deploy lineage (single-source authority): hlm-v2 + immutable baseline tag.
HLM_V2_DEPLOY_LINEAGE_REF = f"refs/heads/{CANONICAL_BRANCH}"
HLM_V2_DEPLOY_LINEAGE_ANCHOR_TAG = "HLM_V2_SINGLE_SOURCE_BASELINE_20261218"
HLM_V2_DEPLOY_LINEAGE_ANCHOR_SHA = "f5c7c08a30fa161b90a91b4d6a961359f812ff15"

HLM_STAGED_PATH_PREFIXES = (
    "dashboard/research_charts/hlm_",
    "dashboard/static/js/research/hlm_",
    "hedge_line_manager_v1/",
    "research/hlm_real/",
)

OVERRIDE_ENV = "HLM_CANONICAL_DEVELOPMENT_OVERRIDE"
OVERRIDE_REASON_ENV = "HLM_CANONICAL_OVERRIDE_REASON"


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def resolved_repo_root(start: Path | None = None) -> Path:
    root = start or Path.cwd()
    proc = _run_git(root, "rev-parse", "--show-toplevel")
    if proc.returncode != 0:
        raise RuntimeError(f"not a git repository: {root}\n{proc.stderr}")
    return Path(proc.stdout.strip()).resolve()


def git_identity(repo_root: Path) -> dict[str, str]:
    branch_proc = _run_git(repo_root, "branch", "--show-current")
    branch = (branch_proc.stdout or "").strip()
    head_proc = _run_git(repo_root, "rev-parse", "HEAD")
    head = (head_proc.stdout or "").strip()
    sym = _run_git(repo_root, "symbolic-ref", "-q", "HEAD")
    detached = sym.returncode != 0
    wt_proc = _run_git(repo_root, "worktree", "list", "--porcelain")
    worktree_path = repo_root
    if wt_proc.returncode == 0:
        lines = wt_proc.stdout.splitlines()
        i = 0
        while i < len(lines):
            if lines[i].startswith("worktree "):
                wt = Path(lines[i].split(" ", 1)[1].strip()).resolve()
                details: dict[str, str] = {"worktree": str(wt)}
                i += 1
                while i < len(lines) and not lines[i].startswith("worktree "):
                    if lines[i].startswith("branch "):
                        details["branch"] = lines[i].split(" ", 1)[1].strip()
                    if lines[i].startswith("detached"):
                        details["detached"] = "1"
                    i += 1
                if wt == repo_root:
                    worktree_path = wt
                    break
            else:
                i += 1
    return {
        "repo_root": str(repo_root),
        "worktree_path": str(worktree_path),
        "branch": branch,
        "head": head,
        "detached": "1" if detached else "0",
    }


def override_active() -> tuple[bool, str]:
    if os.environ.get(OVERRIDE_ENV) not in ("1", "true", "TRUE", "yes", "YES"):
        return False, ""
    reason = (os.environ.get(OVERRIDE_REASON_ENV) or "").strip()
    if not reason:
        return False, ""
    return True, reason


def modular_v2_lineage_authorized(repo_root: Path) -> tuple[bool, dict[str, Any]]:
    id_ = git_identity(repo_root)
    detail: dict[str, Any] = {"identity": id_, "functional_base": MODULAR_V2_FUNCTIONAL_BASE}
    if Path(id_["worktree_path"]).resolve() != MODULAR_V2_WORKTREE:
        return False, {**detail, "reason": "worktree_not_modular_v2"}
    if id_["branch"] != MODULAR_V2_BRANCH:
        return False, {**detail, "reason": "branch_not_modular_v2"}
    head = id_["head"]
    on_base = (
        _run_git(repo_root, "merge-base", "--is-ancestor", MODULAR_V2_FUNCTIONAL_BASE, head).returncode == 0
    )
    if head != MODULAR_V2_FUNCTIONAL_BASE and not on_base:
        return False, {**detail, "reason": "head_not_descendant_of_functional_base"}
    return True, {**detail, "authorized": True}


def evaluate_development(repo_root: Path) -> dict:
    """Active HLM development: sole source root + hlm-v2 branch only."""
    id_ = git_identity(repo_root)
    expected = {
        "branch": CANONICAL_BRANCH,
        "worktree_path": str(CANONICAL_WORKTREE),
        "functional_recovery_sha": SINGLE_SOURCE_FUNCTIONAL_RECOVERY_SHA,
    }
    blockers: list[str] = []
    if id_["detached"] == "1":
        blockers.append("DETACHED_HEAD")
    if Path(id_["worktree_path"]).resolve() != CANONICAL_WORKTREE:
        blockers.append("WORKTREE_PATH_MISMATCH")
    if id_["branch"] != CANONICAL_BRANCH:
        blockers.append("BRANCH_MISMATCH")
    if (
        id_["branch"] == MODULAR_V2_BRANCH
        and Path(id_["worktree_path"]).resolve() == MODULAR_V2_WORKTREE
    ):
        blockers.append("MODULAR_V2_WORKTREE_HISTORICAL_PRESERVATION_ONLY")
    if (
        id_["branch"] == INTEGRATION_BRANCH
        and Path(id_["worktree_path"]).resolve() == INTEGRATION_WORKTREE
    ):
        blockers.append("INTEGRATION_BRANCH_HISTORICAL_PRESERVATION_ONLY")
    ok = not blockers
    return {
        "ok": ok,
        "blockers": blockers,
        "identity": id_,
        "lineage": {"functional_recovery_sha": SINGLE_SOURCE_FUNCTIONAL_RECOVERY_SHA},
        "expected": expected,
    }


def resolve_canonical_lineage_anchor(repo_root: Path) -> tuple[str | None, dict]:
    for ref in (CANONICAL_LINEAGE_ANCHOR_TAG, CANONICAL_LINEAGE_ANCHOR_SHA):
        proc = _run_git(repo_root, "rev-parse", "--verify", ref)
        if proc.returncode == 0:
            sha = proc.stdout.strip()
            return sha, {"ref": ref, "sha": sha}
    return None, {
        "error": "canonical_lineage_anchor_missing",
        "tried": [CANONICAL_LINEAGE_ANCHOR_TAG, CANONICAL_LINEAGE_ANCHOR_SHA],
    }


def candidate_on_canonical_lineage(repo_root: Path, candidate_sha: str) -> tuple[bool, dict]:
    ref = CANONICAL_LINEAGE_REF
    verify_ref = _run_git(repo_root, "rev-parse", "--verify", ref)
    if verify_ref.returncode != 0:
        return False, {"error": "canonical_branch_ref_missing", "ref": ref, "stderr": verify_ref.stderr}
    tip = verify_ref.stdout.strip()
    anchor_sha, anchor_detail = resolve_canonical_lineage_anchor(repo_root)
    if not anchor_sha:
        return False, {
            "error": "canonical_lineage_anchor_missing",
            "anchor": anchor_detail,
            "canonical_branch_tip": tip,
            "candidate_sha": candidate_sha,
        }
    tip_has_anchor = _run_git(repo_root, "merge-base", "--is-ancestor", anchor_sha, tip).returncode == 0
    candidate_has_anchor = (
        _run_git(repo_root, "merge-base", "--is-ancestor", anchor_sha, candidate_sha).returncode == 0
    )
    on_tip = _run_git(repo_root, "merge-base", "--is-ancestor", candidate_sha, tip).returncode == 0
    on_lineage = tip_has_anchor and candidate_has_anchor and on_tip
    detail = {
        "candidate_sha": candidate_sha,
        "canonical_branch_tip": tip,
        "lineage_anchor_sha": anchor_sha,
        "lineage_anchor": anchor_detail,
        "tip_contains_lineage_anchor": tip_has_anchor,
        "candidate_contains_lineage_anchor": candidate_has_anchor,
        "is_ancestor_of_tip": on_tip,
        "on_approved_canonical_integration_lineage": on_lineage,
    }
    if not tip_has_anchor:
        detail["error"] = "canonical_branch_tip_not_on_approved_lineage"
    elif not candidate_has_anchor:
        detail["error"] = "candidate_not_on_approved_lineage_anchor"
    elif not on_tip:
        detail["error"] = "candidate_not_reachable_from_canonical_tip"
    return on_lineage, detail


def resolve_hlm_v2_deploy_lineage_anchor(repo_root: Path) -> tuple[str | None, dict]:
    peeled_ref = f"{HLM_V2_DEPLOY_LINEAGE_ANCHOR_TAG}^{{commit}}"
    proc = _run_git(repo_root, "rev-parse", "--verify", peeled_ref)
    if proc.returncode != 0:
        proc = _run_git(repo_root, "rev-parse", "--verify", HLM_V2_DEPLOY_LINEAGE_ANCHOR_SHA)
    if proc.returncode != 0:
        return None, {
            "error": "hlm_v2_deploy_lineage_anchor_tag_missing",
            "tried": [peeled_ref, HLM_V2_DEPLOY_LINEAGE_ANCHOR_SHA],
        }
    peeled = proc.stdout.strip()
    if peeled != HLM_V2_DEPLOY_LINEAGE_ANCHOR_SHA:
        return None, {
            "error": "hlm_v2_deploy_lineage_anchor_tag_sha_mismatch",
            "tag": HLM_V2_DEPLOY_LINEAGE_ANCHOR_TAG,
            "expected_sha": HLM_V2_DEPLOY_LINEAGE_ANCHOR_SHA,
            "actual_sha": peeled,
        }
    return peeled, {
        "ref": HLM_V2_DEPLOY_LINEAGE_ANCHOR_TAG,
        "sha": peeled,
        "pinned_sha_verified": True,
    }


def candidate_on_hlm_v2_deploy_lineage(repo_root: Path, candidate_sha: str) -> tuple[bool, dict]:
    """Candidate on approved hlm-v2 deploy history (single-source baseline anchor)."""
    ref = HLM_V2_DEPLOY_LINEAGE_REF
    verify_ref = _run_git(repo_root, "rev-parse", "--verify", ref)
    if verify_ref.returncode != 0:
        return False, {"error": "hlm_v2_branch_ref_missing", "ref": ref, "stderr": verify_ref.stderr}
    tip = verify_ref.stdout.strip()
    anchor_sha, anchor_detail = resolve_hlm_v2_deploy_lineage_anchor(repo_root)
    if not anchor_sha:
        return False, {
            "error": "hlm_v2_deploy_lineage_anchor_missing",
            "anchor": anchor_detail,
            "canonical_branch_tip": tip,
            "candidate_sha": candidate_sha,
        }
    tip_has_anchor = _run_git(repo_root, "merge-base", "--is-ancestor", anchor_sha, tip).returncode == 0
    candidate_has_anchor = (
        _run_git(repo_root, "merge-base", "--is-ancestor", anchor_sha, candidate_sha).returncode == 0
    )
    on_tip = _run_git(repo_root, "merge-base", "--is-ancestor", candidate_sha, tip).returncode == 0
    on_lineage = tip_has_anchor and candidate_has_anchor and on_tip
    detail = {
        "lineage_kind": "hlm_v2_single_source",
        "candidate_sha": candidate_sha,
        "canonical_branch_tip": tip,
        "lineage_anchor_sha": anchor_sha,
        "lineage_anchor": anchor_detail,
        "tip_contains_lineage_anchor": tip_has_anchor,
        "candidate_contains_lineage_anchor": candidate_has_anchor,
        "is_ancestor_of_tip": on_tip,
        "on_approved_hlm_v2_deploy_lineage": on_lineage,
    }
    if not tip_has_anchor:
        detail["error"] = "hlm_v2_tip_not_on_approved_lineage"
    elif not candidate_has_anchor:
        detail["error"] = "candidate_not_on_hlm_v2_lineage_anchor"
    elif not on_tip:
        detail["error"] = "candidate_not_reachable_from_hlm_v2_tip"
    return on_lineage, detail


def candidate_on_modular_v2_deploy_lineage(repo_root: Path, candidate_sha: str) -> tuple[bool, dict]:
    """Candidate on V2 branch history with functional-base ancestry."""
    v2_src_ok, v2_src_detail = modular_v2_lineage_authorized(repo_root)
    verify = _run_git(repo_root, "cat-file", "-e", f"{candidate_sha}^{{commit}}")
    if verify.returncode != 0:
        return False, {
            "error": "candidate_unknown",
            "candidate_sha": candidate_sha,
            "v2_source": v2_src_detail,
        }
    ref = f"refs/heads/{MODULAR_V2_BRANCH}"
    tip_proc = _run_git(repo_root, "rev-parse", "--verify", ref)
    if tip_proc.returncode != 0:
        return False, {
            "error": "v2_branch_ref_missing",
            "ref": ref,
            "candidate_sha": candidate_sha,
        }
    tip = tip_proc.stdout.strip()
    on_base = (
        _run_git(repo_root, "merge-base", "--is-ancestor", MODULAR_V2_FUNCTIONAL_BASE, candidate_sha).returncode
        == 0
    )
    on_tip = _run_git(repo_root, "merge-base", "--is-ancestor", candidate_sha, tip).returncode == 0
    ok = v2_src_ok and on_base and on_tip
    detail: dict[str, Any] = {
        "candidate_sha": candidate_sha,
        "v2_branch_tip": tip,
        "functional_base": MODULAR_V2_FUNCTIONAL_BASE,
        "v2_source_authorized": v2_src_ok,
        "v2_source": v2_src_detail,
        "candidate_on_functional_base_lineage": on_base,
        "is_ancestor_of_v2_tip": on_tip,
        "on_modular_v2_deploy_lineage": ok,
    }
    if not v2_src_ok:
        detail["error"] = "v2_source_worktree_or_branch_invalid"
    elif not on_base:
        detail["error"] = "candidate_not_on_v2_functional_base_lineage"
    elif not on_tip:
        detail["error"] = "candidate_not_reachable_from_v2_tip"
    return ok, detail


def staged_hlm_paths(repo_root: Path) -> list[str]:
    proc = _run_git(repo_root, "diff", "--cached", "--name-only")
    if proc.returncode != 0:
        return []
    out: list[str] = []
    for line in (proc.stdout or "").splitlines():
        path = line.strip()
        if not path:
            continue
        if any(path.startswith(p) for p in HLM_STAGED_PATH_PREFIXES):
            out.append(path)
    return out


def format_report(result: dict) -> str:
    lines = ["HLM canonical development preflight"]
    exp = result.get("expected") or {}
    ident = result.get("identity") or {}
    lines.append(f"  expected branch: {exp.get('branch')}")
    lines.append(f"  expected worktree: {exp.get('worktree_path')}")
    lines.append(f"  actual branch: {ident.get('branch')!r}")
    lines.append(f"  actual worktree: {ident.get('worktree_path')}")
    lines.append(f"  actual HEAD: {ident.get('head')}")
    lines.append(f"  detached HEAD: {ident.get('detached') == '1'}")
    if result.get("ok"):
        lines.append("  result: PASS")
    else:
        lines.append("  result: BLOCKED")
        for b in result.get("blockers") or []:
            lines.append(f"  blocker: {b}")
    return "\n".join(lines)


def cmd_dev(repo_root: Path) -> int:
    overridden, reason = override_active()
    result = evaluate_development(repo_root)
    if overridden:
        print(format_report(result))
        print(f"  override: ACTIVE ({OVERRIDE_ENV}) reason={reason!r}")
        return 0
    print(format_report(result))
    return 0 if result["ok"] else 1



def cmd_recovery_publication(repo_root: Path) -> int:
    """Validate an explicitly operator-authorized recovery-only commit."""
    import hashlib
    import json
    import re

    def require(condition: bool, reason: str) -> None:
        if not condition:
            raise ValueError(reason)

    def git_bytes(*args: str) -> bytes:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            check=False,
        )
        require(proc.returncode == 0, "RECOVERY_GIT_QUERY_FAILED")
        return proc.stdout

    def digest(blob: bytes) -> str:
        return hashlib.sha256(blob).hexdigest()

    try:
        backup_root = (
            CANONICAL_WORKTREE.parent.parent / "backups"
        ).resolve()

        root = repo_root.resolve()
        plan_name = os.environ.get(
            "HLM_RECOVERY_PUBLICATION_PLAN", ""
        )
        plan_sha = os.environ.get(
            "HLM_RECOVERY_PUBLICATION_PLAN_SHA256", ""
        )

        require(bool(plan_name), "RECOVERY_PLAN_REQUIRED")
        require(
            re.fullmatch(r"[0-9a-f]{64}", plan_sha) is not None,
            "RECOVERY_PLAN_SHA_REQUIRED",
        )

        require(root != CANONICAL_WORKTREE, "RECOVERY_NOT_PRODUCTION")
        require(
            root != backup_root and root.is_relative_to(backup_root),
            "RECOVERY_ROOT_OUTSIDE_BACKUPS",
        )

        plan_path = Path(plan_name).resolve(strict=True)

        require(
            plan_path.is_file()
            and plan_path.is_relative_to(backup_root)
            and not plan_path.is_relative_to(root),
            "RECOVERY_PLAN_LOCATION_INVALID",
        )

        info = plan_path.stat()
        require(info.st_uid == os.getuid(), "RECOVERY_PLAN_OWNER_INVALID")
        require(
            info.st_mode & 0o077 == 0,
            "RECOVERY_PLAN_PERMISSIONS_INVALID",
        )
        require(info.st_size <= 131072, "RECOVERY_PLAN_TOO_LARGE")

        raw = plan_path.read_bytes()
        require(digest(raw) == plan_sha, "RECOVERY_PLAN_SHA_MISMATCH")

        plan = json.loads(raw)
        require(isinstance(plan, dict), "RECOVERY_PLAN_INVALID")
        require(plan.get("version") == 1, "RECOVERY_PLAN_VERSION_INVALID")
        require(plan.get("root") == str(root), "RECOVERY_ROOT_MISMATCH")

        identity = git_identity(root)
        branch = plan.get("branch")
        parent = plan.get("parent")

        require(
            isinstance(branch, str) and branch.startswith("dev/hlm-"),
            "RECOVERY_BRANCH_NAMESPACE_INVALID",
        )
        require(
            identity["branch"] == branch
            and identity["detached"] == "0",
            "RECOVERY_BRANCH_MISMATCH",
        )
        require(
            isinstance(parent, str)
            and re.fullmatch(r"[0-9a-f]{40}", parent) is not None
            and identity["head"] == parent,
            "RECOVERY_PARENT_MISMATCH",
        )

        require(
            (root / ".git").is_dir()
            and not (root / ".git").is_symlink(),
            "RECOVERY_REPOSITORY_NOT_INDEPENDENT",
        )

        for option in ("--git-dir", "--git-common-dir"):
            actual = Path(
                git_bytes(
                    "rev-parse", "--path-format=absolute", option
                ).decode().strip()
            ).resolve()
            require(
                actual == root / ".git",
                "RECOVERY_SHARED_GIT_ADMINISTRATION",
            )

        require(
            not (root / ".git/objects/info/alternates").exists(),
            "RECOVERY_SHARED_OBJECT_STORE",
        )

        index = Path(
            git_bytes(
                "rev-parse", "--path-format=absolute",
                "--git-path", "index"
            ).decode().strip()
        ).resolve()

        require(index == root / ".git/index", "RECOVERY_INDEX_MISMATCH")

        remote = git_bytes(
            "config", "--local", "--get", "remote.origin.url"
        ).decode().strip()

        require(remote in {
            "https://github.com/telge1/100_50_hedge_bot",
            "https://github.com/telge1/100_50_hedge_bot.git",
            "git@github.com:telge1/100_50_hedge_bot.git",
            "ssh://git@github.com/telge1/100_50_hedge_bot.git",
        }, "RECOVERY_REMOTE_MISMATCH")

        require(
            not override_active()[0],
            "RECOVERY_DEVELOPMENT_OVERRIDE_FORBIDDEN",
        )

        files = plan.get("files")
        require(
            isinstance(files, dict) and bool(files),
            "RECOVERY_FILES_REQUIRED",
        )

        raw_status = git_bytes(
            "diff", "--cached", "--name-status",
            "-z", "--no-renames", "HEAD", "--"
        )

        records = raw_status.split(b"\0")
        require(records[-1] == b"", "RECOVERY_STATUS_INVALID")
        records = records[:-1]
        require(len(records) % 2 == 0, "RECOVERY_STATUS_INVALID")

        staged = set()

        for i in range(0, len(records), 2):
            status = records[i]
            path = records[i + 1].decode("utf-8")

            require(status == b"M", "RECOVERY_ONLY_MODIFICATIONS_ALLOWED")
            require(path in files, "RECOVERY_UNAPPROVED_STAGED_PATH")
            staged.add(path)

        require(bool(staged), "RECOVERY_NO_STAGED_FILES")

        expected_changed = set()

        for path, expected in files.items():
            require(isinstance(path, str), "RECOVERY_PATH_INVALID")
            require(
                re.fullmatch(r"[A-Za-z0-9_./-]+", path) is not None
                and not path.startswith("/")
                and all(p not in ("", ".", "..") for p in path.split("/")),
                "RECOVERY_PATH_INVALID",
            )
            require(
                isinstance(expected, str)
                and re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
                "RECOVERY_FILE_SHA_INVALID",
            )

            tree = git_bytes("ls-tree", "-z", "HEAD", "--", path)
            index_row = git_bytes("ls-files", "--stage", "-z", "--", path)

            require(
                tree.count(b"\0") == 1
                and index_row.count(b"\0") == 1,
                "RECOVERY_FILE_IDENTITY_INVALID",
            )

            old_meta = tree.split(b"\t", 1)[0].split()
            new_meta = index_row.split(b"\t", 1)[0].split()

            require(
                len(old_meta) == 3 and len(new_meta) == 3
                and old_meta[1] == b"blob"
                and old_meta[0] in (b"100644", b"100755")
                and old_meta[0] == new_meta[0]
                and new_meta[2] == b"0",
                "RECOVERY_FILE_MODE_CHANGED",
            )

            old_blob = git_bytes("cat-file", "blob", f"HEAD:{path}")
            new_blob = git_bytes("cat-file", "blob", f":{path}")

            require(digest(new_blob) == expected, "RECOVERY_FILE_SHA_MISMATCH")

            if old_blob != new_blob:
                expected_changed.add(path)

        require(
            staged == expected_changed,
            "RECOVERY_STAGED_INVENTORY_MISMATCH",
        )

    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        print(f"HLM recovery publication: BLOCKED ({exc})")
        return 1

    print("HLM recovery publication: PASS")
    print(f"  branch: {branch}")
    print(f"  parent: {parent}")
    print(f"  exact staged files: {len(staged)}")
    return 0


def cmd_staged(repo_root: Path) -> int:
    if (os.environ.get('HLM_RECOVERY_PUBLICATION_PLAN')
            or os.environ.get('HLM_RECOVERY_PUBLICATION_PLAN_SHA256')):
        return cmd_recovery_publication(repo_root)
    paths = staged_hlm_paths(repo_root)
    if not paths:
        return 0
    overridden, reason = override_active()
    result = evaluate_development(repo_root)
    if overridden:
        print(format_report(result))
        print(f"  staged_hlm_files: {len(paths)}")
        print(f"  override: ACTIVE reason={reason!r}")
        return 0
    print(format_report(result))
    if not result["ok"]:
        print(f"  staged_hlm_files ({len(paths)}):")
        for p in paths[:20]:
            print(f"    - {p}")
        if len(paths) > 20:
            print(f"    ... and {len(paths) - 20} more")
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=("dev", "staged"),
        help="dev=worktree preflight; staged=pre-commit (only if HLM paths staged)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Repository root (default: resolve from cwd)",
    )
    args = parser.parse_args(argv)
    try:
        repo_root = resolved_repo_root(args.root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.mode == "dev":
        return cmd_dev(repo_root)
    return cmd_staged(repo_root)


if __name__ == "__main__":
    raise SystemExit(main())