# HLM V1 SHORT PRIMARY — S2 Direction Foundation Report

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S2_DIRECTION_FOUNDATION_VERIFIED`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-p6-short-s2-dev`  
**Branch:** `feature/hlm-short-s2-v1`  
**Base revision:** `10c4606143e6f1401c76aeabeafed04cce6a7e35`  
**Pre-S2 recovery tag:** `recovery-pre-hlm-short-s2-direction-foundation-20261211T1018Z` → `10c46061` (on `origin`)

Production (read-only, unchanged by this task):

| Check | Result |
| --- | --- |
| Deployed candidate peel | `7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd` |
| `dashboard/research_charts` file SHA vs `7f501e54` | **761 paths compared, 0 mismatches** |
| MainPID `:3000` | **401294** (expected) |
| `/api/health` | **200** |
| Cooperative yield module on production tree | **absent** |
| Frozen baseline tag peel | `0bc512921e5fec1934159dabde467fc3e5766864` |
| Bybit writes from this task | **0** |
| Production restart / deploy | **none** |

---

## 1. DirectionConfig implementation

**Module:** `dashboard/research_charts/hlm_direction_config_v1.py`

- Frozen `DirectionProfile` for LONG and SHORT primary with Bybit idx 1/2, `Buy`/`Sell` open sides.
- Legacy default: missing metadata → **long**.
- Invalid / conflicting explicit direction → rejected (`PRIMARY_DIRECTION_INVALID`, `PRIMARY_DIRECTION_CONFLICT`); never silent downgrade to executable LONG when SHORT/invalid was requested.
- Trigger helper contracts: initial hedge open, rehedge, close-rest (preparation only; **not** wired to worker/coordinator).

---

## 2. Preview and session metadata contract

- Preview gains `primary_side`, consistent `bias` (`LONG` / `SHORT`), `strategy.primary_side`, and read-only `direction_profile` summary.
- `prepare_live_preview` / `live_prepare` apply and persist direction; `validate_preview_doc` backfills legacy LONG previews in memory.
- `hlm_live_real_store_v1.load_real_session` enriches legacy REAL sessions on read (no migration write).

**Touched modules (only direction scope):**

- `hlm_live_transfer_v1.py`
- `hlm_live_service_v1.py`
- `hlm_live_readiness_v1.py`
- `hlm_live_real_store_v1.py`

---

## 3. Legacy LONG compatibility

- Sessions/previews without `primary_side` behave as **long** (tests: legacy session load, prepare without explicit side).
- `planned_long_qty` unchanged; `planned_primary_qty_from_strategy` reads `planned_long_qty` only.
- Explicit `primary_side=long` prepare: `order_plan` and `strategy` quantity fields match implicit LONG prepare (test).

---

## 4. Direction immutability

- `direction_change_forbidden` blocks direction changes when: active REAL session, pending entry, active hedge lifecycle, or established preview with locked direction.
- Prepare raises `HlmHedgeValidationError` (`PRIMARY_DIRECTION_IMMUTABLE`).

---

## 5. Backend SHORT START blocker

- `SHORT_PRIMARY_NOT_IMPLEMENTED` added via `compute_preview_blockers` for SHORT-primary previews → `ready_for_start=false`.
- `_live_start_impl` returns blocked payload **before** `plan_start` / `execute_start` (no clean-start, no generation advance).
- Tests: API `live_start` on SHORT preview, `actual_exchange_writes=0`, trade_generation unchanged.

---

## 6. Primary position-authority interface

**Module:** `dashboard/research_charts/hlm_position_authority_contract_v1.py`

- LONG → delegates to `resolve_long_position_for_hedge_tick` (unchanged resolver).
- SHORT → fail-closed (`authorized_for_hedge_execution=False`); worker bridge / P3A internals **not** modified.

---

## 7. Zero SHORT execution evidence

- No SHORT order-plan activation, no coordinator write actions, no second worker.
- SHORT metadata previews: `ready_for_start=false`, START API blocked, exchange writes **0** in tests.

---

## 8. Full regression results

| Bundle | Files / scope | Result | Unique tests |
| --- | --- | --- | --- |
| **P3A latency checkpoint** | 14 modules (telemetry, baseline, P2 yield, P3 audit, P3A, clean-start, worker gen, tg8, dynamic BE, order identity, P1HFD×2, P1HFE) | **128 passed**, 0 failed, 72.0s | 128 |
| **Production-compatible LONG / P&L / telemetry** | Above minus P2/P3/P3A latency modules; plus `test_hlm_live_real_open_pnl_v1.py`, `test_hlm_trading_panel_ui_redesign_v1.py`, `test_hlm_cumulative_pnl_format_v1.py` | **90 passed**, 0 failed, 29.1s | 90 (62 not in latency bundle) |
| **S2 new** | `test_hlm_short_primary_s2_direction_foundation_v1.py` | **14 passed**, 0.18s | 14 |

**Note:** Prior checkpoint cited **68** production-regression tests (P2-era subset). This S2 rerun used the expanded production-candidate file set above (**90** collected tests). Overlap with the 128-bundle: **28** tests (telemetry + baseline + shared LONG lifecycle files).

Environment: isolated `HLM_TEST_ISOLATION_ROOT`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, mock readiness; no production credentials path in tests.

---

## 9. Modified files

| File | Role |
| --- | --- |
| `hlm_direction_config_v1.py` | **new** — profiles, validation, immutability, trigger contracts |
| `hlm_position_authority_contract_v1.py` | **new** — LONG delegate / SHORT fail-closed |
| `hlm_live_transfer_v1.py` | direction on full preview build |
| `hlm_live_service_v1.py` | prepare hooks, validate, START gate |
| `hlm_live_readiness_v1.py` | blockers + SHORT gate |
| `hlm_live_real_store_v1.py` | session read enrichment |
| `tests/test_hlm_short_primary_s2_direction_foundation_v1.py` | **new** — S2 suite |
| `research/hlm_real/HLM_V1_SHORT_PRIMARY_S2_DIRECTION_FOUNDATION_REPORT.md` | this report |

---

## 10. P4 integration dependencies

| Area | Overlap risk |
| --- | --- |
| `hlm_live_service_v1.py` | **possible** — P4 may touch start/amend HTTP paths |
| `hlm_live_readiness_v1.py` | low |
| `hlm_live_transfer_v1.py` / preview prepare | low |
| P3A hot path (`hlm_live_real_worker_bridge_v1.py`, `hlm_setup_cooperative_yield_v1.py`, `hlm_position_authority_v1.py`) | **none** (S2 did not edit) |

**Later integration (authorized phase only):** merge `feature/hlm-short-s2-v1` after P4 latency branch stabilizes; resolve `hlm_live_service_v1.py` if both touched; re-run 128 latency + S2 + production-compatible bundles; no merge into production without operator deploy authorization.

---

## 11. Recovery checkpoint and git

| Item | Value |
| --- | --- |
| Recovery tag | `recovery-pre-hlm-short-s2-direction-foundation-20261211T1018Z` |
| Implementation commit | `5bd78d3b16b5dee4e0b9db8c25bd11259d4f0d32` (on `origin/feature/hlm-short-s2-v1`) |

---

## 12. Remaining limitations (S2 scope stop)

- SHORT execution, worker resolver activation, DL-006/007 SHORT geometry, tradeable BE direction rounding, fee-aware exposure → **deferred S3–S5**.
- SHORT previews still use `planned_long_qty` field name for primary quantity (semantic alias deferred).
- UI SHORT START restriction unchanged (sessionStorage); backend blocker added for API bypass.
- No S3 implementation in this phase.

**STOP — await explicit authorization for S3.**