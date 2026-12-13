"""Direct Line Commit P1C — sync coordinator revision-guarded FULL validate persist."""

from __future__ import annotations

import sys
import threading
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_live_sync_coordinator_v1 import (  # noqa: E402
    run_full_validate_now,
    schedule_full_validate,
)
from research_charts.tests.test_hlm_direct_line_commit_p1_v1 import (  # noqa: E402
    _bind_line,
    _drag,
    _hline,
    _line_px,
    _reset,
    dlc_env,
)

_validate_entered = threading.Event()
_validate_release = threading.Event()


def _slow_refresh_blocker(preview, **kwargs):
    _validate_entered.set()
    assert _validate_release.wait(timeout=5.0)
    from research_charts.hlm_live_readiness_v1 import refresh_preview_exchange_state

    return refresh_preview_exchange_state(preview, **kwargs)


def _prepared_rev28_env(env) -> dict:
    reset_out = _reset(env)
    sid = reset_out["live_setup_id"]
    env["sid"] = sid
    env.setdefault("reset", reset_out)
    d_open = _hline(env, "hedge_open_50", 0.04863, reset_out)
    d_close = _hline(env, "hedge_close_25", 0.04846, reset_out)
    d_re = _hline(env, "re_hedge_50", 0.04710, reset_out)
    for d, action in (
        (d_open, "hedge_open_50"),
        (d_close, "hedge_close_25"),
        (d_re, "re_hedge_50"),
    ):
        _bind_line(env, reset_out, d.drawing_id, action, "0")
    preview = load_preview("DOGEUSDT", sid, root=env["preview_root"])
    assert preview is not None
    preview["revision"] = 28
    for row in preview.get("action_lines") or []:
        if row.get("hedge_action") == "re_hedge_50":
            row["trigger_price_exchange"] = "0.04710"
            row["trigger_price_raw"] = "0.04710"
    save_preview(preview, root=env["preview_root"])
    open_px = _line_px(preview, "hedge_open_50")
    close_px = _line_px(preview, "hedge_close_25")
    return {
        "sid": sid,
        "reset": reset_out,
        "drawings": {"open": d_open.drawing_id, "close": d_close.drawing_id, "re": d_re.drawing_id},
        "sibling_open": open_px,
        "sibling_close": close_px,
    }


def _assert_committed_rehedge(env, *, min_revision: int) -> None:
    disk = load_preview("DOGEUSDT", env["sid"], root=env["preview_root"])
    assert disk is not None
    assert int(disk.get("revision") or 0) >= min_revision
    assert _line_px(disk, "re_hedge_50") == Decimal("0.04729")
    assert _line_px(disk, "hedge_open_50") == env["sibling_open"]
    assert _line_px(disk, "hedge_close_25") == env["sibling_close"]


@pytest.fixture(autouse=True)
def _reset_validate_gates():
    _validate_entered.clear()
    _validate_release.clear()
    yield
    _validate_release.set()


def test_full_validate_immediate_does_not_clobber_newer_rehedge(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    monkeypatch.setattr(
        "research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state",
        _slow_refresh_blocker,
    )

    started = threading.Event()
    done = threading.Event()
    err: list[BaseException] = []

    def _worker():
        started.set()
        try:
            run_full_validate_now(
                "DOGEUSDT",
                live_setup_id=dlc_env["sid"],
                workspace_getter=lambda: dlc_env["ws"],
            )
        except BaseException as exc:
            err.append(exc)
        finally:
            done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert started.wait(timeout=3.0)
    assert _validate_entered.wait(timeout=3.0)

    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    re_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    out = _drag(dlc_env, re_line, "0.04729", 28)
    assert out["ok"] is True

    _validate_release.set()
    assert done.wait(timeout=5.0)
    assert not err

    _assert_committed_rehedge(dlc_env, min_revision=29)


def test_full_validate_debounced_does_not_clobber_newer_rehedge(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    monkeypatch.setattr("research_charts.hlm_live_sync_coordinator_v1._DEBOUNCE_SEC", 0.0)
    monkeypatch.setattr(
        "research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state",
        _slow_refresh_blocker,
    )

    fired = threading.Event()
    done = threading.Event()
    err: list[BaseException] = []

    def _worker():
        fired.set()
        try:
            schedule_full_validate(
                "DOGEUSDT",
                live_setup_id=dlc_env["sid"],
                workspace_getter=lambda: dlc_env["ws"],
                reason="test-debounced",
            )
            import time

            deadline = time.time() + 5.0
            while time.time() < deadline:
                from research_charts.hlm_live_sync_coordinator_v1 import exchange_sync_status

                st = exchange_sync_status("DOGEUSDT").get("status")
                if st in ("ok", "error", "idle"):
                    break
                time.sleep(0.02)
        except BaseException as exc:
            err.append(exc)
        finally:
            done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert fired.wait(timeout=3.0)
    assert _validate_entered.wait(timeout=3.0)

    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    re_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    out = _drag(dlc_env, re_line, "0.04729", 28)
    assert out["ok"] is True

    _validate_release.set()
    assert done.wait(timeout=5.0)
    assert not err

    _assert_committed_rehedge(dlc_env, min_revision=29)