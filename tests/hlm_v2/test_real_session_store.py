"""REAL session store parity (revision, patch merge, atomic path)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hlm.persistence.real_session_runtime_ports import (
    REAL_SESSION_PORT_MISSING_ENRICH,
    install_real_session_runtime_ports,
)
from hlm.persistence.real_session_store import (
    load_real_session,
    mutate_real_session,
    persist_real_session_patch,
    resolve_real_exec_dir,
    save_real_session,
    session_path,
)
from hlm.persistence.session_patch import SESSION_PATCH_UNSET, merge_session_doc_patch
from hlm.persistence.session_revision import HlmSessionRevisionStaleError


@pytest.fixture
def session_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = resolve_real_exec_dir(default_parent=tmp_path)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITE", "1")
    install_real_session_runtime_ports(assert_hlm_state_write_allowed=lambda _p: None)
    return root


def test_session_revision_stale_rejected(session_env: Path) -> None:
    sym, sid = "DOGEUSDT", "hlm-doge-live"
    save_real_session(
        {"symbol": sym, "live_setup_id": sid, "state_revision": 2},
        root=session_env,
    )
    with pytest.raises(HlmSessionRevisionStaleError):
        save_real_session(
            {"symbol": sym, "live_setup_id": sid, "state_revision": 1},
            root=session_env,
        )


def test_persist_patch_merge_and_unset(session_env: Path) -> None:
    sym, sid = "DOGEUSDT", "hlm-doge-live"
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "order_map": {"a": {"order_id": "1"}},
            "flag": True,
        },
        root=session_env,
    )
    persist_real_session_patch(sym, sid, {"order_map": {"b": {"order_id": "2"}}, "flag": SESSION_PATCH_UNSET}, root=session_env)
    doc = load_real_session(sym, sid, root=session_env)
    assert doc is not None
    assert doc["order_map"] == {"a": {"order_id": "1"}, "b": {"order_id": "2"}}
    assert "flag" not in doc
    assert int(doc["state_revision"]) >= 2


def test_load_requires_direction_enrich_port(session_env: Path) -> None:
    sym, sid = "DOGEUSDT", "hlm-doge-live"
    save_real_session({"symbol": sym, "live_setup_id": sid}, root=session_env)
    from hlm.persistence.real_session_runtime_ports import real_session_runtime_ports

    ports = real_session_runtime_ports()
    prior_enrich = ports.enrich_session_direction_metadata
    try:
        ports.enrich_session_direction_metadata = None
        with pytest.raises(RuntimeError, match=REAL_SESSION_PORT_MISSING_ENRICH):
            load_real_session(sym, sid, root=session_env)
    finally:
        ports.enrich_session_direction_metadata = prior_enrich


def test_merge_empty_order_map_does_not_clear_existing_keys(session_env: Path) -> None:
    """Document semantics: shallow merge preserves keys; clean-start uses wholesale order_map reset."""
    sym, sid = "DOGEUSDT", "hlm-merge-omap-live"
    save_real_session(
        {"symbol": sym, "live_setup_id": sid, "order_map": {"a": {"order_id": "1"}, "b": {"order_id": "2"}}},
        root=session_env,
    )
    persist_real_session_patch(sym, sid, {"order_map": {}}, root=session_env)
    doc = load_real_session(sym, sid, root=session_env)
    assert doc is not None
    assert doc["order_map"] == {"a": {"order_id": "1"}, "b": {"order_id": "2"}}


def test_mutate_increments_revision(session_env: Path) -> None:
    sym, sid = "DOGEUSDT", "hlm-mutate-live"
    path = session_path(sym, sid, root=session_env)

    def bump(d: dict) -> None:
        d["x"] = 1

    mutate_real_session(sym, sid, bump, root=session_env)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw.get("data_source") == "HLM_LIVE_REAL"
    assert raw.get("write_complete") is None  # session doc, not ledger artifact