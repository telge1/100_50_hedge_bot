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
        "87ddcb030fab1328ed1b233ccb95fcc9f3b6eef0c34e6b4e82dbc9bfb43e04d9"
    ),
    REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js": (
        "3f40661cf81ea5e6bb70e651e091190500ed6296d58d85c3bb67a9018f17d69f"
    ),
    REPO / "dashboard/static/js/research/hlm_safe_reset_client_v1.js": (
        "d62064cde2dca262a89f9b26784f4eca323a18d7d1d9fde4e421d2b24a9c071e"
    ),
    REPO / "dashboard/templates/research_charts.html": (
        "b6361a0bb3393650ced37c510cbc99de423082b1c4946ec9b5544aea70f48c8a"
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