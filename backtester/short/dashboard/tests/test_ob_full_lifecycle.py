"""FULL checkbox lifecycle: fixed argv, reuse, no shell, no OB1000 spawn."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from research_charts import ob_full_lifecycle as life


@pytest.fixture(autouse=True)
def _reset_child(monkeypatch):
    monkeypatch.setattr(life, "_child", None)


def test_fixed_argv_is_not_a_shell_and_ignores_symbols():
    argv = life.fixed_argv(Path("/tmp/ob-live-health"))
    assert argv[1:5] == ["-m", "orderbook_analyse.orderbook_v2_live", "--mode", "ram-only"]
    text = " ".join(argv)
    assert "DOGEUSDT" not in text
    assert ";" not in text and "|" not in text and "&&" not in text


def test_child_env_is_ram_only_and_drops_clickhouse_secret(monkeypatch):
    monkeypatch.setenv("CLICKHOUSE_PASSWORD", "do-not-leak")
    env = life._child_env(Path("/tmp/orderbook_ob1000.sock"))
    assert "CLICKHOUSE_PASSWORD" not in env
    assert env["OB_V3_ON_DEMAND_KEEPER"] == "false"
    assert env["OB_V3_OB1000_RAW_ARCHIVE_ENABLE"] == "false"
    assert env["OB_V3_RAW_ARCHIVE_ENABLE"] == "false"
    assert env["OB_V3_FULL_OB_FLIGHT_RECORDER_ENABLE"] == "false"
    assert env["FULL_OB_CACHE_BRIDGE_ENABLED"] == "false"
    assert env["OB_V3_ON_DEMAND_LEASE_TTL_SEC"] == "45"
    assert env["OB_V3_ON_DEMAND_HEARTBEAT_SEC"] == "15"
    assert env["OB_V3_ON_DEMAND_SOCKET_PATH"] == "/tmp/orderbook_ob1000.sock"


def test_reuse_does_not_spawn(monkeypatch):
    monkeypatch.setattr(life, "probe_full_collector", lambda: "ready")

    def _spawn(_sock):
        raise AssertionError("spawned")

    monkeypatch.setattr(life, "_spawn", _spawn)
    out = life.ensure_full_collector()
    assert out["action"] == "reused"
    assert out["started"] is False


def test_incompatible_collector_is_not_replaced(monkeypatch):
    monkeypatch.setattr(life, "probe_full_collector", lambda: "incompatible")

    def _spawn(_sock):
        raise AssertionError("spawned")

    monkeypatch.setattr(life, "_spawn", _spawn)
    with pytest.raises(life.IncompatibleFullCollectorError):
        life.ensure_full_collector()


def test_ob1000_depth_does_not_start_a_process(monkeypatch):
    def _boom():
        raise AssertionError("started")

    monkeypatch.setattr(life, "ensure_full_collector", _boom)
    assert life.ensure_full_collector_for_depth(1000) is None
    assert life.ensure_full_collector_for_depth(200) is None
    with pytest.raises(AssertionError):
        life.ensure_full_collector_for_depth(0)


def test_down_collector_spawns_once(monkeypatch):
    phase = {"up": False}

    def _probe():
        return "ready" if phase["up"] else "down"

    def _spawn(_sock):
        phase["up"] = True

        class _Proc:
            pid = 4242

            def poll(self):
                return None

        return _Proc()

    monkeypatch.setattr(life, "probe_full_collector", _probe)
    monkeypatch.setattr(life, "_spawn", _spawn)
    out = life.ensure_full_collector()
    assert out["action"] == "started"
    assert out["pid"] == 4242


def test_concurrent_ensure_spawns_one_process(monkeypatch):
    phase = {"spawned": 0}

    def _probe():
        return "ready" if phase["spawned"] else "down"

    def _spawn(_sock):
        phase["spawned"] += 1

        class _Proc:
            pid = 7

            def poll(self):
                return None

        return _Proc()

    monkeypatch.setattr(life, "probe_full_collector", _probe)
    monkeypatch.setattr(life, "_spawn", _spawn)
    errors: list[BaseException] = []

    def _run():
        try:
            life.ensure_full_collector()
        except BaseException as exc:  # noqa: BLE001 — collect thread failures
            errors.append(exc)

    threads = [threading.Thread(target=_run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert phase["spawned"] == 1
