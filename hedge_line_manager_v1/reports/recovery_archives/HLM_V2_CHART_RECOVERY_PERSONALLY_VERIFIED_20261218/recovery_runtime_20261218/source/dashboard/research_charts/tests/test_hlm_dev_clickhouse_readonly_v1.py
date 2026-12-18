"""HLM dev ClickHouse readonly guard."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from research_charts import hlm_dev_clickhouse_readonly_v1 as ch_ro


class _FakeClient:
    def query(self, q, *a, **kw):
        return q

    def insert(self, *a, **kw):
        return "inserted"


def test_blocks_insert_on_wrapped_client():
    wrapped = ch_ro._ReadOnlyClickHouseClient(_FakeClient())
    with pytest.raises(RuntimeError, match="insert"):
        wrapped.insert("t", [[]], ["x"])


def test_blocks_write_sql():
    wrapped = ch_ro._ReadOnlyClickHouseClient(_FakeClient())
    with pytest.raises(RuntimeError, match="write SQL"):
        wrapped.query("INSERT INTO t VALUES (1)")


def test_allows_select():
    wrapped = ch_ro._ReadOnlyClickHouseClient(_FakeClient())
    assert wrapped.query("SELECT 1") == "SELECT 1"


def test_assert_readonly_sql_select_ok():
    ch_ro._assert_readonly_sql("  SELECT 1")


def test_assert_readonly_sql_insert_blocked():
    with pytest.raises(RuntimeError):
        ch_ro._assert_readonly_sql("INSERT INTO x VALUES (1)")