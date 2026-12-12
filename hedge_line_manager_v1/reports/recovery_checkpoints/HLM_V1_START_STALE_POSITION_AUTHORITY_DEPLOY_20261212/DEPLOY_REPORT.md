# HLM V1 — Stale Position Authority deploy (disarmed)

**Date:** 2026-12-12  
**Unified development commit:** `43d5a110a9f29c59fc1fedb7823039c84489ab0a`  
**Base:** `9613de27` (+ prior unified production stack `e985c39f` on disk)

## Branch / port correction

| Item | Value |
|------|--------|
| Authoritative branch | `feature/hlm-unified-direction-integration-v1` |
| Pre-change tag | `recovery-pre-hlm-unified-clean-start-stale-position-authority-20261212T1000Z` → `9613de27` |
| Post-correction tag | `recovery-hlm-unified-clean-start-stale-position-authority-20261212T1005Z` → `43d5a110` |
| Rejected commit (wrong branch) | `ae8f82d9` on `hlm-real-chart-sync-long-exit-cleanup` (not deployed as branch tip) |

**Diff scope vs `9613de27`:** generation-aligned Position Authority resolve, REST preflight ingest before clean-start gate, trace wrapper PA resolution, test + checkpoint docs only (no unified WS/accounting/coordinator changes).

## Pre-deploy exchange (REST read-only)

| Check | Result |
|-------|--------|
| DOGEUSDT long | **0** (explicit size rows) |
| DOGEUSDT short | **0** |
| Open / conditional orders | **0** |
| Pending entry / autonomous opens | session `real_session_active=false`, `entry_submit_status=ENTRY_POSITION_FLAT_RECONCILED` |

## Accounting assessment (read-only)

| Evidence | tg19 session | Durable worker ledger |
|----------|--------------|------------------------|
| `trade_generation` | **19** | **19** |
| `fills` | — | **[]** |
| Ledger long / short | — | **0 / 0** |
| Embedded PA (tg18 artifact) | `accounting_long_mismatch`, LONG 500 | **retired generation — not current ledger exposure** |

**Simulated (corrected modules, in-memory copy of persisted session, exchange flat):**

- `assess_automatic_clean_start_before_real_trade` → **ok**, PA ingested tg19 `CONFIRMED_FLAT` / qty 0
- `reconcile_stale_worker_accounting_before_new_entry` → **ok**, `reason=ledger_clean`, `recorded_trade_generation=19`

**Conclusion:** No genuine unresolved **current-generation** accounting deficit blocks START after this deploy. Historical tg18 PA/embed conflicts are not bypassed when explicitly injected at the gate (tests case D).

## Runtime files deployed

| File | SHA256 |
|------|--------|
| `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py` | `8a1efd43fa8b314d2cee1461fd763f67380d1624742b7c1b1f9f0b3800cd8a13` |
| `dashboard/research_charts/hlm_live_real_clean_start_v1.py` | `b8af8d11e32368ab334891e37a83807f7a41f555704bfbeacf494986d4403682` |

**Prior unified production hashes (2026-12-11 manifest):**  
`41b59b02608769fb13f659fb1a27f449b4ead0a92a700dccd8ac80bcd53ec307` (flat reconcile),  
`8f5473cc91bf7b28ab55bfa61c96b198e62780dfb3bbabea30d419d7e4ed77a6` (clean start).

## Procedure

1. Installed `zz-hlm-unified-controlled-deploy-disarm.conf` (REAL writes OFF, observe-only autonomous).
2. `systemctl --user stop dashboard.service` (worker stopped with process).
3. Copied two modules from unified worktree @ `43d5a110`.
4. Verified SHA256 on live paths.
5. `systemctl --user daemon-reload && systemctl --user restart dashboard.service`.

**Ports 3001 / 3002:** unchanged (separate PIDs).

## Post-deploy verification

| Check | Result |
|-------|--------|
| `systemctl --user is-active` | **active** |
| **MainPID** | **761320** |
| `:3000` listener | PID **761320** only |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` | **0** |
| `HLM_LIVE_USER_REAL_ARMED` | **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| `HLM_EXECUTION_TRACE_MODE` | **FULL** |
| `HLM_TRADE_COORDINATOR_ENFORCEMENT` | **1** |
| `HLM_WS_FAST_EXECUTION_ENABLED` | **0** (3-topic subscribe: position, order, execution.linear) |
| Journal order-create patterns (since restart) | **none observed** |
| Focused tests (unified @ `43d5a110`) | **21 passed** |

### Private WS readiness

With **no** active/pending REAL session, canonical **READY** requires in-process `POST /api/research/hlm/private-ws/ensure` (operator panel / authenticated API). Persisted `private_ws_readiness.overall` was **NOT_READY** immediately after restart (**expected** until panel ensure). **Do not** run subprocess `ensure_private_ws` alongside production (competing WS client — caused transient disconnect earlier).

Operator: open HLM panel once to complete READY verification (three subscribed topics under fast-exec OFF).

## REAL execution

**Disarmed.** Separate operator authorization required to remove `zz-hlm-unified-controlled-deploy-disarm.conf` and re-arm REAL flags.

**No automatic START. No manual session edit.**