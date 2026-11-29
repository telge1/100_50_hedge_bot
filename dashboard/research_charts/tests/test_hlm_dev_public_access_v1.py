from __future__ import annotations

from pathlib import Path

import pytest


def test_public_prefix_normalization(monkeypatch):
    from research_charts import hlm_dev_public_access_v1 as pa

    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_PUBLIC_PREFIX", "developer-charts")
    assert pa.public_url_prefix() == "/developer-charts"


def test_bind_host_loopback_in_dev(monkeypatch):
    from research_charts import hlm_dev_public_access_v1 as pa

    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_BIND_HOST", "127.0.0.1")
    assert pa.bind_host() == "127.0.0.1"


def test_role_gate_admin_only(monkeypatch):
    from research_charts import hlm_dev_public_access_v1 as pa

    monkeypatch.setenv("HLM_DEV_MODE", "1")
    assert pa.user_may_access_dev_charts({"username": "a", "role": "admin"})
    assert not pa.user_may_access_dev_charts({"username": "v", "role": "viewer"})


def test_nginx_snippet_exists():
    p = Path(__file__).resolve().parents[2] / "nginx_developer_charts.location.conf"
    text = p.read_text(encoding="utf-8")
    assert "127.0.0.1:3001" in text
    assert "/developer-charts/" in text