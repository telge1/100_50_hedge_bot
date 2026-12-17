"""V2 client byte-deploy authority preflight tests (isolated fixtures; no production writes)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_TOOLS = _REPO / "hedge_line_manager_v1" / "tools"
_V2_WT = Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev")
_CANONICAL_WT = Path("/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev")
_CK = _REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_PREVIEW_MUTATION_LIFECYCLE_CORRECTION_20261217"
_DEPLOY_PY = _TOOLS / "hlm_canonical_deployment_preflight_v1.py"

sys.path.insert(0, str(_TOOLS))
import hlm_canonical_deployment_preflight_v1 as deploy_guard  # noqa: E402
import hlm_canonical_development_preflight_v1 as dev_guard  # noqa: E402
import hlm_deploy_flat_preflight_snapshot_v1 as flat_snap  # noqa: E402

EDD9 = "edd9c8ec9d749d00b387d7a84019323d49aaf60e"
TOKEN = "hlm-v2-preview-mutation-correction-20261217"


def _run_deploy(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_DEPLOY_PY), *argv],
        capture_output=True,
        text=True,
        cwd=str(_TOOLS),
    )


def _patch_disarmed_operational_boundaries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Fixture runtime + boundary mocks for real operational safety (no whole-function mock)."""
    runtime = tmp_path / "runtime"
    worker = runtime / "dashboard/research_charts/user_data/hlm_worker/status.json"
    worker.parent.mkdir(parents=True, exist_ok=True)
    worker.write_text(
        json.dumps(
            {
                "worker_online": True,
                "ws": {"connected": True, "authenticated": True},
                "autonomous_worker": {"observe_only": True},
                "last_execution_fault": "sticky-test-fault",
                "active_sessions": 0,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setattr(
        flat_snap,
        "read_dashboard_service_mainpid_environ",
        lambda: (
            4242,
            {"HLM_LIVE_REAL_WRITES": "0", "HLM_LIVE_USER_REAL_ARMED": "0"},
            [],
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_setup_registry_v1.registry_snapshot",
        lambda: {"symbol_setups": {"DOGEUSDT": "hlm-dogeusdt-baee881d-live"}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda **_: iter([]),
    )
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.count_owned_sessions",
        lambda **_: {"active_sessions": 0, "pending_sessions": 0},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": True, "orders": []},
    )
    return runtime


def _make_approval(tmp_path: Path, manifest: Path, checkpoint: Path, candidate: str = EDD9) -> Path:
    doc = {
        "candidate_sha": candidate,
        "authorized_sha": candidate,
        "manifest_sha256": deploy_guard.sha256_file(manifest),
        "checkpoint_sha256": deploy_guard.sha256_file(checkpoint),
        "scope": dev_guard.MODULAR_V2_CLIENT_BYTE_DEPLOY_SCOPE,
        "allowlist_id": dev_guard.MODULAR_V2_CLIENT_BYTE_DEPLOY_ALLOWLIST_ID,
        "classification": dev_guard.MODULAR_V2_CLIENT_DISARMED_CLASSIFICATION,
    }
    p = tmp_path / "production_approval.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def test_template_validator_accepts_two_line_cache_substitution():
    prod = (
        b'    <script src="{{ dp }}/static/js/research/research_charts.js?v=old-a"></script>\n'
        b'    <script src="{{ dp }}/static/js/research/hlm_hedge_manager_v1.js?v=old-b"></script>\n'
    )
    staged = (
        f'    <script src="{{{{ dp }}}}/static/js/research/research_charts.js?v={TOKEN}"></script>\n'.encode()
        + f'    <script src="{{{{ dp }}}}/static/js/research/hlm_hedge_manager_v1.js?v={TOKEN}"></script>\n'.encode()
    )
    errs = deploy_guard.verify_v2_client_template_cache_substitutions(prod, staged, expected_token=TOKEN)
    assert errs == []


def test_template_validator_rejects_extra_line_change():
    prod_lines = ["a", 'x src="static/js/research/research_charts.js?v=1"', "c"]
    staged_lines = ["b", 'x src="static/js/research/research_charts.js?v=2"', "c"]
    errs = deploy_guard.verify_v2_client_template_cache_substitutions(
        "\n".join(prod_lines).encode(),
        "\n".join(staged_lines).encode(),
        expected_token=TOKEN,
    )
    assert errs


@pytest.mark.skipif(not _V2_WT.is_dir(), reason="V2 worktree missing")
def test_v2_client_pre_pass_edd9c8ec(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    prod_tpl = runtime / "dashboard/templates/research_charts.html"
    prod_tpl.parent.mkdir(parents=True, exist_ok=True)
    prod_tpl.write_bytes((_CK / "deploy_artifacts/predeploy_production_template.html").read_bytes())
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=EDD9,
        mode="production",
        authorized_sha=EDD9,
        checkpoint_path=checkpoint,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=False,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=_CK / "deploy_artifacts",
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert result["ok"] is True, result["blockers"]


@pytest.mark.skipif(not _V2_WT.is_dir(), reason="V2 worktree missing")
def test_v2_client_missing_approval_blocked(tmp_path: Path):
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    proc = _run_deploy(
        [
            "--mode",
            "production",
            "--source-root",
            str(_V2_WT),
            "--candidate-sha",
            EDD9,
            "--authorized-sha",
            EDD9,
            "--checkpoint",
            str(checkpoint),
            "--manifest-sha256",
            str(manifest),
            "--v2-client-byte-deploy",
            "--deploy-verify-phase",
            "pre",
            "--runtime-root",
            str(tmp_path),
        ]
    )
    assert proc.returncode == 1
    assert "PRODUCTION_APPROVAL_MISSING" in proc.stdout


@pytest.mark.skipif(not _V2_WT.is_dir(), reason="V2 worktree missing")
def test_v2_wrong_candidate_lineage_blocked(tmp_path: Path):
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint, candidate="4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6")
    proc = _run_deploy(
        [
            "--mode",
            "production",
            "--source-root",
            str(_V2_WT),
            "--candidate-sha",
            "4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6",
            "--authorized-sha",
            "4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6",
            "--checkpoint",
            str(checkpoint),
            "--manifest-sha256",
            str(manifest),
            "--v2-client-byte-deploy",
            "--deploy-verify-phase",
            "pre",
            "--production-approval-file",
            str(approval),
        ]
    )
    assert proc.returncode == 1
    assert "CANDIDATE_NOT_ON_MODULAR_V2_DEPLOY_LINEAGE" in proc.stdout or "CANDIDATE_SHA_UNKNOWN" in proc.stdout


@pytest.mark.skipif(not _CANONICAL_WT.is_dir(), reason="canonical worktree missing")
def test_integration_deploy_semantics_unchanged_runtime_manifest(tmp_path: Path):
    head = subprocess.run(
        ["git", "-C", str(_CANONICAL_WT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    manifest = tmp_path / "deploy_runtime.sha256"
    manifest.write_text("ff" * 32 + "  dashboard/research_charts/hlm_live_service_v1.py\n", encoding="utf-8")
    proc = _run_deploy(
        [
            "--source-root",
            str(_CANONICAL_WT),
            "--candidate-sha",
            head,
            "--manifest-sha256",
            str(manifest),
            "--runtime-root",
            str(_V2_WT),
        ]
    )
    assert proc.returncode == 1
    assert "RUNTIME_MANIFEST_INCONSISTENT" in proc.stdout


def test_deploy_override_cannot_pass_blocked_deployment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HLM_CANONICAL_DEVELOPMENT_OVERRIDE", "1")
    monkeypatch.setenv("HLM_CANONICAL_OVERRIDE_REASON", "test_must_not_pass_deploy")
    proc = _run_deploy(
        [
            "--source-root",
            str(_V2_WT),
            "--candidate-sha",
            EDD9,
            "--v2-client-byte-deploy",
            "--deploy-verify-phase",
            "pre",
        ]
    )
    assert proc.returncode == 1
    assert "deploy preflight: BLOCKED" in proc.stdout


def test_post_served_and_runtime_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    runtime = tmp_path / "runtime"
    staged = _CK / "deploy_artifacts"
    for rel in [
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
        "dashboard/templates/research_charts.html",
    ]:
        src = staged / rel if (staged / rel).is_file() else staged / "research_charts.html"
        dest = runtime / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
    archive = staged / "predeploy_production_template.html"
    tpl_runtime = runtime / "dashboard/templates/research_charts.html"
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint)
    serve_root = runtime / "dashboard"
    handler = partial(SimpleHTTPRequestHandler, directory=str(serve_root))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        html_page = tmp_path / "page.html"
        html_page.write_text(tpl_runtime.read_text(encoding="utf-8"), encoding="utf-8")
        html_srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path)))
        html_port = html_srv.server_address[1]
        threading.Thread(target=html_srv.serve_forever, daemon=True).start()
        proc = _run_deploy(
            [
                "--mode",
                "production",
                "--source-root",
                str(_V2_WT),
                "--candidate-sha",
                EDD9,
                "--authorized-sha",
                EDD9,
                "--checkpoint",
                str(checkpoint),
                "--manifest-sha256",
                str(manifest),
                "--v2-client-byte-deploy",
                "--deploy-verify-phase",
                "post",
                "--production-approval-file",
                str(approval),
                "--runtime-root",
                str(runtime),
                "--archived-production-template",
                str(archive),
                "--served-base-url",
                f"http://127.0.0.1:{port}",
                "--served-html-url",
                f"http://127.0.0.1:{html_port}/page.html",
            ]
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
    finally:
        httpd.shutdown()


def test_staged_js_tamper_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    prod_tpl = runtime / "dashboard/templates/research_charts.html"
    prod_tpl.parent.mkdir(parents=True, exist_ok=True)
    prod_tpl.write_bytes((_CK / "deploy_artifacts/predeploy_production_template.html").read_bytes())
    staging = tmp_path / "staged"
    src_root = _CK / "deploy_artifacts"
    for rel in [
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
    ]:
        d = staging / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes((src_root / rel).read_bytes())
    html = staging / "dashboard/templates/research_charts.html"
    html.parent.mkdir(parents=True, exist_ok=True)
    html.write_bytes((src_root / "research_charts.html").read_bytes())
    bad = staging / "dashboard/static/js/research/research_charts.js"
    bad.write_bytes(bad.read_bytes() + b"x")
    html = staging / "dashboard/templates/research_charts.html"
    html.parent.mkdir(parents=True, exist_ok=True)
    html.write_bytes((_CK / "deploy_artifacts/research_charts.html").read_bytes())
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=EDD9,
        mode="production",
        authorized_sha=EDD9,
        checkpoint_path=checkpoint,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=False,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=staging,
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert result["ok"] is False
    blockers = result["blockers"]
    assert any("STAGED_MANIFEST_INCONSISTENT" in b or "STAGED_CANDIDATE_GIT_MISMATCH" in b for b in blockers)


def test_missing_staged_html_blocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    prod_tpl = runtime / "dashboard/templates/research_charts.html"
    prod_tpl.parent.mkdir(parents=True, exist_ok=True)
    prod_tpl.write_bytes((_CK / "deploy_artifacts/predeploy_production_template.html").read_bytes())
    staging = tmp_path / "staged"
    for rel in [
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
    ]:
        src = _CK / "deploy_artifacts" / rel
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=EDD9,
        mode="production",
        authorized_sha=EDD9,
        checkpoint_path=checkpoint,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=False,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=staging,
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert result["ok"] is False
    assert any("STAGED_ARTIFACT_MISSING" in b and "research_charts.html" in b for b in result["blockers"])


def test_missing_checkpoint_cache_token_blocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    ck = tmp_path / "CHECKPOINT.md"
    ck.write_text("deploy_candidate_sha: edd9c8ec\n", encoding="utf-8")
    manifest = _CK / "deploy_runtime.sha256"
    approval = _make_approval(tmp_path, manifest, ck)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=EDD9,
        mode="production",
        authorized_sha=EDD9,
        checkpoint_path=ck,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=False,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=_CK / "deploy_artifacts",
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert "CHECKPOINT_DEPLOY_CACHE_TOKEN_MISSING" in result["blockers"]


def test_staged_html_symlink_escape_blocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    prod_tpl = runtime / "dashboard/templates/research_charts.html"
    prod_tpl.parent.mkdir(parents=True, exist_ok=True)
    prod_tpl.write_bytes((_CK / "deploy_artifacts/predeploy_production_template.html").read_bytes())
    staging = tmp_path / "staged"
    outside = tmp_path / "outside.html"
    outside.write_bytes((_CK / "deploy_artifacts/research_charts.html").read_bytes())
    rel_dir = staging / "dashboard/templates"
    rel_dir.mkdir(parents=True, exist_ok=True)
    (rel_dir / "research_charts.html").symlink_to(outside)
    for rel in [
        "dashboard/static/js/research/research_charts.js",
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
    ]:
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((_CK / "deploy_artifacts" / rel).read_bytes())
    manifest = _CK / "deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_approval(tmp_path, manifest, checkpoint)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=EDD9,
        mode="production",
        authorized_sha=EDD9,
        checkpoint_path=checkpoint,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=False,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=staging,
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert result["ok"] is False
    assert any("STAGED_ARTIFACT_MISSING" in b for b in result["blockers"])


def test_edd9c8ec_candidate_js_bytes_unchanged():
    for rel in [
        "dashboard/static/js/research/hlm_hedge_manager_v1.js",
        "dashboard/static/js/research/research_charts.js",
    ]:
        proc = subprocess.run(
            ["git", "-C", str(_V2_WT), "diff", "edd9c8ec", "--", rel],
            capture_output=True,
            text=True,
        )
        assert proc.stdout.strip() == "", f"candidate artifact modified since edd9c8ec: {rel}"