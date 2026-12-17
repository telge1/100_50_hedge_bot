#!/usr/bin/env python3
"""HLM byte-deploy preflight: canonical lineage, authorized SHA, checkpoint, manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from hlm_canonical_development_preflight_v1 import (  # noqa: E402
    MODULAR_V2_BRANCH,
    MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST,
    MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST_ID,
    MODULAR_V2_CLIENT_BYTE_DEPLOY_SCOPE,
    MODULAR_V2_CLIENT_DISARMED_CLASSIFICATION,
    MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER,
    MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS,
    MODULAR_V2_WORKTREE,
    candidate_on_canonical_lineage,
    candidate_on_modular_v2_deploy_lineage,
    format_report,
    git_identity,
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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_manifest_relpath(raw: str) -> str | None:
    rel = raw.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    if not rel or rel.startswith("/"):
        return None
    parts = Path(rel).parts
    if ".." in parts:
        return None
    return str(Path(*parts))


def parse_manifest(manifest_path: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return (rows, errors). rows: (digest, normalized_rel, raw_line)."""
    rows: list[tuple[str, str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            errors.append(f"malformed_manifest_line:{line[:80]}")
            continue
        digest, rel_raw = parts[0].lower(), parts[1].strip()
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            errors.append(f"invalid_digest:{rel_raw}")
            continue
        rel = normalize_manifest_relpath(rel_raw)
        if rel is None:
            errors.append(f"invalid_manifest_path:{rel_raw}")
            continue
        if rel in seen:
            errors.append(f"duplicate_manifest_path:{rel}")
            continue
        seen.add(rel)
        rows.append((digest, rel, line))
    return rows, errors


def git_object_bytes(repo_root: Path, candidate_sha: str, rel_path: str) -> bytes | None:
    proc = _run_git(repo_root, "show", f"{candidate_sha}:{rel_path}")
    if proc.returncode != 0:
        return None
    return proc.stdout.encode("utf-8") if isinstance(proc.stdout, str) else proc.stdout


def parse_checkpoint_kv(checkpoint_path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in checkpoint_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s*([a-z0-9_]+):\s*(\S+)\s*$", line, re.IGNORECASE)
        if m:
            out[m.group(1).lower()] = m.group(2)
    return out


def verify_v2_client_template_cache_substitutions(
    production_bytes: bytes, staged_bytes: bytes, *, expected_token: str
) -> list[str]:
    prod_lines = production_bytes.decode("utf-8", errors="replace").splitlines()
    staged_lines = staged_bytes.decode("utf-8", errors="replace").splitlines()
    if len(prod_lines) != len(staged_lines):
        return ["template_line_count_mismatch"]
    errors: list[str] = []
    changed_indices: list[int] = []
    for i, (a, b) in enumerate(zip(prod_lines, staged_lines)):
        if a != b:
            changed_indices.append(i)
    if len(changed_indices) != 2:
        return [f"template_changed_line_count:{len(changed_indices)}_expected_2"]
    html_rel = "dashboard/templates/research_charts.html"
    for idx in changed_indices:
        prod, staged = prod_lines[idx], staged_lines[idx]
        has_rc = MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS in prod or MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS in staged
        has_hm = MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER in prod or MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER in staged
        if MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS in prod and MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS in staged:
            if not _line_only_v_substitution(prod, staged, expected_token):
                errors.append(f"research_charts_script_token_invalid:line_{idx + 1}")
        elif MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER in prod and MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER in staged:
            if not _line_only_v_substitution(prod, staged, expected_token):
                errors.append(f"hlm_hedge_manager_script_token_invalid:line_{idx + 1}")
        else:
            errors.append(f"unexpected_template_change:line_{idx + 1}")
        if has_rc and has_hm and idx == changed_indices[0]:
            pass
    rc_found = hm_found = False
    for idx in changed_indices:
        line = prod_lines[idx]
        if MODULAR_V2_CLIENT_SCRIPT_RESEARCH_CHARTS in line:
            rc_found = True
        if MODULAR_V2_CLIENT_SCRIPT_HEDGE_MANAGER in line:
            hm_found = True
    if not rc_found or not hm_found:
        errors.append("missing_required_script_line_change")
    return errors


def _line_only_v_substitution(prod: str, staged: str, expected_token: str) -> bool:
    if prod == staged:
        return False
    prod_key, prod_suf = _split_v_query(prod)
    staged_key, staged_suf = _split_v_query(staged)
    if prod_key is None or staged_key is None:
        return False
    if prod_key[0] != staged_key[0] or prod_suf != staged_suf:
        return False
    if prod_key[1] == staged_key[1]:
        return False
    return staged_key[1] == expected_token


def _split_v_query(line: str) -> tuple[tuple[str, str] | None, str]:
    marker = "?v="
    if marker not in line:
        return None, ""
    before, rest = line.split(marker, 1)
    if '"' in rest:
        token, after = rest.split('"', 1)
        return (before + marker, token), '"' + after
    if "'" in rest:
        token, after = rest.split("'", 1)
        return (before + marker, token), "'" + after
    return None, ""


@dataclass
class DeployPreflightConfig:
    source_root: Path
    candidate_sha: str
    mode: str
    authorized_sha: str | None
    checkpoint_path: Path | None
    manifest_path: Path | None
    runtime_root: Path
    v2_client_byte_deploy: bool
    deploy_verify_phase: str | None
    production_approval_file: Path | None
    staged_artifacts_root: Path | None
    archived_production_template: Path | None
    served_base_url: str | None
    served_html_url: str | None


def validate_production_approval_file(
    path: Path,
    *,
    candidate_sha: str,
    authorized_sha: str | None,
    manifest_path: Path,
    checkpoint_path: Path,
) -> list[str]:
    errors: list[str] = []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return [f"production_approval_invalid_json:{exc}"]
    if not isinstance(doc, dict):
        return ["production_approval_not_object"]
    if str(doc.get("candidate_sha") or "") != candidate_sha:
        errors.append("production_approval_candidate_sha_mismatch")
    if authorized_sha and str(doc.get("authorized_sha") or "") != authorized_sha:
        errors.append("production_approval_authorized_sha_mismatch")
    expected_manifest = sha256_file(manifest_path)
    if str(doc.get("manifest_sha256") or "") != expected_manifest:
        errors.append("production_approval_manifest_sha256_mismatch")
    if str(doc.get("scope") or "") != MODULAR_V2_CLIENT_BYTE_DEPLOY_SCOPE:
        errors.append("production_approval_scope_mismatch")
    if str(doc.get("allowlist_id") or "") != MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST_ID:
        errors.append("production_approval_allowlist_id_mismatch")
    if str(doc.get("classification") or "") != MODULAR_V2_CLIENT_DISARMED_CLASSIFICATION:
        errors.append("production_approval_classification_mismatch")
    expected_checkpoint = sha256_file(checkpoint_path)
    if str(doc.get("checkpoint_sha256") or "") != expected_checkpoint:
        errors.append("production_approval_checkpoint_sha256_mismatch")
    return errors


def verify_manifest_paths_security(rows: list[tuple[str, str, str]]) -> list[str]:
    return []


def manifest_path_set(rows: list[tuple[str, str, str]]) -> set[str]:
    return {r[1] for r in rows}


def verify_manifest_against_runtime(runtime_root: Path, rows: list[tuple[str, str, str]]) -> list[str]:
    mismatches: list[str] = []
    for digest, rel, _raw in rows:
        target = (runtime_root / rel).resolve()
        try:
            target.relative_to(runtime_root.resolve())
        except ValueError:
            mismatches.append(f"path_escape:{rel}")
            continue
        if target.is_symlink():
            mismatches.append(f"symlink:{rel}")
            continue
        if not target.is_file():
            mismatches.append(f"missing:{rel}")
            continue
        actual = sha256_file(target)
        if actual != digest:
            mismatches.append(f"hash:{rel}")
    return mismatches


def resolve_staged_path(staged_root: Path, rel: str) -> Path:
    """Map manifest rel to staged layout (supports deploy_artifacts layout)."""
    direct = staged_root / rel
    if direct.is_file():
        return direct
    if rel == "dashboard/templates/research_charts.html":
        alt = staged_root / "research_charts.html"
        if alt.is_file():
            return alt
    return direct


def verify_staged_artifact_path(path: Path, staged_root: Path) -> bool:
    try:
        path.resolve().relative_to(staged_root.resolve())
    except ValueError:
        return False
    return not path.is_symlink()


def evaluate_disarmed_operational_safety(runtime_root: Path) -> tuple[bool, list[str], dict]:
    """DISARMED chart-only operational gates (fail-closed on incomplete evidence)."""
    blockers: list[str] = []
    detail: dict = {}

    if os.environ.get("HLM_PRIVATE_READ_ENABLED") not in ("1", "true", "TRUE", "yes", "YES"):
        blockers.append("OPERATIONAL_PRIVATE_READ_NOT_ENABLED")
        return False, blockers, detail

    worker_path = runtime_root / "dashboard/research_charts/user_data/hlm_worker/status.json"
    if not worker_path.is_file():
        blockers.append("OPERATIONAL_WORKER_STATUS_MISSING")
        return False, blockers, detail
    try:
        worker = json.loads(worker_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        blockers.append("OPERATIONAL_WORKER_STATUS_UNREADABLE")
        return False, blockers, detail

    ws = worker.get("ws") or {}
    if not worker.get("worker_online"):
        blockers.append("OPERATIONAL_WORKER_OFFLINE")
    if not ws.get("connected"):
        blockers.append("OPERATIONAL_WS_NOT_CONNECTED")
    if not ws.get("authenticated"):
        blockers.append("OPERATIONAL_WS_NOT_AUTHENTICATED")
    auto = worker.get("autonomous_worker") or {}
    if auto.get("observe_only") is not True and os.environ.get("HLM_AUTONOMOUS_OBSERVE_ONLY") not in (
        "1",
        "true",
        "TRUE",
    ):
        blockers.append("OPERATIONAL_AUTONOMOUS_NOT_OBSERVE_ONLY")

    last_fault = worker.get("last_execution_fault")
    detail["last_execution_fault_present"] = bool(last_fault)

    dash_path = runtime_root / "dashboard"
    repo_root = runtime_root
    for p in (repo_root, dash_path):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))

    try:
        from decimal import Decimal

        from research_charts.hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions
        from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
        from research_charts.hlm_live_real_store_v1 import load_real_session

        sym = "DOGEUSDT"
        setup = "hlm-dogeusdt-baee881d-live"
        positions = fetch_positions(sym)
        orders = fetch_open_orders(sym)
        long_s = short_s = Decimal("0")
        if isinstance(positions, dict) and positions.get("ok"):
            for row in positions.get("long") or []:
                long_s += Decimal(str(row.get("size") or row.get("qty") or 0))
            for row in positions.get("short") or []:
                short_s += Decimal(str(row.get("size") or row.get("qty") or 0))
        order_count = len((orders or {}).get("orders") or []) if isinstance(orders, dict) and orders.get("ok") else -1
        if long_s != 0 or short_s != 0:
            blockers.append("OPERATIONAL_EXCHANGE_NOT_FLAT")
        if order_count != 0:
            blockers.append("OPERATIONAL_OPEN_ORDERS_PRESENT")
        if order_count < 0:
            blockers.append("OPERATIONAL_ORDER_READ_FAILED")
        doc = load_real_session(sym, setup)
        if doc and doc.get("real_session_active"):
            blockers.append("OPERATIONAL_REAL_SESSION_ACTIVE")
        if doc and pending_entry_session_active(doc):
            blockers.append("OPERATIONAL_PENDING_ENTRY_ACTIVE")
        detail.update(
            {
                "long_size": str(long_s),
                "short_size": str(short_s),
                "open_orders_count": order_count,
            }
        )
    except Exception as exc:
        blockers.append(f"OPERATIONAL_EXCHANGE_SESSION_CHECK_FAILED:{type(exc).__name__}")

    ok = len(blockers) == 0
    return ok, blockers, detail


def verify_served_runtime(
    *,
    served_base_url: str,
    served_html_url: str | None,
    cache_token: str,
    rows: list[tuple[str, str, str]],
    runtime_root: Path,
) -> list[str]:
    errors: list[str] = []
    base = served_base_url.rstrip("/")
    js_paths = {
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
    }
    digests = {rel: d for d, rel, _ in rows}
    for rel in js_paths:
        if rel not in digests:
            errors.append(f"served_missing_manifest_js:{rel}")
            continue
        url_path = rel[len("dashboard/") :] if rel.startswith("dashboard/") else rel
        url = f"{base}/{url_path}?v={urllib.parse.quote(cache_token)}"
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                body = resp.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            errors.append(f"served_js_fetch_failed:{rel}:{exc}")
            continue
        if sha256_bytes(body) != digests[rel]:
            errors.append(f"served_js_hash_mismatch:{rel}")

    html_url = served_html_url
    if not html_url:
        html_url = f"{base}/"
    try:
        with urllib.request.urlopen(html_url, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as exc:
        errors.append(f"served_html_fetch_failed:{exc}")
        return errors
    if f"research_charts.js?v={cache_token}" not in html and f"research_charts.js?v={cache_token}" not in html.replace(
        "&#61;", "="
    ):
        errors.append("served_html_missing_research_charts_token")
    if f"hlm_hedge_manager_v1.js?v={cache_token}" not in html:
        errors.append("served_html_missing_hedge_manager_token")
    template_path = runtime_root / "dashboard/templates/research_charts.html"
    if template_path.is_file():
        if f"?v={cache_token}" not in template_path.read_text(encoding="utf-8", errors="replace"):
            errors.append("runtime_template_cache_token_missing")
    return errors


def evaluate_deployment(cfg: DeployPreflightConfig) -> dict:
    blockers: list[str] = []
    production_mode = cfg.mode == "production"
    dev = evaluate_development(cfg.source_root)
    if not dev.get("ok"):
        blockers.extend(dev.get("blockers") or [])

    candidate_sha = cfg.candidate_sha
    if git_identity(cfg.source_root)["head"] != candidate_sha:
        verify = _run_git(cfg.source_root, "cat-file", "-e", f"{candidate_sha}^{{commit}}")
        if verify.returncode != 0:
            blockers.append("CANDIDATE_SHA_UNKNOWN")

    integration_ok, integration_detail = candidate_on_canonical_lineage(cfg.source_root, candidate_sha)
    v2_lineage_ok, v2_lineage_detail = candidate_on_modular_v2_deploy_lineage(cfg.source_root, candidate_sha)

    rows: list[tuple[str, str, str]] = []
    manifest_errors: list[str] = []
    path_set: set[str] = set()
    if cfg.manifest_path is not None:
        if not cfg.manifest_path.is_file():
            blockers.append("RUNTIME_MANIFEST_MISSING")
        else:
            rows, manifest_errors = parse_manifest(cfg.manifest_path)
            blockers.extend(manifest_errors)
            path_set = manifest_path_set(rows)

    v2_manifest = (
        cfg.v2_client_byte_deploy
        and path_set
        and path_set <= MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST
        and path_set == MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST
    )

    if cfg.v2_client_byte_deploy:
        if not v2_manifest:
            blockers.append("V2_CLIENT_DEPLOY_MANIFEST_SCOPE_VIOLATION")
        if cfg.deploy_verify_phase not in ("pre", "post"):
            blockers.append("V2_CLIENT_DEPLOY_VERIFY_PHASE_REQUIRED")
        if production_mode and cfg.production_approval_file is None:
            blockers.append("PRODUCTION_APPROVAL_MISSING")
        if production_mode and cfg.checkpoint_path is None:
            blockers.append("DEPLOY_CHECKPOINT_NOT_PROVIDED")
    else:
        if not integration_ok:
            blockers.append("CANDIDATE_NOT_ON_CANONICAL_INTEGRATION_LINEAGE")

    if production_mode:
        if not cfg.authorized_sha:
            blockers.append("DEPLOY_AUTHORIZED_SHA_MISSING")
        if cfg.checkpoint_path is None:
            blockers.append("DEPLOY_CHECKPOINT_NOT_PROVIDED")
        if cfg.manifest_path is None:
            blockers.append("RUNTIME_MANIFEST_NOT_PROVIDED")
    if cfg.authorized_sha and candidate_sha != cfg.authorized_sha:
        blockers.append("CANDIDATE_SHA_NOT_AUTHORIZED")

    checkpoint_detail: dict | None = None
    checkpoint_kv: dict[str, str] = {}
    if cfg.checkpoint_path is not None:
        if not cfg.checkpoint_path.is_file():
            blockers.append("DEPLOY_CHECKPOINT_MISSING")
        else:
            text = cfg.checkpoint_path.read_text(encoding="utf-8", errors="replace")
            checkpoint_kv = parse_checkpoint_kv(cfg.checkpoint_path)
            short = candidate_sha[:8]
            mentions = candidate_sha in text or (short and short in text)
            if not mentions and cfg.authorized_sha and cfg.authorized_sha in text:
                mentions = True
            checkpoint_detail = {"path": str(cfg.checkpoint_path), "mentions_candidate": mentions}
            if not mentions:
                blockers.append("DEPLOY_CHECKPOINT_DOES_NOT_REFERENCE_CANDIDATE")

    if (
        cfg.v2_client_byte_deploy
        and v2_manifest
        and v2_lineage_ok
        and not integration_ok
    ):
        pass
    elif cfg.v2_client_byte_deploy and v2_manifest and not v2_lineage_ok:
        blockers.append("CANDIDATE_NOT_ON_MODULAR_V2_DEPLOY_LINEAGE")
    elif not cfg.v2_client_byte_deploy and not integration_ok:
        pass

    if cfg.v2_client_byte_deploy and v2_manifest and v2_lineage_ok:
        for b in list(blockers):
            if b == "CANDIDATE_NOT_ON_CANONICAL_INTEGRATION_LINEAGE":
                blockers.remove(b)

    manifest_detail: dict | None = None

    if (
        production_mode
        and cfg.production_approval_file
        and cfg.checkpoint_path
        and cfg.checkpoint_path.is_file()
        and cfg.manifest_path
        and cfg.manifest_path.is_file()
    ):
        blockers.extend(
            validate_production_approval_file(
                cfg.production_approval_file,
                candidate_sha=candidate_sha,
                authorized_sha=cfg.authorized_sha,
                manifest_path=cfg.manifest_path,
                checkpoint_path=cfg.checkpoint_path,
            )
        )

    if cfg.v2_client_byte_deploy and cfg.deploy_verify_phase == "pre" and rows and not manifest_errors:
        cache_token = checkpoint_kv.get("deploy_cache_token", "")
        recorded_prod_tpl = checkpoint_kv.get("predeploy_production_template_sha256", "")
        staged_root = cfg.staged_artifacts_root
        if staged_root is None and cfg.checkpoint_path:
            staged_root = cfg.checkpoint_path.parent / "deploy_artifacts"
        if staged_root is None or not staged_root.is_dir():
            blockers.append("STAGED_ARTIFACTS_ROOT_MISSING")
        else:
            runtime_tpl = cfg.runtime_root / "dashboard/templates/research_charts.html"
            if not runtime_tpl.is_file():
                blockers.append("PREDEPLOY_PRODUCTION_TEMPLATE_MISSING")
            elif recorded_prod_tpl and sha256_file(runtime_tpl) != recorded_prod_tpl:
                blockers.append("PREDEPLOY_PRODUCTION_TEMPLATE_DRIFT")

            for digest, rel, _ in rows:
                if rel.endswith(".js"):
                    git_bytes = git_object_bytes(cfg.source_root, candidate_sha, rel)
                    if git_bytes is None:
                        blockers.append(f"CANDIDATE_GIT_OBJECT_MISSING:{rel}")
                        continue
                    if sha256_bytes(git_bytes) != digest:
                        blockers.append(f"CANDIDATE_MANIFEST_INCONSISTENT:{rel}")
                    staged = resolve_staged_path(staged_root, rel)
                    if not verify_staged_artifact_path(staged, staged_root) or not staged.is_file():
                        blockers.append(f"STAGED_ARTIFACT_MISSING:{rel}")
                        continue
                    if sha256_file(staged) != digest:
                        blockers.append(f"STAGED_MANIFEST_INCONSISTENT:{rel}")
                    if sha256_file(staged) != sha256_bytes(git_bytes):
                        blockers.append(f"STAGED_CANDIDATE_GIT_MISMATCH:{rel}")

            html_rel = "dashboard/templates/research_charts.html"
            html_row = next((r for r in rows if r[1] == html_rel), None)
            if html_row and runtime_tpl.is_file():
                staged_html = resolve_staged_path(staged_root, html_rel)
                if staged_html.is_file():
                    prod_bytes = runtime_tpl.read_bytes()
                    staged_bytes = staged_html.read_bytes()
                    if sha256_file(staged_html) != html_row[0]:
                        blockers.append("STAGED_HTML_MANIFEST_INCONSISTENT")
                    if cache_token:
                        tpl_errs = verify_v2_client_template_cache_substitutions(
                            prod_bytes, staged_bytes, expected_token=cache_token
                        )
                        for e in tpl_errs:
                            blockers.append(f"V2_CLIENT_TEMPLATE_CACHE_CHANGE_INVALID:{e}")

        op_ok, op_blockers, _op_detail = evaluate_disarmed_operational_safety(cfg.runtime_root)
        if not op_ok:
            blockers.extend(op_blockers)

    if not cfg.v2_client_byte_deploy and rows and cfg.manifest_path and cfg.manifest_path.is_file():
        mismatches = verify_manifest_against_runtime(cfg.runtime_root, rows)
        manifest_detail = {
            "path": str(cfg.manifest_path),
            "files_checked": len(rows),
            "mismatches": mismatches[:30],
        }
        if mismatches:
            blockers.append("RUNTIME_MANIFEST_INCONSISTENT")

    if cfg.v2_client_byte_deploy and cfg.deploy_verify_phase == "post" and rows and not manifest_errors:
        mismatches = verify_manifest_against_runtime(cfg.runtime_root, rows)
        manifest_detail = {
            "path": str(cfg.manifest_path),
            "files_checked": len(rows),
            "mismatches": mismatches[:30],
            "phase": "post",
        }
        if mismatches:
            blockers.append("RUNTIME_MANIFEST_INCONSISTENT")

        archive = cfg.archived_production_template
        if archive is None and cfg.checkpoint_path:
            archive = cfg.checkpoint_path.parent / "deploy_artifacts" / "predeploy_production_template.html"
        recorded = checkpoint_kv.get("predeploy_production_template_sha256", "")
        if archive is None or not archive.is_file():
            blockers.append("ARCHIVED_PRODUCTION_TEMPLATE_MISSING")
        elif recorded and sha256_file(archive) != recorded:
            blockers.append("ARCHIVED_PRODUCTION_TEMPLATE_HASH_MISMATCH")
        else:
            runtime_tpl = cfg.runtime_root / "dashboard/templates/research_charts.html"
            if archive.is_file() and runtime_tpl.is_file():
                cache_token = checkpoint_kv.get("deploy_cache_token", "")
                tpl_errs = verify_v2_client_template_cache_substitutions(
                    archive.read_bytes(), runtime_tpl.read_bytes(), expected_token=cache_token
                )
                for e in tpl_errs:
                    blockers.append(f"POST_TEMPLATE_PROVENANCE_INVALID:{e}")

        if not cfg.served_base_url:
            blockers.append("SERVED_RUNTIME_VERIFICATION_URL_MISSING")
        else:
            cache_token = checkpoint_kv.get("deploy_cache_token", "")
            served_errs = verify_served_runtime(
                served_base_url=cfg.served_base_url,
                served_html_url=cfg.served_html_url,
                cache_token=cache_token,
                rows=rows,
                runtime_root=cfg.runtime_root,
            )
            for e in served_errs:
                blockers.append(f"SERVED_RUNTIME_VERIFY_FAILED:{e}")

    return {
        "ok": not blockers,
        "blockers": blockers,
        "mode": cfg.mode,
        "development": dev,
        "candidate_sha": candidate_sha,
        "authorized_sha": cfg.authorized_sha,
        "lineage": {
            "integration": integration_detail,
            "v2_deploy": v2_lineage_detail,
            "v2_client_byte_deploy": cfg.v2_client_byte_deploy,
        },
        "checkpoint": checkpoint_detail,
        "manifest": manifest_detail,
        "source_root": str(cfg.source_root),
        "deploy_verify_phase": cfg.deploy_verify_phase,
        "production_runtime_root_note": (
            "Production runtime Git HEAD is not required to equal candidate SHA (byte-deploy architecture)."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=MODULAR_V2_WORKTREE)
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
    parser.add_argument(
        "--v2-client-byte-deploy",
        action="store_true",
        help="Enable narrowly scoped V2 client byte-deploy policy branch",
    )
    parser.add_argument(
        "--deploy-verify-phase",
        choices=("pre", "post"),
        default=None,
        help="Required with --v2-client-byte-deploy (run pre before copy, post after)",
    )
    parser.add_argument("--production-approval-file", type=Path, default=None)
    parser.add_argument("--staged-artifacts-root", type=Path, default=None)
    parser.add_argument("--archived-production-template", type=Path, default=None)
    parser.add_argument(
        "--served-base-url",
        default=None,
        help="Base URL for served JS verification (required for V2 post phase)",
    )
    parser.add_argument("--served-html-url", default=None, help="Optional HTML URL for rendered script token check")
    args = parser.parse_args(argv)

    try:
        source_root = resolved_repo_root(args.source_root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    cfg = DeployPreflightConfig(
        source_root=source_root,
        candidate_sha=args.candidate_sha.strip(),
        mode=args.mode,
        authorized_sha=(args.authorized_sha or "").strip() or None,
        checkpoint_path=args.checkpoint,
        manifest_path=args.manifest_sha256,
        runtime_root=args.runtime_root.resolve(),
        v2_client_byte_deploy=bool(args.v2_client_byte_deploy),
        deploy_verify_phase=args.deploy_verify_phase,
        production_approval_file=args.production_approval_file,
        staged_artifacts_root=args.staged_artifacts_root,
        archived_production_template=args.archived_production_template,
        served_base_url=args.served_base_url,
        served_html_url=args.served_html_url,
    )
    result = evaluate_deployment(cfg)
    print(format_report(result["development"]))
    print(f"  deploy mode: {result['mode']}")
    print(f"  deploy candidate: {result['candidate_sha']}")
    if result.get("authorized_sha"):
        print(f"  authorized SHA: {result['authorized_sha']}")
    if cfg.v2_client_byte_deploy:
        print(f"  v2_client_byte_deploy: true")
        print(f"  deploy_verify_phase: {cfg.deploy_verify_phase}")
    if result["ok"]:
        print("  deploy preflight: PASS")
    else:
        print("  deploy preflight: BLOCKED")
        for b in result["blockers"]:
            print(f"  deploy blocker: {b}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())