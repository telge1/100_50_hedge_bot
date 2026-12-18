"""Milestone 3 — operator DEV dashboard mock isolation readiness."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CONTROL = REPO / "hedge_line_manager_v1/tools/hlm_v2_dev_dashboard_control_v1.sh"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_json(method: str, url: str, body: dict | None = None, *, timeout: float = 10.0) -> tuple[int, dict]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return exc.code, parsed


def _run_control(env: dict[str, str], *args: str, timeout: int = 90) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(CONTROL), *args],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@pytest.fixture
def operator_dashboard(tmp_path):
    if not CONTROL.is_file():
        pytest.skip("hlm_v2_dev_dashboard_control_v1.sh missing")
    port = _free_port()
    state_dir = tmp_path / "operator_dev_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "HLM_V2_OPERATOR_DEV_STATE_DIR": str(state_dir),
            "HLM_V2_OPERATOR_DEV_PORT": str(port),
            "POOLS_OB_DELTA_BOT_ROOT": os.environ.get(
                "POOLS_OB_DELTA_BOT_ROOT",
                "/home/telgenbuescher/projects/pools+ob+delta_bot",
            ),
        }
    )
    start = _run_control(env, "--port", str(port), "start")
    assert start.returncode == 0, (start.stderr or start.stdout)[-2000:]
    base = f"http://127.0.0.1:{port}"
    yield {"base": base, "port": port, "env": env, "state_dir": state_dir}
    stop = _run_control(env, "--port", str(port), "stop")
    assert stop.returncode == 0, (stop.stderr or stop.stdout)[-2000:]


def test_operator_dev_dashboard_mock_readiness(operator_dashboard) -> None:
    base = operator_dashboard["base"]
    env = operator_dashboard["env"]

    status_proc = _run_control(env, "--port", str(operator_dashboard["port"]), "status")
    assert status_proc.returncode == 0
    assert '"ok"' in status_proc.stdout and "true" in status_proc.stdout.lower()

    code, health = _http_json("GET", f"{base}/api/health")
    assert code == 200
    assert health.get("ok") is True

    code, e2e_status = _http_json("GET", f"{base}/api/research/e2e/status")
    assert code == 200
    assert e2e_status.get("ok") is True
    assert e2e_status.get("transport_guard") == "1"
    assert e2e_status.get("operator_workflow") == "1"

    code, reset_long = _http_json("POST", f"{base}/api/research/e2e/reset", {"preset": "long"})
    assert code == 200
    assert reset_long.get("ok") is True
    assert reset_long.get("applied", {}).get("preset") == "long"
    assert reset_long.get("applied", {}).get("primary_side") == "long"

    code, status_long = _http_json("GET", f"{base}/api/research/e2e/status")
    assert status_long.get("preset") == "long"
    assert "operator-dev-long" in str(status_long.get("registry_setup"))

    code, reset_short = _http_json("POST", f"{base}/api/research/e2e/reset", {"preset": "short"})
    assert reset_short.get("applied", {}).get("preset") == "short"
    assert reset_short.get("applied", {}).get("primary_side") == "short"

    reset_shell = _run_control(env, "--port", str(operator_dashboard["port"]), "reset", "short")
    assert reset_shell.returncode == 0
    shell_body = json.loads(reset_shell.stdout.strip())
    assert shell_body.get("ok") is True

    code, probe = _http_json("GET", f"{base}/api/research/e2e/transport-guard-probe")
    assert code == 200
    assert probe.get("blocked") is True
    assert "e2e_blocked_bybit_transport" in str(probe.get("reason", ""))

    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{base}/api/health", timeout=1)
            time.sleep(0.1)
        except Exception:
            break
    stop = _run_control(env, "--port", str(operator_dashboard["port"]), "stop")
    assert stop.returncode == 0

    with pytest.raises((urllib.error.URLError, ConnectionResetError, TimeoutError)):
        _http_json("GET", f"{base}/api/health", timeout=1.0)