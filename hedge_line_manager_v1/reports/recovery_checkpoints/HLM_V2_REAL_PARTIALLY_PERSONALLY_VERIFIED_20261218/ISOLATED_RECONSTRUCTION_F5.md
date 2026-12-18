# F5 — Isolated reconstruction verification

**Timestamp:** 2026-12-18T09:25:10Z  
**Source tree:** `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z/source`  
**Reconstruct root:** `/tmp/hlm-v2-real-partially-verified-reconstruct-20261218T092510Z`  
**Utility self-test:** `/tmp/hlm-v2-recovery-utility-selftest`

## Procedure

```bash
rsync -a "$BK/source/" "$RECON/"
( cd "$RECON" && sha256sum -c "$BK/manifests/source_post.sha256" )
```

## Result

| Check | Outcome |
|-------|---------|
| Files verified | **1038** OK |
| FAILED lines | **0** |
| Unexpected files | Not scanned (manifest-only closure) |
| Dependency omissions | None within defined 1038-file closure |
| Trading app started | **No** |
| Bybit connection | **No** |
| Production touched | **No** |

Log: `/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z/docs/isolated_reconstruct_verify.log`

## Recovery utility dry-run

```json
"production_verify": {"ok": 1038, "missing": 0, "mismatches": 0},
"payload_verify": {"ok": 1038, "missing": 0, "mismatches": 0},
"dry_run_restore_file_count": 1038
```

`--apply-target` self-test: **1038 restored, verify_ok=1038**.