"""HLM worker — hard order-write prohibition."""

from __future__ import annotations

import os


class HlmWorkerWriteForbidden(RuntimeError):
    pass


def assert_worker_orders_disabled() -> None:
    if os.environ.get("HLM_WORKER_ALLOW_ORDER_WRITES", "").strip() == "1":
        raise HlmWorkerWriteForbidden("HLM_WORKER_ALLOW_ORDER_WRITES=1 is forbidden for HLM-D worker")
    if os.environ.get("HLM_DEV_ORDERS_ENABLED", "").strip() == "1":
        raise HlmWorkerWriteForbidden("HLM_DEV_ORDERS_ENABLED forbidden in worker")


def order_execution_disabled_flag() -> bool:
    try:
        assert_worker_orders_disabled()
        return True
    except HlmWorkerWriteForbidden:
        return False