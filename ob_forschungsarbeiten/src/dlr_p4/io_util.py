"""Atomic files, hashes and the process memory reading."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def dumps(payload: dict) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def atomic_write_json(path: Path, payload: dict) -> None:
    atomic_write_text(path, dumps(payload))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def rss_bytes() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    return 0


def tree_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def write_table(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        pq.write_table(pa.table({"empty": []}), path)
        return
    columns: dict[str, list] = {key: [] for key in rows[0]}
    for row in rows:
        for key in columns:
            columns[key].append(row.get(key))
    out = {}
    for key, values in columns.items():
        sample = next((item for item in values if item is not None), None)
        if isinstance(sample, str):
            out[key] = ["" if item is None else item for item in values]
        else:
            out[key] = [np.nan if item is None else float(item) for item in values]
    pq.write_table(pa.table(out), path)


def read_table(path: Path) -> list[dict]:
    table = pq.read_table(path)
    names = table.column_names
    columns = [table.column(name).to_pylist() for name in names]
    rows = []
    for i in range(table.num_rows):
        row = {}
        for name, values in zip(names, columns):
            value = values[i]
            if isinstance(value, float) and np.isnan(value):
                value = None
            row[name] = value
        rows.append(row)
    return rows
