#!/usr/bin/env python3
"""HLM V2 frozen baseline recovery utility (dry-run default).

Never mutates production unless explicitly passed --apply-production together with
--production-approval-file (operator JSON). This assignment does not authorize execution
against production.

Reads:
  - SOURCE_PAYLOAD_REFERENCE.txt or --source-backup
  - manifests/source_post.sha256
  - optional config manifest under config/systemd/

Phases: identify → verify manifests → dry-run file list → (optional) pre-restore snapshot → restore bytes.
Does not restore user_data, sessions, drawings, order maps, or trade_generation state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DEFAULT_SOURCE_BACKUP = Path(
    "/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z"
)
DEFAULT_FREEZE_ROOT = Path(
    "/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z"
)
DEFAULT_PRODUCTION_ROOT = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")


@dataclass(frozen=True)
class ManifestEntry:
    sha256: str
    relpath: str


def _parse_sha256_manifest(path: Path) -> list[ManifestEntry]:
    out: list[ManifestEntry] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, relpath = parts[0], parts[1].strip()
        if len(digest) == 64:
            out.append(ManifestEntry(digest, relpath))
    return out


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_source_backup(args: argparse.Namespace) -> Path:
    if args.source_backup:
        return Path(args.source_backup).resolve()
    ref = DEFAULT_FREEZE_ROOT / "SOURCE_PAYLOAD_REFERENCE.txt"
    if ref.is_file():
        p = Path(ref.read_text(encoding="utf-8").strip().splitlines()[0])
        if p.is_dir():
            return p.resolve()
    return DEFAULT_SOURCE_BACKUP.resolve()


def load_manifest(source_backup: Path) -> list[ManifestEntry]:
    manifest = source_backup / "manifests" / "source_post.sha256"
    if not manifest.is_file():
        raise FileNotFoundError(f"Missing manifest: {manifest}")
    return _parse_sha256_manifest(manifest)


def verify_manifest_against_tree(
    entries: Iterable[ManifestEntry], root: Path, *, label: str
) -> tuple[int, int, list[str]]:
    ok = 0
    missing = 0
    bad: list[str] = []
    for e in entries:
        fp = root / e.relpath
        if not fp.is_file():
            missing += 1
            bad.append(f"MISSING [{label}] {e.relpath}")
            continue
        got = _file_sha256(fp)
        if got != e.sha256:
            bad.append(f"HASH_MISMATCH [{label}] {e.relpath} expected={e.sha256} got={got}")
        else:
            ok += 1
    return ok, missing, bad


def main() -> int:
    parser = argparse.ArgumentParser(description="HLM V2 frozen baseline recovery (dry-run default)")
    parser.add_argument("--source-backup", type=Path, help="Chart recovery backup root (source/ + manifests/)")
    parser.add_argument("--freeze-root", type=Path, default=DEFAULT_FREEZE_ROOT, help="Freeze metadata root")
    parser.add_argument("--production-root", type=Path, default=DEFAULT_PRODUCTION_ROOT)
    parser.add_argument("--target-root", type=Path, help="Isolated restore target (required for --apply-target)")
    parser.add_argument("--apply-target", action="store_true", help="Restore bytes to --target-root only")
    parser.add_argument("--apply-production", action="store_true", help="FORBIDDEN without approval file")
    parser.add_argument("--production-approval-file", type=Path, help="Operator approval JSON path")
    parser.add_argument("--pre-restore-snapshot", type=Path, help="Directory to write pre-restore SHA256 manifest")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable summary")
    args = parser.parse_args()

    if args.apply_production:
        if not args.production_approval_file or not args.production_approval_file.is_file():
            print("REFUSED: --apply-production requires existing --production-approval-file", file=sys.stderr)
            return 2
        print("REFUSED: production apply is not implemented in this utility revision; use operator byte-deploy procedure.", file=sys.stderr)
        return 2

    source_backup = resolve_source_backup(args)
    source_tree = source_backup / "source"
    entries = load_manifest(source_backup)

    prod_ok, prod_miss, prod_bad = verify_manifest_against_tree(entries, args.production_root, label="production")
    payload_ok, payload_miss, payload_bad = verify_manifest_against_tree(entries, source_tree, label="payload")

    plan_paths = [e.relpath for e in entries if (source_tree / e.relpath).is_file()]

    summary = {
        "source_backup": str(source_backup),
        "freeze_root": str(args.freeze_root.resolve()),
        "production_root": str(args.production_root.resolve()),
        "manifest_entries": len(entries),
        "production_verify": {"ok": prod_ok, "missing": prod_miss, "mismatches": len(prod_bad)},
        "payload_verify": {"ok": payload_ok, "missing": payload_miss, "mismatches": len(payload_bad)},
        "dry_run_restore_file_count": len(plan_paths),
        "disarmed_restore_note": (
            "Restore application config with DISARM drop-ins before any REAL reactivation; "
            "never restore live session state from this payload."
        ),
    }

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print("HLM V2 frozen baseline recovery — DRY RUN")
        print(json.dumps(summary, indent=2))
        if prod_bad:
            print("\nProduction issues (first 20):", file=sys.stderr)
            for line in prod_bad[:20]:
                print(line, file=sys.stderr)
        if payload_bad:
            print("\nPayload issues (first 20):", file=sys.stderr)
            for line in payload_bad[:20]:
                print(line, file=sys.stderr)
        print(f"\nDry-run would restore {len(plan_paths)} files from {source_tree} to <target>.")
        print("Sample paths:")
        for p in plan_paths[:15]:
            print(f"  {p}")
        if len(plan_paths) > 15:
            print(f"  ... and {len(plan_paths) - 15} more")

    if args.apply_target:
        if not args.target_root:
            print("REFUSED: --apply-target requires --target-root", file=sys.stderr)
            return 2
        target = args.target_root.resolve()
        target.mkdir(parents=True, exist_ok=True)
        if args.pre_restore_snapshot:
            snap_dir = Path(args.pre_restore_snapshot)
            snap_dir.mkdir(parents=True, exist_ok=True)
            snap_file = snap_dir / "pre_restore_target.sha256"
            lines: list[str] = []
            for e in entries:
                fp = target / e.relpath
                if fp.is_file():
                    lines.append(f"{_file_sha256(fp)}  {e.relpath}")
            snap_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        import shutil

        restored = 0
        for e in entries:
            src = source_tree / e.relpath
            if not src.is_file():
                continue
            dst = target / e.relpath
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            restored += 1
        ok, miss, bad = verify_manifest_against_tree(entries, target, label="target")
        print(f"APPLY_TARGET complete restored={restored} verify_ok={ok} missing={miss} mismatches={len(bad)}")
        if bad:
            return 1
        return 0

    if prod_miss or prod_bad or payload_miss or payload_bad:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())