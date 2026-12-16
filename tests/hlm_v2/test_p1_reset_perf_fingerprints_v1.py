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

_P1_AUTHORIZED = {
    REPO / "dashboard/static/js/research/research_charts.js": (
        "1b89237142d419d35f24bc3724823720baec8ad9030e9af82a895ed0b1a03f09"
    ),
    REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js": (
        "ddbe49a4d310bbc80771be476da7ab86485b597efe0bf5f2806e44d3348f183b"
    ),
    REPO / "dashboard/static/js/research/hlm_safe_reset_client_v1.js": (
        "a9a7ec498f8c43bb32002fe1e6dca39ca7709f262fe4246b8778e1735766cfb8"
    ),
    REPO / "dashboard/templates/research_charts.html": (
        "9050db28f2971fd88ea16b3374ce7481ca43239bfc02fa7d92a5b920b59d38a5"
    ),
    REPO / "dashboard/research_charts/hlm_safe_reset_setup_v1.py": (
        "39865ad6576db41c9a7ac9fedd3bbae87903c615cd244b74991a95d5984734a1"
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
    assert "research_charts.js?v=hlm-v2-p1-reset-correction-20261216" in html