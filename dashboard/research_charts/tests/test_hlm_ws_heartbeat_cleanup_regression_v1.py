import ast
import asyncio
import contextlib
import logging
from pathlib import Path

def load_client():
    path = Path(__file__).resolve().parents[1] / "hlm_worker_ws_v1.py"
    tree = ast.parse(path.read_text())
    method = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef)
        and n.name == "_cancel_heartbeat_task"
    )
    namespace = {
        "asyncio": asyncio,
        "contextlib": contextlib,
        "__name__": __name__,
    }
    exec(
        compile(
            ast.Module(body=[method], type_ignores=[]),
            str(path),
            "exec"
        ),
        namespace
    )
    return type(
        "Client",
        (),
        {
            "_cancel_heartbeat_task":
                namespace["_cancel_heartbeat_task"]
        }
    )

async def failed():
    raise ConnectionError(
        "no close frame received or sent"
    )

async def pending():
    await asyncio.sleep(3600)

async def completed():
    return None

async def run_cleanup_cases():
    Client = load_client()
    client = Client()

    client._heartbeat_task = asyncio.create_task(failed())
    await asyncio.sleep(0)
    await client._cancel_heartbeat_task()
    assert client._heartbeat_task is None
    print("PASS: failed heartbeat removed")

    await client._cancel_heartbeat_task()
    assert client._heartbeat_task is None
    print("PASS: repeated cleanup")

    task = asyncio.create_task(pending())
    client._heartbeat_task = task
    await asyncio.sleep(0)
    await client._cancel_heartbeat_task()
    assert task.done()
    assert client._heartbeat_task is None
    print("PASS: active heartbeat cancelled")

    client._heartbeat_task = asyncio.create_task(completed())
    await asyncio.sleep(0)
    await client._cancel_heartbeat_task()
    assert client._heartbeat_task is None
    print("PASS: completed heartbeat removed")

    task = asyncio.create_task(pending())
    task.cancel()
    await asyncio.sleep(0)
    client._heartbeat_task = task
    await client._cancel_heartbeat_task()
    assert client._heartbeat_task is None
    print("PASS: already cancelled heartbeat")

    for _ in range(10):
        client._heartbeat_task = asyncio.create_task(failed())
        await asyncio.sleep(0)
        await client._cancel_heartbeat_task()
        assert client._heartbeat_task is None

    print("PASS: ten consecutive heartbeat failures")

    client._heartbeat_task = asyncio.create_task(pending())
    await asyncio.sleep(0)
    await client._cancel_heartbeat_task()
    assert client._heartbeat_task is None
    print("PASS: new heartbeat lifecycle after failures")

    entered = asyncio.Event()

    async def slow_cancel():
        try:
            await asyncio.sleep(3600)
        finally:
            entered.set()
            await asyncio.sleep(3600)

    task = asyncio.create_task(slow_cancel())
    client._heartbeat_task = task
    await asyncio.sleep(0)

    cleanup = asyncio.create_task(
        client._cancel_heartbeat_task()
    )

    await asyncio.wait_for(entered.wait(), timeout=2)
    cleanup.cancel()

    try:
        await cleanup
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("External cancellation swallowed")

    assert client._heartbeat_task is None
    assert task.done()
    print("PASS: external cancellation preserved")

    print("FOCUSED_REGRESSION_TESTS: 8/8 PASS")


def test_heartbeat_cleanup_regression():
    asyncio.run(run_cleanup_cases())
