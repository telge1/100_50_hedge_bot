"""V2 mixed (six-path) byte-deploy authority preflight tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_TOOLS = _REPO / "hedge_line_manager_v1" / "tools"
_V2_WT = Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev")
_PROD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
_CK = _REPO / (
    "hedge_line_manager_v1/reports/recovery_checkpoints/"
    "HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL"
)
_DEPLOY_PY = _TOOLS / "hlm_canonical_deployment_preflight_v1.py"

sys.path.insert(0, str(_TOOLS))
import hlm_canonical_deployment_preflight_v1 as deploy_guard  # noqa: E402
import hlm_canonical_development_preflight_v1 as dev_guard  # noqa: E402

from test_hlm_v2_client_byte_deploy_preflight_v1 import (  # noqa: E402
    _patch_disarmed_operational_boundaries,
)

B935 = dev_guard.MODULAR_V2_MIXED_BYTE_DEPLOY_AUTHORIZED_CANDIDATE_SHA
TOKEN = "hlm-v2-read-mutation-presentation-ownership-20261217"


def _make_mixed_approval(tmp_path: Path, manifest: Path, checkpoint: Path) -> Path:
    doc = {
        "candidate_sha": B935,
        "authorized_sha": B935,
        "manifest_sha256": deploy_guard.sha256_file(manifest),
        "checkpoint_sha256": deploy_guard.sha256_file(checkpoint),
        "scope": dev_guard.MODULAR_V2_MIXED_BYTE_DEPLOY_SCOPE,
        "allowlist_id": dev_guard.MODULAR_V2_MIXED_BYTE_DEPLOY_ALLOWLIST_ID,
        "classification": dev_guard.MODULAR_V2_CLIENT_DISARMED_CLASSIFICATION,
    }
    p = tmp_path / "production_approval.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


@pytest.mark.skipif(not _V2_WT.is_dir(), reason="V2 worktree missing")
@pytest.mark.skipif(not _PROD.is_dir(), reason="production runtime missing")
def test_v2_mixed_pre_pass_b935c510(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    runtime = _patch_disarmed_operational_boundaries(monkeypatch, tmp_path)
    prod_tpl = runtime / "dashboard/templates/research_charts.html"
    prod_tpl.parent.mkdir(parents=True, exist_ok=True)
    prod_tpl.write_bytes((_CK / "deploy_artifacts/predeploy_production_template.html").read_bytes())
    manifest = _CK / "deploy_artifacts/deploy_runtime.sha256"
    checkpoint = _CK / "CHECKPOINT.md"
    approval = _make_mixed_approval(tmp_path, manifest, checkpoint)
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=B935,
        mode="production",
        authorized_sha=B935,
        checkpoint_path=checkpoint,
        manifest_path=manifest,
        runtime_root=runtime,
        v2_client_byte_deploy=False,
        v2_mixed_byte_deploy=True,
        deploy_verify_phase="pre",
        production_approval_file=approval,
        staged_artifacts_root=_CK / "deploy_artifacts",
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert result["ok"] is True, result["blockers"]


def test_v2_mixed_five_path_manifest_blocked(tmp_path: Path):
    manifest_text = (_CK / "deploy_artifacts/deploy_runtime.sha256").read_text(encoding="utf-8")
    lines = [ln for ln in manifest_text.splitlines() if "hlm_live_setup_reset_state" not in ln]
    bad_manifest = tmp_path / "five_paths.sha256"
    bad_manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(_DEPLOY_PY),
            "--mode",
            "inspect",
            "--source-root",
            str(_V2_WT),
            "--candidate-sha",
            B935,
            "--manifest-sha256",
            str(bad_manifest),
            "--v2-mixed-byte-deploy",
            "--deploy-verify-phase",
            "pre",
        ],
        capture_output=True,
        text=True,
        cwd=str(_TOOLS),
    )
    assert proc.returncode == 1
    assert "V2_MIXED_DEPLOY_MANIFEST_SCOPE_VIOLATION" in proc.stdout


def test_v2_mixed_and_client_flags_mutually_exclusive():
    cfg = deploy_guard.DeployPreflightConfig(
        source_root=_V2_WT,
        candidate_sha=B935,
        mode="inspect",
        authorized_sha=None,
        checkpoint_path=None,
        manifest_path=None,
        runtime_root=_PROD if _PROD.is_dir() else _V2_WT,
        v2_client_byte_deploy=True,
        v2_mixed_byte_deploy=True,
        deploy_verify_phase="pre",
        production_approval_file=None,
        staged_artifacts_root=None,
        archived_production_template=None,
        served_base_url=None,
        served_html_url=None,
    )
    result = deploy_guard.evaluate_deployment(cfg)
    assert "V2_BYTE_DEPLOY_FLAGS_MUTUALLY_EXCLUSIVE" in result["blockers"]


def test_mixed_runtime_python_import_smoke():
    staged = _CK / "deploy_artifacts"
    if not staged.is_dir() or not _PROD.is_dir():
        pytest.skip("staged artifacts or production runtime missing")
    import shutil
    import tempfile

    py_rels = sorted(r for r in dev_guard.MODULAR_V2_MIXED_BYTE_DEPLOY_ALLOWLIST if r.endswith(".py"))
    errs = deploy_guard.verify_mixed_runtime_python_import_smoke(
        runtime_root=_PROD,
        staged_root=staged,
        py_relpaths=py_rels,
    )
    assert errs == [], errs
    with tempfile.TemporaryDirectory(prefix="hlm-mixed-compose-") as tmp:
        runtime = Path(tmp)
        charts = runtime / "dashboard/research_charts"
        charts.mkdir(parents=True)
        for name in _PROD.glob("dashboard/research_charts/*.py"):
            shutil.copy2(name, charts / name.name)
        for rel in py_rels:
            src = staged / rel
            shutil.copy2(src, charts / Path(rel).name)
        code = """
from research_charts.hlm_live_setup_reset_state_v1 import stamp_setup_reset_epoch_on_preview
from research_charts.hlm_live_preview_sync_v1 import sync_preview_strategy_limit_from_prepared_bundle
import inspect
assert callable(stamp_setup_reset_epoch_on_preview)
assert "bump_revision" in inspect.signature(sync_preview_strategy_limit_from_prepared_bundle).parameters
"""
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(runtime / "dashboard"),
            env={
                **dict(os.environ),
                "PYTHONPATH": os.pathsep.join(
                    [
                        str(runtime / "dashboard"),
                        str(_PROD / "dashboard"),
                        str(_PROD / "src"),
                    ]
                ),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout


def test_mixed_checkpoint_requires_restart_flag(tmp_path: Path):
    ck = tmp_path / "CHECKPOINT.md"
    ck.write_text(
        f"deploy_candidate_sha_full: {B935}\n"
        f"deploy_cache_token: {TOKEN}\n"
        "predeploy_production_template_sha256: cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a\n",
        encoding="utf-8",
    )
    kv = deploy_guard.parse_checkpoint_kv(ck)
    blockers = deploy_guard._v2_checkpoint_provenance_blockers(kv, mixed_deploy=True)
    assert "CHECKPOINT_MIXED_DEPLOY_RESTART_REQUIREMENT_MISSING" in blockers