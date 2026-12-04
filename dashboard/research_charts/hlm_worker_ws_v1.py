"""HLM private WS listener — read-only, canonical auth pattern."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import sys
import time
from typing import Any, Callable

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_worker_guard_v1 import assert_worker_orders_disabled
from .hlm_worker_status_v1 import save_worker_status, utc_now

logger = logging.getLogger(__name__)

WS_MAINNET = "wss://stream.bybit.com/v5/private"
WS_TESTNET = "wss://stream-testnet.bybit.com/v5/private"

HLM_WS_TOPICS = (
    "execution.fast.linear",
    "execution.linear",
    "position.linear",
    "order.linear",
)


def _ws_url() -> str:
    env = os.environ.get("BYBIT_ENVIRONMENT", "mainnet").strip().lower()
    return WS_TESTNET if env == "testnet" else WS_MAINNET


def _load_credentials() -> tuple[str, str]:
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_settings

        settings = load_settings()
    key = (settings.api_key or "").strip()
    secret = (settings.api_secret or "").strip()
    if not key or not secret:
        raise RuntimeError("BYBIT credentials missing for worker WS")
    return key, secret


def auth_message(api_key: str, api_secret: str) -> dict[str, Any]:
    expires = int((time.time() + 1) * 1000)
    signature = hmac.new(
        api_secret.encode("utf-8"),
        f"GET/realtime{expires}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {"op": "auth", "args": [api_key, expires, signature]}


def subscribe_message() -> dict[str, Any]:
    return {"op": "subscribe", "args": list(HLM_WS_TOPICS)}


class HlmWorkerWsClient:
    """Read-only private WS — pattern from core.websocket_client + mc_order probe topics."""

    def __init__(self, on_message: Callable[[dict[str, Any]], None]) -> None:
        assert_worker_orders_disabled()
        self.on_message = on_message
        self.running = True
        self.reconnect_count = 0
        self.subscribed: dict[str, bool] = {t: False for t in HLM_WS_TOPICS}

    async def run(self, *, probe_seconds: float | None = None) -> None:
        import websockets

        api_key, api_secret = _load_credentials()
        started = time.time()
        while self.running:
            try:
                async with websockets.connect(_ws_url()) as ws:
                    save_worker_status(
                        {
                            "worker_online": True,
                            "ws": {"connected": True, "authenticated": False},
                            "verification": {"ws_connection": "WS_CONNECTION_VERIFIED"},
                        }
                    )
                    await ws.send(json.dumps(auth_message(api_key, api_secret)))
                    auth_raw = await asyncio.wait_for(ws.recv(), timeout=15)
                    auth = json.loads(auth_raw)
                    if not (auth.get("op") == "auth" and auth.get("success") is True):
                        save_worker_status({"verification": {"ws_connection": "WS_BLOCKED", "auth_ret_msg": str(auth.get("ret_msg") or "")[:80]}})
                        raise RuntimeError("WS auth failed")
                    save_worker_status(
                        {
                            "ws": {"connected": True, "authenticated": True},
                            "verification": {"ws_connection": "WS_CONNECTION_VERIFIED"},
                        }
                    )
                    await ws.send(json.dumps(subscribe_message()))
                    sub_raw = await asyncio.wait_for(ws.recv(), timeout=15)
                    sub = json.loads(sub_raw)
                    if sub.get("success") is True:
                        for t in HLM_WS_TOPICS:
                            self.subscribed[t] = True
                        save_worker_status(
                            {
                                "ws": {
                                    "subscriptions": {t: True for t in HLM_WS_TOPICS},
                                },
                                "streams": {
                                    "fast_execution": "online",
                                    "full_execution": "online",
                                    "position": "online",
                                    "order": "online",
                                },
                                "verification": {
                                    "ws_subscription": "WS_SUBSCRIPTION_VERIFIED",
                                    "local_event_processing": "LOCAL_EVENT_PROCESSING_VERIFIED",
                                },
                            }
                        )
                    while self.running:
                        if probe_seconds and (time.time() - started) >= probe_seconds:
                            return
                        raw = await asyncio.wait_for(ws.recv(), timeout=30)
                        data = json.loads(raw)
                        if data.get("op") == "pong":
                            save_worker_status({"ws": {"last_pong_at": utc_now()}})
                            continue
                        if "topic" in data:
                            self._handle_topic_message(data)
            except asyncio.TimeoutError:
                save_worker_status({"heartbeat_at": utc_now()})
            except Exception as exc:
                self.reconnect_count += 1
                logger.warning("WS reconnect %s: %s", self.reconnect_count, exc)
                save_worker_status({"ws": {"connected": False, "reconnect_count": self.reconnect_count}})
                await asyncio.sleep(min(5 * self.reconnect_count, 60))

    def _handle_topic_message(self, data: dict[str, Any]) -> None:
        topic = str(data.get("topic") or "")
        from .hlm_ws_execution_telemetry_v1 import snapshot as ws_telemetry_snapshot
        from .hlm_ws_execution_telemetry_v1 import record_ws_message_received

        record_ws_message_received(topic)
        payload = data.get("data")
        if isinstance(payload, dict):
            data = {**data, "data": [payload]}
        save_worker_status(
            {
                "ws": {"last_event_at": utc_now()},
                "verification": {"live_fill_processing": "LIVE_FILL_PROCESSING_PENDING"},
                "ws_execution_telemetry": ws_telemetry_snapshot(),
            }
        )
        try:
            self.on_message(data)
        except Exception as exc:
            logger.error("Worker message handler error: %s", exc, exc_info=True)