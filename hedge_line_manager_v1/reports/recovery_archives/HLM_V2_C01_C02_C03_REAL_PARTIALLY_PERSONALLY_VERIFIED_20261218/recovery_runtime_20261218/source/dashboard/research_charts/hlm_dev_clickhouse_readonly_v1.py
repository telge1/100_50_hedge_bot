"""Fail-closed ClickHouse write guard when HLM_DEV_MODE=1 (query wrapper, no prod DB changes)."""

from __future__ import annotations

import re
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

_INSTALLED = False
_WRITE_RE = re.compile(
    r"^\s*(INSERT|ALTER|CREATE|DROP|TRUNCATE|RENAME|GRANT|REVOKE|ATTACH|DETACH|OPTIMIZE|KILL)\b",
    re.IGNORECASE | re.DOTALL,
)


def _assert_readonly_sql(sql: str) -> None:
    text = (sql or "").strip()
    if not text:
        raise RuntimeError("HLM dev ClickHouse: empty SQL blocked")
    head = text.lstrip("(").strip()
    if _WRITE_RE.match(head):
        raise RuntimeError("HLM dev ClickHouse: write SQL blocked in dev mode")


class _ReadOnlyClickHouseClient:
    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def query(self, query: str, *args: Any, **kwargs: Any) -> Any:
        _assert_readonly_sql(query)
        return self._inner.query(query, *args, **kwargs)

    def command(self, cmd: str, *args: Any, **kwargs: Any) -> Any:
        _assert_readonly_sql(cmd)
        return self._inner.command(cmd, *args, **kwargs)

    def insert(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("HLM dev ClickHouse: insert() blocked in dev mode")

    def insert_df(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("HLM dev ClickHouse: insert_df() blocked in dev mode")

    def raw_insert(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("HLM dev ClickHouse: raw_insert() blocked in dev mode")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def install_clickhouse_readonly_guard() -> None:
    global _INSTALLED
    if _INSTALLED or not hlm_dev.dev_mode_enabled():
        return
    import clickhouse_connect

    original = clickhouse_connect.get_client

    def guarded_get_client(*args: Any, **kwargs: Any) -> Any:
        settings = dict(kwargs.pop("settings", None) or {})
        settings.setdefault("readonly", "1")
        client = original(*args, settings=settings, **kwargs)
        return _ReadOnlyClickHouseClient(client)

    clickhouse_connect.get_client = guarded_get_client  # type: ignore[method-assign]
    _INSTALLED = True