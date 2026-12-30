"""Regression test for the REAL START event-loop boundary."""

import ast
import asyncio
import threading
from pathlib import Path


def test_real_start_event_loop_boundary():
    path = Path(__file__).resolve().parents[1] / "api.py"
    tree = ast.parse(path.read_text())

    route = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef)
        and n.name == "api_hlm_live_start"
    )

    assignments = [
        n for n in ast.walk(route)
        if isinstance(n, ast.Assign)
        and any(
            isinstance(t, ast.Name) and t.id == "out"
            for t in n.targets
        )
    ]
    assert len(assignments) == 1

    async def confirmation():
        return "CONFIRMED"

    def live_start(body):
        coro = confirmation()
        try:
            return {
                "result": asyncio.run(coro),
                "side": body["side"],
                "thread": threading.get_ident(),
            }
        finally:
            coro.close()

    def trace_api_roundtrip(*, endpoint, body, fn):
        assert endpoint == "POST /api/research/hlm/live/start"
        return fn()

    source = (
        "async def run(body):\n"
        "    " + ast.unparse(assignments[0]) + "\n"
        "    return out\n"
    )

    ns = {
        "asyncio": asyncio,
        "live_start": live_start,
        "trace_api_roundtrip": trace_api_roundtrip,
    }

    exec(compile(source, str(path), "exec"), ns)

    async def verify():
        loop_thread = threading.get_ident()

        for side in ("long", "short"):
            result = await ns["run"]({"side": side})
            assert result["result"] == "CONFIRMED"
            assert result["side"] == side
            assert result["thread"] != loop_thread

        results = await asyncio.gather(
            ns["run"]({"side": "long"}),
            ns["run"]({"side": "short"}),
        )

        assert all(
            r["result"] == "CONFIRMED"
            for r in results
        )

    asyncio.run(verify())
