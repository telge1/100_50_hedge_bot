"""Install script must be present and idempotent markers defined."""

from __future__ import annotations

from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "install_developer_charts_nginx.sh"
SNIPPET = Path(__file__).resolve().parents[2] / "nginx_developer_charts.location.conf"


def test_install_script_exists_and_executable():
    assert SCRIPT.is_file()
    assert (SCRIPT.stat().st_mode & 0o111) != 0


def test_snippet_covers_api_static_ws():
    text = SNIPPET.read_text(encoding="utf-8")
    assert "developer-charts" in text
    assert "127.0.0.1:3001" in text
    assert 'sub_filter \'"/api/' in text
    assert 'sub_filter \'"/static/' in text
    assert 'sub_filter \'"/ws/' in text