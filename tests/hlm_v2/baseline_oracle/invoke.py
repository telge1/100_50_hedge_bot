"""Subprocess invocation of materialized baseline modules."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from .materialize import BASELINE_SHA, _REPO, isolated_charts_root

BASELINE_SHA = BASELINE_SHA


def run_baseline_call(
    *,
    module: str,
    function: str,
    kwargs: dict[str, Any],
    include: frozenset[str],
    qty_step: str = "1",
) -> Any:
    """Run ``function(**kwargs)`` in a child interpreter without ``src/hlm`` on ``PYTHONPATH``."""
    payload = json.dumps({"module": module, "function": function, "kwargs": kwargs})
    child = _CHILD_SCRIPT
    with isolated_charts_root(include=include, qty_step=qty_step) as (base, _charts):
        env = {"PYTHONPATH": str(base)}
        proc = subprocess.run(
            [sys.executable, "-c", child],
            input=payload,
            capture_output=True,
            text=True,
            cwd=base,
            env={**__import__("os").environ, **env},
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr or proc.stdout)
        return json.loads(proc.stdout)


_CHILD_SCRIPT = r"""
import importlib, json, sys
from decimal import Decimal

def _dec(x):
    if x is None:
        return None
    if isinstance(x, dict) and x.get("__decimal__"):
        return Decimal(x["value"])
    return x

def _convert(obj):
    if isinstance(obj, dict):
        if set(obj.keys()) == {"__decimal__"} or "__decimal__" in obj:
            return Decimal(obj["value"])
        return {k: _convert(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert(v) for v in obj]
    return obj

def _serialize(obj):
    if isinstance(obj, Decimal):
        return {"__decimal__": True, "value": format(obj, "f")}
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serialize(v) for v in obj]
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    raise TypeError(type(obj))

req = json.loads(sys.stdin.read())
mod = importlib.import_module(req["module"])
fn = getattr(mod, req["function"])
args = _convert(req.get("kwargs") or {})
out = fn(**args)
if isinstance(out, tuple):
    out = {"__tuple__": [_serialize(x) for x in out]}
else:
    out = _serialize(out)
print(json.dumps(out))
"""