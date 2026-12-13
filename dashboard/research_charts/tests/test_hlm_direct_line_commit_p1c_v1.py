"""Direct Line Commit P1C/P1D — sync coordinator revision-guarded FULL validate persist."""

from __future__ import annotations

import sys
import threading
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from contextlib import contextmanager

from research_charts.hlm_live_setup_reset_state_v1 import record_setup_reset_state  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_live_sync_coordinator_v1 import (  # noqa: E402
    run_full_validate_now,
    schedule_full_validate,
)
from research_charts.hlm_live_worker_queue_v1 import lock_for, serialized_setup  # noqa: E402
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


def test_full_validate_persist_uses_same_serialized_setup_lock_as_drag(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    shared = lock_for("DOGEUSDT", dlc_env["sid"])
    observed: list[str] = []

    real_serialized = serialized_setup

    @contextmanager
    def _track_setup(sym, sid, **kwargs):
        assert lock_for(sym, sid) is shared
        observed.append("persist_lock")
        with real_serialized(sym, sid, **kwargs) as acquired:
            yield acquired

    monkeypatch.setattr("research_charts.hlm_live_worker_queue_v1.serialized_setup", _track_setup)
    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    re_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    run_full_validate_now(
        "DOGEUSDT",
        live_setup_id=dlc_env["sid"],
        workspace_getter=lambda: dlc_env["ws"],
    )
    assert "persist_lock" in observed
    out = _drag(dlc_env, re_line, "0.04729", int(preview["revision"]))
    assert out["ok"] is True
    assert observed.count("persist_lock") >= 2


def test_drag_blocked_while_full_validate_persist_holds_writer_lock(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    in_save = threading.Event()
    release_save = threading.Event()
    real_save = save_preview
    persist_tid: list[int] = []

    import research_charts.hlm_live_sync_coordinator_v1 as sync_mod

    def _gated_save(*args, **kwargs):
        if threading.get_ident() == persist_tid[0]:
            in_save.set()
            assert release_save.wait(timeout=5.0)
        return real_save(*args, **kwargs)

    real_persist = sync_mod._persist_after_full_validate

    def _track_persist(*args, **kwargs):
        persist_tid.append(threading.get_ident())
        return real_persist(*args, **kwargs)

    monkeypatch.setattr(sync_mod, "save_preview", _gated_save)
    monkeypatch.setattr(sync_mod, "_persist_after_full_validate", _track_persist)
    monkeypatch.setattr(
        "research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state",
        lambda *a, **k: None,
    )

    done = threading.Event()

    def _worker():
        try:
            run_full_validate_now(
                "DOGEUSDT",
                live_setup_id=dlc_env["sid"],
                workspace_getter=lambda: dlc_env["ws"],
            )
        finally:
            done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert in_save.wait(timeout=5.0)

    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    re_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    drag_started = threading.Event()
    drag_err: list[BaseException] = []

    def _try_drag():
        drag_started.set()
        try:
            _drag(dlc_env, re_line, "0.04729", int(preview["revision"]))
        except BaseException as exc:
            drag_err.append(exc)

    drag_thread = threading.Thread(target=_try_drag, daemon=True)
    drag_thread.start()
    assert drag_started.wait(timeout=3.0)
    drag_thread.join(timeout=0.15)
    assert drag_thread.is_alive()

    release_save.set()
    drag_thread.join(timeout=5.0)
    assert done.wait(timeout=5.0)
    assert not drag_err
    _assert_committed_rehedge(dlc_env, min_revision=29)


def test_full_validate_discarded_when_reset_epoch_superseded(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    epoch = ctx["reset"]["setup_reset_epoch"]
    monkeypatch.setattr(
        "research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state",
        _slow_refresh_blocker,
    )
    done = threading.Event()

    def _worker():
        try:
            run_full_validate_now(
                "DOGEUSDT",
                live_setup_id=dlc_env["sid"],
                workspace_getter=lambda: dlc_env["ws"],
            )
        finally:
            done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert _validate_entered.wait(timeout=3.0)
    record_setup_reset_state(
        "DOGEUSDT",
        dlc_env["sid"],
        setup_reset_epoch="superseded-epoch-p1d",
        reset_complete=True,
    )
    preview_before = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    re_px_before = _line_px(preview_before, "re_hedge_50")
    _validate_release.set()
    assert done.wait(timeout=5.0)
    disk = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    assert int(disk.get("revision") or 0) == 28
    assert _line_px(disk, "re_hedge_50") == re_px_before
    record_setup_reset_state(
        "DOGEUSDT",
        dlc_env["sid"],
        setup_reset_epoch=epoch,
        reset_complete=True,
    )


def test_refresh_exchange_state_runs_without_writer_lock(dlc_env, monkeypatch):
    ctx = _prepared_rev28_env(dlc_env)
    dlc_env.update(ctx)
    lock_obj = lock_for("DOGEUSDT", dlc_env["sid"])

    def _check_lock_free(preview, **kwargs):
        _validate_entered.set()
        assert not lock_obj._is_owned()
        assert _validate_release.wait(timeout=5.0)
        from research_charts.hlm_live_readiness_v1 import refresh_preview_exchange_state

        return refresh_preview_exchange_state(preview, **kwargs)

    monkeypatch.setattr(
        "research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state",
        _check_lock_free,
    )
    done = threading.Event()

    def _worker():
        run_full_validate_now(
            "DOGEUSDT",
            live_setup_id=dlc_env["sid"],
            workspace_getter=lambda: dlc_env["ws"],
        )
        done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert _validate_entered.wait(timeout=3.0)
    _validate_release.set()
    assert done.wait(timeout=5.0)