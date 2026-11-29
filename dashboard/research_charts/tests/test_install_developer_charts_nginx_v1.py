"""Install script must be present and idempotent markers defined."""

from __future__ import annotations

from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "install_developer_charts_nginx.sh"
SNIPPET = Path(__file__).resolve().parents[2] / "nginx_developer_charts.location.conf"
APACHE_SNIPPET = Path(__file__).resolve().parents[2] / "apache_developer_charts.inc.conf"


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


def test_apache_snippet_proxies_8080_stack():
    text = APACHE_SNIPPET.read_text(encoding="utf-8")
    assert "HLM_DEVELOPER_CHARTS_BEGIN" in text
    assert "ProxyPass /developer-charts/ http://127.0.0.1:3001/" in text
    assert "ws://127.0.0.1:3001/ws/" in text
    script = SCRIPT.read_text(encoding="utf-8")
    assert "apache2ctl configtest" in script
    assert "DASH_PORT" in script or "8080" in script


def test_apache_patch_inserts_before_prod_proxypass():
    import tempfile

    sample = """<VirtualHost 0.0.0.0:8080>
    ServerName dash.immotel.de
    RewriteEngine On
    RewriteCond %{HTTP:Upgrade} websocket [NC]
    RewriteCond %{HTTP:Connection} upgrade [NC]
    RewriteRule ^/?(.*) "ws://127.0.0.1:3000/$1" [P,L]
    ProxyPass / http://127.0.0.1:3000/
    ProxyPassReverse / http://127.0.0.1:3000/
</VirtualHost>
"""
    snippet = APACHE_SNIPPET.read_text(encoding="utf-8")
    anchor = "    ProxyPass / http://127.0.0.1:3000/"
    out = sample.replace(anchor, snippet + anchor, 1)
    assert "3001" in out
    assert out.index("3001") < out.index("ProxyPass / http://127.0.0.1:3000/")