# HLM P1G-D — Failed Entry Recovery & State-Aware Dedup

**Status:** `HLM_P1GD_FAILED_ENTRY_RECOVERY_DEDUP_PASS`

## 1. Production recovery (baee881d)

| Check | Result |
|-------|--------|
| Exchange long/short | 0 / 0 |
| Open orders | 0 (0 setup-scoped) |
| Orphan mapping | `live-entry` ohne `order_id`, `DEFINITIVELY_REJECTED` |
| Backup | `backups/pre_p1gd_orphan_entry_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261203T193233Z` |
| Action | `order_map` geleert; `recovered_entry_mapping` in Session + Audit `orphan_entry_mapping_recovered` |
| `entry_cancelled` | **nicht** gesetzt (keine fiktive Storno) |

## 2. Code

| Module | Role |
|--------|------|
| `hlm_live_entry_dedup_v1.py` | State-aware START gates + prune failed mapping |
| `hlm_live_orphan_entry_recovery_v1.py` | Controlled orphan recovery API |
| `hlm_live_real_session_v1.py` | Dedup vor Submit; keine Orphan-Maps nach lokalem Fail |
| `hlm_hedge_manager_v1.js` | Panel: `reason` + `execution_stage` |

## 3. Tests

`test_hlm_p1gd_entry_dedup_recovery_v1.py` + P1G-B/C suites green (no live writes).

## 4. Deploy

Production restart **not** performed in this pass — code on disk + recovery applied; operator restart `dashboard.service` when ready.