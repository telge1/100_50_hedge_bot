"""RAM-only collector profile and lease isolation. No archive writes."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from orderbook_analyse.orderbook_v2_live.full_book_state import (
    DEFAULT_CLIP_PCT,
    MAX_UI_BARS_PER_SIDE,
)
from orderbook_analyse.orderbook_v2_live.on_demand_full import FullBookOnDemandManager
from orderbook_analyse.orderbook_v2_live.on_demand_lease import LeaseKey
from orderbook_analyse.orderbook_v2_live.on_demand_manager import OnDemandDepthManager
from orderbook_analyse.orderbook_v2_live.settings import (
    apply_ram_only_process_env,
    load_ram_only_settings,
)

REAL_OB1000_ROOT = Path(
    "/home/telgenbuescher/projects/orderbook_analyse/data/orderbook_raw_shadow/ob1000_v1"
)


def test_full_display_constants_unchanged():
    assert MAX_UI_BARS_PER_SIDE == 600
    assert DEFAULT_CLIP_PCT == 50.0


def test_ram_only_settings_disable_archive_keeper_and_primary_depth(monkeypatch, tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "\n".join(
            [
                "OB_V3_ON_DEMAND_KEEPER=true",
                "OB_V3_OB1000_RAW_ARCHIVE_ENABLE=true",
                "OB_V3_RAW_ARCHIVE_ENABLE=true",
                "FULL_OB_CACHE_BRIDGE_ENABLED=true",
                "OB_V3_FULL_OB_FLIGHT_RECORDER_ENABLE=true",
                "CLICKHOUSE_PASSWORD=do-not-keep",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("OB_V3_RAM_ONLY_LOCK_PATH", str(tmp_path / "lock"))
    monkeypatch.setenv("OB_V3_RAM_ONLY_PID_PATH", str(tmp_path / "pid"))
    settings = load_ram_only_settings(dotenv_path=dotenv, health_path=tmp_path / "health")
    assert settings.mode == "ram-only"
    assert settings.primary_depth_enabled is False
    assert settings.orderbook_topics() == []
    assert settings.clickhouse_password == ""
    assert os.environ["OB_V3_ON_DEMAND_KEEPER"] == "false"
    assert os.environ["OB_V3_OB1000_RAW_ARCHIVE_ENABLE"] == "false"
    assert os.environ["OB_V3_RAW_ARCHIVE_ENABLE"] == "false"
    assert os.environ["FULL_OB_CACHE_BRIDGE_ENABLED"] == "false"
    assert os.environ["OB_V3_FULL_OB_FLIGHT_RECORDER_ENABLE"] == "false"
    apply_ram_only_process_env()
    assert os.environ["OB_V3_FULL_BOOK_ENABLE"] == "true"
    assert os.environ["OB_V3_ON_DEMAND_ENABLE"] == "true"


def test_tab_release_keeps_walls_and_keeper_leases():
    confirmed: list[str] = []

    async def _send(_ws, _op, _args):
        return None

    manager = OnDemandDepthManager(
        exchange="bybit",
        market="linear",
        send_chunk=_send,
        confirmed_topics=confirmed,
        settings={
            "enabled": True,
            "keeper_enabled": False,
            "max_active_topics": 8,
            "heartbeat_sec": 15.0,
            "lease_ttl_sec": 45.0,
            "socket_path": "/tmp/unused-ob1000.sock",
            "keeper_symbols": frozenset({"DOGEUSDT", "SOLUSDT"}),
            "pilot_symbols": frozenset({"DOGEUSDT", "SOLUSDT"}),
            "allow_any_linear_usdt": True,
        },
    )
    manager.leases.acquire(
        symbol="DOGEUSDT",
        session_id="ob1000-keeper-DOGEUSDT",
        lease_id="ob1000-keeper-DOGEUSDT",
    )
    manager.leases.acquire(
        symbol="DOGEUSDT",
        session_id="walls-live-DOGEUSDT",
        lease_id="walls-live-DOGEUSDT",
    )
    manager.leases.acquire(symbol="DOGEUSDT", session_id="tab-1", lease_id="tab-1")
    _key, unsub = manager.leases.release("tab-1")
    doge = LeaseKey("DOGEUSDT", 1000)
    assert unsub is False
    assert manager.leases.active_count(doge) == 2
    _key, unsub_walls = manager.leases.release("walls-live-DOGEUSDT")
    assert unsub_walls is False
    assert manager.leases.active_count(doge) == 1


def test_full_tab_release_does_not_touch_ob1000_leases():
    confirmed: list[str] = []

    async def _send(_ws, _op, _args):
        return None

    ob1000 = OnDemandDepthManager(
        exchange="bybit",
        market="linear",
        send_chunk=_send,
        confirmed_topics=confirmed,
        settings={
            "enabled": True,
            "keeper_enabled": True,
            "max_active_topics": 8,
            "heartbeat_sec": 15.0,
            "lease_ttl_sec": 45.0,
            "socket_path": "/tmp/unused-ob1000.sock",
            "keeper_symbols": frozenset({"SOLUSDT"}),
            "pilot_symbols": frozenset({"SOLUSDT"}),
            "allow_any_linear_usdt": True,
        },
    )
    ob1000.leases.acquire(
        symbol="SOLUSDT",
        session_id="ob1000-keeper-SOLUSDT",
        lease_id="ob1000-keeper-SOLUSDT",
    )
    full = FullBookOnDemandManager(
        market="linear",
        send_chunk=_send,
        confirmed_topics=confirmed,
        settings={
            "enabled": True,
            "max_active_topics": 3,
            "heartbeat_sec": 15.0,
            "lease_ttl_sec": 45.0,
            "pilot_symbols": frozenset({"SOLUSDT"}),
            "allow_any_linear_usdt": True,
            "clip_pct": 50.0,
            "max_ui_bars": 600,
            "rest_url": "https://api.bybit.com/v5/market/full_orderbook",
        },
    )
    try:
        full._acquire(symbol="SOLUSDT", lease_id="tab-sol")
        full._release("tab-sol")
        assert ob1000.leases.active_count(LeaseKey("SOLUSDT", 1000)) == 1
        assert full.leases.active_count(LeaseKey("SOLUSDT", 0)) == 0
    finally:
        full.close()


def _socket_status(path: Path) -> dict:
    payload = b'{"request_id":"ram-only-test","operation":"status","depth":0}\n'
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(str(path))
        sock.sendall(payload)
        chunks: list[bytes] = []
        while True:
            part = sock.recv(65536)
            if not part:
                break
            chunks.append(part)
            if b"\n" in part:
                break
    return json.loads(b"".join(chunks).split(b"\n", 1)[0].decode("utf-8"))


def test_ram_only_process_answers_full_status_and_writes_no_archive(tmp_path):
    root = Path("/home/telgenbuescher/projects/orderbook_analyse")
    sock = tmp_path / "orderbook_ob1000.sock"
    archive = tmp_path / "archive"
    archive.mkdir()
    before = REAL_OB1000_ROOT.stat().st_mtime if REAL_OB1000_ROOT.exists() else None
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src")
    env["PYTHONUNBUFFERED"] = "1"
    env["OB_V3_ON_DEMAND_SOCKET_PATH"] = str(sock)
    env["OB_V3_RAM_ONLY_LOCK_PATH"] = str(tmp_path / "ram.lock")
    env["OB_V3_RAM_ONLY_PID_PATH"] = str(tmp_path / "ram.pid")
    env["OB_V3_OB1000_RAW_ARCHIVE_ROOT"] = str(archive)
    env["OB_V3_RAW_ARCHIVE_ROOT"] = str(archive)
    env["OB_V3_OB1000_RAW_ARCHIVE_ENABLE"] = "true"
    env["OB_V3_ON_DEMAND_KEEPER"] = "true"
    env["FULL_OB_CACHE_BRIDGE_ENABLED"] = "true"
    env.pop("CLICKHOUSE_PASSWORD", None)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "orderbook_analyse.orderbook_v2_live",
            "--mode",
            "ram-only",
            "--duration",
            "30",
            "--health-file",
            str(tmp_path / "health"),
        ],
        cwd=str(root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and not sock.exists():
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout is not None else ""
                raise AssertionError(out[-4000:])
            time.sleep(0.2)
        assert sock.is_socket()
        status = _socket_status(sock)
        assert status["ok"] is True
        assert status["book_mode"] == "full"
        assert status["depth"] == 0
        assert list(archive.rglob("*")) == []
        if before is not None:
            assert REAL_OB1000_ROOT.stat().st_mtime == before
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
