"""MC4 live publisher utilities (SOLUSDT + BNBUSDT only)."""

from __future__ import annotations

import fcntl
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "backtester" / "short" / "dashboard"
TIMEFRAME = "5m"
POOL_DETAIL = 1
TABLE_PUBLISH = "research_lmv2_active_snapshot_publish_v1"
COLLECTOR_STATUS_URL = os.environ.get(
    "STOCH_COLLECTOR_API_BASE", "http://127.0.0.1:8787"
).rstrip("/") + "/api/collector/status"

MC4_SYMBOLS: frozenset[str] = frozenset({"SOLUSDT", "BNBUSDT"})


def assert_mc4_symbol(symbol: str) -> str:
    sym = str(symbol or "").strip().upper()
    if sym not in MC4_SYMBOLS:
        raise ValueError(f"MC4 publisher supports only {sorted(MC4_SYMBOLS)}; got {sym!r}")
    return sym


def work_root(symbol: str) -> Path:
    sym = assert_mc4_symbol(symbol)
    return REPO / "results" / "mc4_live_publisher_v1" / sym


def lock_file(symbol: str) -> Path:
    return work_root(symbol) / "publisher.lock"


def pid_file(symbol: str) -> Path:
    return work_root(symbol) / "publisher.pid"


def state_file(symbol: str) -> Path:
    return work_root(symbol) / "publisher_state.json"


def checkpoint_file(symbol: str) -> Path:
    return work_root(symbol) / "resume_checkpoint_v1.json"


def write_state(symbol: str, payload: dict[str, Any]) -> None:
    root = work_root(symbol)
    root.mkdir(parents=True, exist_ok=True)
    path = state_file(symbol)
    payload["symbol"] = assert_mc4_symbol(symbol)
    payload["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def read_state(symbol: str) -> dict[str, Any]:
    path = state_file(symbol)
    if not path.is_file():
        return {"status": "IDLE", "symbol": assert_mc4_symbol(symbol)}
    return json.loads(path.read_text(encoding="utf-8"))


def acquire_lock(symbol: str) -> int:
    sym = assert_mc4_symbol(symbol)
    root = work_root(sym)
    root.mkdir(parents=True, exist_ok=True)
    lf = open(lock_file(sym), "w")
    try:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise RuntimeError(f"another MC4 publisher holds lock for {sym}") from exc
    pid_file(sym).write_text(str(os.getpid()), encoding="utf-8")
    lf.write(str(os.getpid()))
    lf.flush()
    return lf


def collector_status(symbol: str) -> dict[str, Any]:
    sym = assert_mc4_symbol(symbol)
    out: dict[str, Any] = {"api_url": COLLECTOR_STATUS_URL, "symbol": sym}
    try:
        with urllib.request.urlopen(COLLECTOR_STATUS_URL, timeout=3) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        out["reachable"] = True
        out["collector_state"] = body.get("collector_state") or body.get("state")
        out["websocket_connected"] = body.get("websocket_connected")
        out["desired_state"] = body.get("desired_state")
        syms = body.get("configured_symbols") or []
        out["symbol_configured"] = sym in syms
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        out["reachable"] = False
        out["error"] = repr(exc)
    return out


def pending_closes_after(pub_max: datetime, last_complete_5m: datetime) -> list[datetime]:
    from research_charts.mc3a_historical_runner_v1 import enumerate_decision_closes_between

    pub_max = pub_max.astimezone(timezone.utc)
    last_complete_5m = last_complete_5m.astimezone(timezone.utc)
    if last_complete_5m <= pub_max:
        return []
    first_new = pub_max + timedelta(minutes=5)
    return enumerate_decision_closes_between(first_new, last_complete_5m, TIMEFRAME)


def pending_closes(published: list[datetime], last_complete_5m: datetime) -> list[datetime]:
    if not published:
        raise ValueError("no published closes on line")
    pub_max = max(c.astimezone(timezone.utc) for c in published)
    return pending_closes_after(pub_max, last_complete_5m)


def strict_5m_bucket_complete(client, db: str, symbol: str, decision_close: datetime) -> bool:
    dc = decision_close.astimezone(timezone.utc)
    step = timedelta(minutes=5)
    n = client.query(
        f"""
        SELECT count() AS n FROM {db}.candles_1m FINAL
        WHERE symbol = {{s:String}} AND is_closed = 1
          AND open_time >= {{b:DateTime64(3, 'UTC')}}
          AND open_time < {{e:DateTime64(3, 'UTC')}}
        """,
        parameters={"s": symbol, "b": dc, "e": dc + step},
    ).first_item["n"]
    return int(n) >= 5


def load_checkpoint(symbol: str) -> dict[str, Any]:
    path = checkpoint_file(symbol)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_checkpoint(symbol: str, payload: dict[str, Any]) -> None:
    work_root(symbol).mkdir(parents=True, exist_ok=True)
    checkpoint_file(symbol).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def publish_lag_seconds(last_publish: datetime | None, last_5m: datetime) -> float | None:
    if last_publish is None:
        return None
    gap = last_5m - last_publish.astimezone(timezone.utc)
    return max(0.0, gap.total_seconds() - 300.0)
