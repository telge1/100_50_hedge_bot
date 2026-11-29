"""Evaluate-sealed mode: verify hashes then attach optional outcomes (never mutates sealed payloads)."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sealed_dir(sealed_dir: Path) -> dict[str, Any]:
    manifest_path = sealed_dir / "phase_a_manifest.json"
    hashes_path = sealed_dir / "phase_a_hashes.json"
    if not manifest_path.is_file() or not hashes_path.is_file():
        return {"pass": False, "reason": "missing manifest or hashes"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = json.loads(hashes_path.read_text(encoding="utf-8"))
    actual = {}
    mismatches = []
    for f in manifest.get("files", []):
        p = sealed_dir / f
        if not p.is_file():
            mismatches.append({"file": f, "error": "missing"})
            continue
        actual[f] = _sha_file(p)
        if actual[f] != expected.get(f):
            mismatches.append({"file": f, "expected": expected.get(f), "actual": actual[f]})
    return {
        "pass": len(mismatches) == 0,
        "expected": expected,
        "actual": actual,
        "mismatches": mismatches,
    }


def evaluate_with_outcomes(sealed_dir: Path, outcomes_csv: Path | None) -> dict[str, Any]:
    verify = verify_sealed_dir(sealed_dir)
    result: dict[str, Any] = {"seal_verify": verify, "outcomes": None}
    if not verify["pass"]:
        result["pass"] = False
        return result
    if outcomes_csv and outcomes_csv.is_file():
        with outcomes_csv.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        result["outcomes"] = {"path": str(outcomes_csv), "row_count": len(rows)}
    else:
        result["outcomes"] = {"path": None, "row_count": 0}
    result["pass"] = True
    result["note"] = "Sealed payloads unchanged; outcomes are read-only attachment"
    return result
