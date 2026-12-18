"""Authorized P1 RESET perf byte fingerprints (delta from Dec 15 chart baseline)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

# Pre-P1 Dec 15 restore reference (do not delete — audit trail in CHECKPOINT.md)
_DEC15_JS_REFERENCE = {
    "research_charts.js": "3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1",
    "hlm_hedge_manager_v1.js": "2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b",
}

# HTML template SHA: authority =
# hedge_line_manager_v1/reports/recovery_checkpoints/
# HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217/
# manifests/deploy_runtime_golden_six.sha256 (personally verified GOLDEN bytes).
_GOLDEN_HTML_SHA256 = (
    "72ef70cc863fe6b77a5634f34d003e4ea9fdfe1dbb9cff0793e4ab4da5d6950f"
)
_GOLDEN_HLM_SCRIPT_CACHE_TOKEN = "hlm-v2-read-mutation-presentation-ownership-20261217"

_P1_AUTHORIZED = {
    REPO / "dashboard/static/js/research/research_charts.js": (
        "42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94"
    ),
    REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js": (
        "9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44"
    ),
    REPO / "dashboard/static/js/research/hlm_safe_reset_client_v1.js": (
        "a9a7ec498f8c43bb32002fe1e6dca39ca7709f262fe4246b8778e1735766cfb8"
    ),
    REPO / "dashboard/templates/research_charts.html": _GOLDEN_HTML_SHA256,
    REPO / "dashboard/research_charts/hlm_safe_reset_setup_v1.py": (
        "c57dca11593be17c63f96715b6ba4f3587d931b16500ab45e9fde64b42e07fff"
    ),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_p1_dec15_js_reference_preserved_in_checkpoint_doc():
    """Sanity: P1 changed JS away from Dec 15 hashes (authorized delta)."""
    for name, ref in _DEC15_JS_REFERENCE.items():
        path = REPO / "dashboard/static/js/research" / name
        actual = _sha256(path)
        assert actual != ref, f"{name} unexpectedly still Dec15 hash — update authorized P1 expected"


@pytest.mark.parametrize(
    "path,expected",
    list(_P1_AUTHORIZED.items()),
    ids=[p.name for p in _P1_AUTHORIZED],
)
def test_p1_reset_perf_authorized_fingerprint(path: Path, expected: str):
    assert path.is_file(), f"missing {path}"
    assert _sha256(path) == expected


def test_p1_reset_correction_drops_unsafe_deferred_reload_export():
    rc = (REPO / "dashboard/static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert "__researchScheduleDeferredReloadVisible" not in rc
    assert "__researchRefreshOverlaysForSymbol" in rc
    client = (REPO / "dashboard/static/js/research/hlm_safe_reset_client_v1.js").read_text(
        encoding="utf-8"
    )
    assert "body.ok !== true" in client
    assert "scheduleDeferredReload" not in client
    html = (REPO / "dashboard/templates/research_charts.html").read_text(encoding="utf-8")
    token = _GOLDEN_HLM_SCRIPT_CACHE_TOKEN
    assert f"research_charts.js?v={token}" in html
    assert f"hlm_hedge_manager_v1.js?v={token}" in html