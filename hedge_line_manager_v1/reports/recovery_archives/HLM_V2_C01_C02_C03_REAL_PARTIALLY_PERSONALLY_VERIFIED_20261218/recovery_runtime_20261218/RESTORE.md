# HLM V2 C01+C02+C03 — partially personally verified production runtime (2026-12-18)

Independent embedded recovery archive: **1038** exact production source files including corrections **C01**, **C02**, **C03**.

Not a claim of full global functional verification. See `docs/FUNCTIONAL_VERIFICATION_SCOPE.md`.

## Verify bytes (mandatory before any restore)

```bash
ARCHIVE_ROOT="$(dirname "$(dirname "$(realpath "$0")")")/recovery_runtime_20261218"
cd "$ARCHIVE_ROOT/source"
sha256sum -c ../manifests/source_post.sha256
```

Expect **1038** OK, zero failures.

## Permission metadata

Restore using `metadata/file_modes.tsv` (`relpath` + `mode_octal`) when applying bytes to a runtime tree.

## Configuration

Use `docs/RUNTIME_CONFIGURATION_SANITIZED.md` (flag names only). Full systemd drop-ins are **not** in Git — restore from operator-protected local backup with secrets handled separately. Default to **DISARMED** REAL flags unless explicitly re-armed with exchange verification.

## Environment / dependencies

- `metadata/python_version.txt`
- `metadata/pip_freeze.txt`

## Production restore

See `docs/RECOVERY_RUNBOOK.md`. Requires separate operator approval. Never restore `user_data` session, order-map, or trade-generation state from archives.

## Checkpoint (Git)

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/`

**Tag:** `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`

## Independence

This archive is **self-contained**. It does not require an older recovery archive or checkout of normal repository `dashboard/` paths at any Git commit.