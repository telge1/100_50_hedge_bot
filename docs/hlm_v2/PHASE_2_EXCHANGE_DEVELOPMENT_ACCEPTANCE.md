# Phase 2 — Exchange development acceptance (REST + WebSocket)

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Acceptance doc checkpoint:** (this commit)  
**Last verified exchange implementation:** `7aa694aba2a18872c2ab02402fab8edf7727ddef` (Phase 2b.7 public market price interface)

## Scope

This document closes **Phase 2 exchange read interfaces** (REST 2a.1–2a.8, private WS 2b.1–2b.6, public market price 2b.7) for **development acceptance** ahead of **Central Execution migration** (Phase 2c+, not started here).

**In scope:** consolidation of architecture, direction neutrality, production blockers, and authoritative write-path pointers.  
**Out of scope:** Central Execution implementation, production cutover, :3000 deploy, REAL arming, TG25 changes, pool runtime changes, live exchange writes.

## Phase verification evidence (reviewed)

| Slice | Document | Verdict (dev) |
|-------|----------|---------------|
| REST 2a.1–2a.8 | `PHASE_2A1_REST_PORT_VERIFICATION.md` … `PHASE_2A8_REST_FINAL_ACCEPTANCE.md` | `HLM_MODULAR_V2_REST_DEV_ACCEPTED_FOR_WEBSOCKET_MIGRATION` |
| Private WS 2b.1 | `PHASE_2B1_PRIVATE_WEBSOCKET_LIFECYCLE_VERIFICATION.md` | lifecycle dev verified |
| Private WS 2b.2 | `PHASE_2B2_POSITION_ORDER_EVENT_NORMALIZATION_VERIFICATION.md` | normalization dev verified |
| Private WS 2b.3 | `PHASE_2B3_PRIVATE_WS_RECONNECT_RECOVERY_VERIFICATION.md` | reconnect + REST recovery dev verified |
| Private WS 2b.4 | `PHASE_2B4_PRIVATE_WS_CONTINUOUS_RUNTIME_VERIFICATION.md` | continuous runtime dev verified |
| Private WS 2b.5 | `PHASE_2B5_WS_REST_CONFIRMATION_VERIFICATION.md` | `HLM_MODULAR_V2_PHASE2B5_WS_REST_CONFIRMATION_DEV_VERIFIED` |
| Private WS 2b.6 | `PHASE_2B6_PRIVATE_WS_REST_WORKER_INTEGRATION_VERIFICATION.md` | `HLM_MODULAR_V2_PHASE2B6_PRIVATE_WS_REST_WORKER_INTEGRATION_DEV_VERIFIED` |
| Public price 2b.7 | `PHASE_2B7_PUBLIC_MARKET_PRICE_INTERFACE_VERIFICATION.md` | `HLM_MODULAR_V2_PHASE2B7_PUBLIC_MARKET_PRICE_INTERFACE_DEV_VERIFIED` |

Ownership references: `REST_INTERFACE_OWNERSHIP.md`, `WEBSOCKET_INTERFACE_OWNERSHIP.md`, `DIRECTION_SUPPORT_CONTRACT.md`.

## Established exchange architecture (confirmed)

### Private WebSocket

| Rule | Implementation / note |
|------|------------------------|
| **One private connection** (V2 dev profile) | `src/hlm/exchange/bybit/websocket/private/` — lifecycle, transport, reconnect orchestrator |
| **Topics: `position.linear`, `order.linear` only** | `V2_HLM_SUBSCRIPTION_TOPICS`; no wallet, no execution WS in V2 profile |
| **Notifications are non-authoritative** | Typed normalization → evidence; no trading actions from WS alone |
| **WS event → fresh REST confirmation** | `WsRestConfirmationCoordinator` + injectable `RestRecoveryPort`; production adapter path: `SnapshotComposeRestRecoveryPort` (`rest/snapshot_recovery_port.py`) |
| **Isolated worker harness** | `IsolatedPrivateWsRestWorkerHarness`; default **OFF** (`HLM_V2_ISOLATED_PRIVATE_WS_WORKER`) |

**Production (unchanged):** `hlm_worker_ws_v1` / `hlm_private_ws_service_v1` still own the live connection; legacy profile still includes **`execution.linear`** (+ optional fast) for fill wake — **not removed** in Phase 2b.

### REST read path

| Rule | Implementation / note |
|------|------------------------|
| **Modular orchestration** | `BybitRestSnapshotPort`, `snapshot_compose.py`, `pagination.py`, `normalize.py` |
| **Bundle cutover (dev)** | `hlm_v2_exchange_bundle_cutover_v1` + `consumer_safe_bundle_read_error` on authoritative V2 path (2a.8) |
| **HTTP/signing authority** | `hlm_bybit_readonly_v1` + pools OM (not duplicated in `strategy/*`) |
| **No strategy → exchange imports** | Enforced via architecture import graph |

### Public market price

| Rule | Implementation / note |
|------|------------------------|
| **Reuse existing public price source** | `RestTickerPublicMarketPriceAdapter` — REST ticker transport; **no new public WS** for HLM trading prices |
| **Pool / chart public WS** | Unchanged; not a second HLM trading collector (`LEG-024`) |
| **Freshness on snapshot** | `MarketPriceSnapshot` age fields; policy for production cutover listed under blockers |

### Duplication guard

- No duplicate exchange HTTP clients in `src/hlm/exchange` for the read slices verified above.
- No new parallel market-data collector for HLM trading; ticker adapter delegates to existing readonly transport.
- Wallet / execution list reads remain on legacy OM paths until Central Execution and pagination cutover.

## LONG / SHORT direction neutrality (exchange interfaces)

| Area | Neutrality |
|------|------------|
| REST position / open-order models | Side-agnostic rows; hedge vs primary distinguished via session `DirectionProfile` / `positionIdx`, not hard-coded LONG |
| WS position/order normalization | Tests cover LONG/SHORT mirror cases (`PHASE_2B2`, `2b.5` confirmation tests) |
| WS→REST confirmation | `WsRestConfirmationSession` binds `primary_side`; logs `DirectionProfile` positionIdx |
| Public market price | Symbol-scoped; no primary-side branch in port |
| Strategy calculators | **Out of exchange slice** — parity accepted separately; **SHORT REAL START still blocked** (`SHORT_PRIMARY_NOT_IMPLEMENTED`, coordinator allowlists) — **unchanged** |

Exchange read/notify paths do not embed LONG-only trading assumptions. Execution authorization and coordinator gates remain legacy and continue to enforce SHORT REAL blockers.

## Production blockers (explicit checklist)

Development acceptance **does not** clear these. All must be addressed (or explicitly waived by operator) before production exchange cutover or worker arm.

| # | Blocker | Source / detail |
|---|---------|----------------|
| P1 | **Transport cursor pagination** | `LegacyReadonlyBybitTransport` single-page; OM cursor not exposed through dashboard transport — multi-page open orders / history parity |
| P2 | **Legacy readiness fail-closed gaps** | Shared `build_readiness` / `hlm_live_readiness_v1`: empty `order_rows` when `open_orders.ok is False` without `read_error`; position legs empty on failed read — document in 2a.8; **no shared `build_readiness` edit** without operator approval |
| P3 | **Production REST freshness + cache** | Preview coalesce `hlm_bybit_read_coalesce_v1`; authoritative bundle TTL; production `RestRecoveryPort` must not rely on stale preview bundle alone |
| P4 | **Legacy execution-topic dependencies** | Fill wake, fast path, accounting rows from `execution.linear` / `execution.fast.linear` — still production WS; REST-backed migration deferred to post–Central Execution / worker cutover |
| P5 | **Worker cutover** | Production `hlm_autonomous_worker_v1` + `HlmWorkerWsClient` not switched to V2 private stack; isolated harness only |
| P6 | **Market price age / freshness policy** | Typed freshness in V2 port; production policy (max age, fallback to REST vs pool) not armed on :3000 |
| P7 | **Observability + resource lifecycle** | `ComponentId.EXCHANGE_REST` / `WEBSOCKET_PRIVATE` file logs; connection generation, reconnect limits, jitter default 0 in tests — production tuning and readiness bridge to `hlm_private_ws_readiness_v1` incomplete |
| P8 | **Bundle / flag production enable** | `HLM_V2_BYBIT_REST_PORT` / cutover flag not enabled on production :3000; no personal REAL re-verify on V2 exchange path |
| P9 | **Protected pool runtime** | Tag `stable-pool-runtime-browser-verified-20261202` — no pool load path changes as part of exchange acceptance |

## Central Execution — authoritative modules (next phase pointers)

**Do not migrate in this checkpoint.** Existing production write chain remains authoritative:

| Responsibility | Authoritative module (legacy) | Notes |
|----------------|------------------------------|--------|
| Exchange write egress | `dashboard/research_charts/hlm_live_real_execution_v1.py` (`HlmLiveRealExecutor`) | Single REAL dispatch surface; architecture forbidden import from `src/hlm` except future bridge |
| Prepared order dispatch | `dashboard/research_charts/hlm_central_order_ops_bridge_v1.py` | `dispatch_prepared_order`, trading-stop prep |
| Payload / prepare contracts | `dashboard/research_charts/hlm_central_order_engine_v1.py` | Conditional / central prepare shapes |
| REST order transport + identity | `dashboard/research_charts/hlm_canonical_order_manager_v1.py` | `load_canonical_order_manager` → pools `BybitOrderManager` |
| V2 target (placeholder) | `src/hlm/execution/` | `component_map.yaml` → `OrderExecutionManager`; README TBD over executor |

Guards unchanged: `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, coordinator enforcement, trade-generation sync, SHORT REAL blockers, frozen personal REAL baseline `0bc51292` / integration lineage rules on canonical branch.

## Development acceptance vs production readiness

| | Development acceptance (this doc) | Production readiness |
|--|-----------------------------------|----------------------|
| **Meaning** | Modular REST + WS read/notify slices are implemented, tested, and architecturally bounded for Central Execution planning | Live :3000 worker uses V2 stack with fail-closed readiness, pagination, cache, and operator-verified REAL |
| **Worker / WS** | V2 profile + harness; legacy still authoritative | Worker cutover + execution-topic strategy resolved |
| **REST bundle** | Cutover + consumer-safe `read_error` on dev flag path | Flag on production + readiness proofs |
| **REAL / deploy** | No arming, no restart, no byte-deploy | Explicit operator deploy + regression + exchange flat |

## Regression gates (mandatory, single run)

Environment: `POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot`; legacy gates from `dashboard/` with canonical `PYTHONPATH` per `KNOWN_LEGACY_REGRESSION_BASELINE.md`.

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **332 passed** |
| Legacy 62 modules + gate 49 (with `src` on `PYTHONPATH`) | **111 passed** |
| Legacy 62 modules (dashboard `PYTHONPATH`, no `src`) | **62 passed** |

## Acceptance verdict

### `HLM_MODULAR_V2_EXCHANGE_DEV_ACCEPTED_FOR_CENTRAL_EXECUTION_MIGRATION`

Phase 2 **exchange read and notification interfaces** are accepted for **development** continuation into **Central Execution migration** planning and implementation (separate authorized slice).

**STOP:** No Central Execution code, no production deployment, no dashboard :3000 restart, no exchange writes, no REAL activation, no TG25 changes, no protected pool changes in this acceptance step.