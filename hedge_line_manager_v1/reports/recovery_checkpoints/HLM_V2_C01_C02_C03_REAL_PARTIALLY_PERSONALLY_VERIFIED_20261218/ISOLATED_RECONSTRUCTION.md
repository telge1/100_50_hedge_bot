# Phase 5 — Isolated reconstruction

**UTC:** 2026-12-18T121744Z  
**Utility:** `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` (unchanged)  
**Source backup:** `/home/telgenbuescher/backups/hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z`  
**Target directory:** `/tmp/hlm_c01c02c03_reconstruct_20261218T121744Z`

## Command

```bash
BACKUP=/home/telgenbuescher/backups/hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z
TARGET=/tmp/hlm_c01c02c03_reconstruct_20261218T121744Z
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py \
  --source-backup "$BACKUP" \
  --target-root "$TARGET" \
  --apply-target \
  --json
```

## Results

| Metric | Value |
|--------|------:|
| Manifest entries | 1038 |
| `production_verify.ok` | 1038 |
| `production_verify.mismatches` | 0 |
| `payload_verify.ok` | 1038 |
| Restored to target | 1038 |
| Post-restore target vs manifest | 1038 PASS |

No production service was started. No exchange-connected process was launched.

## C01–C03 hash confirmation (production manifest)

| Path | Expected | Status |
|------|----------|--------|
| `dashboard/research_charts/workspace_session.py` | `0ad7bcdd…cc5a2` | OK |
| `dashboard/static/js/research/research_charts.js` | `e12a754f…1e56c` | OK |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `d953cc4d…06c6d` | OK |