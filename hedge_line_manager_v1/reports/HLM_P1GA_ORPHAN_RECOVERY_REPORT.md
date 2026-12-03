# HLM P1G-A — Orphan Session Recovery & Test Isolation

**Status:** `HLM_P1GA_ORPHAN_RECOVERED_TEST_ISOLATION_PASS`  
**UTC:** `2026-12-03T19:01:05Z`

## Pre-recovery checks

| Check | Result |
|-------|--------|
| Bybit long / short | flat `(None, None)` |
| Open orders | **0** |
| Conditional (open) | **0** |
| HLM worker processes | none observed |
| Pytest origin | Audit guard path `/tmp/pytest-of-telgenbuescher/pytest-928/test_stale_blocks_real_start0/...` → `test_stale_blocks_real_start` |

## Recovery (orphan only)

| Field | Value |
|-------|-------|
| **live_setup_id** | `hlm-dogeusdt-621beba0-live` |
| **Backup** | `hlm_live_real_exec_v1/backups/pre_p1ga_orphan_recover_DOGEUSDT_hlm-dogeusdt-621beba0-live_real_exec.json.2026-12-03T190105Z` |
| **Change** | `real_session_active` → `false` |
| **recovered_at** | `2026-12-03T19:01:05Z` |
| **recovered_by** | `operator_p1ga_orphan_recovery` |
| **recovery_note** | `orphan_session_recovered (pytest test_stale_blocks_real_start leak; exchange flat)` |
| **Audit** | Appended `orphan_real_session_recovered` to `DOGEUSDT_hlm-dogeusdt-621beba0-live_real_audit.jsonl` |

## Produktive Session unverändert

SHA256 before = after:

| File | SHA256 |
|------|--------|
| `DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` | `517726d26ccef14e90a05c92018ce03bc850820ca4e9f8cccc3852370f31180a` |
| `DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` | `d3560eac892127a032227681429f60625bdb638d756f69dc72e512e15da70f31` |
| `DOGEUSDT_…-manual-sim.json` (SIM Q0=400) | `21569081785c574c2d3dcc73c32e3430ae6d4f99c3aa52dfd58fe93e46824262` |

## Order Lab (post-recovery)

`exchange_blocked("DOGEUSDT")` → `blocked: false`, `active_sessions: []`.

## Test isolation (code)

- `hlm_test_isolation_v1.py` — `apply_hlm_test_isolation`, fail-closed `assert_hlm_state_write_allowed`
- Guards on `save_real_session`, `save_preview`, `append_audit_event`
- `tests/conftest.py` autouse routes REAL/preview/sim/audit to `tmp_path`
- `test_hlm_p1ga_test_isolation_v1.py`

## Other artifacts (documented, not removed)

| Path | Note |
|------|------|
| `621beba0` orphan exec | Recovered (`active: false`); no matching preview |
| `backups/pre_recover_*baee881d*` | Historical TEST-02 backup (`active: true` in backup only) |
| `hlm_live_real_audit_v1/backups/HLM-REAL-TEST-03_20261203/*` | Lab recovery checkpoint copies |
| `spread_hlm_live_dev/.../hlm-doge-live` | Separate repo tree; **not** read by Order Lab default path |

## Limits respected

No exchange writes, no production restart, no chart/SIM/price/pool changes.