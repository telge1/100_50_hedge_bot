# HLM V2 — Phase M1B: Data ownership and mutation authority analysis

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**References:** [PHASE_M0](PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md), [PHASE_M1A](PHASE_M1A_CENTRAL_ARCHITECTURE_SIMPLIFICATION_ANALYSIS_20261218.md)  
**Production authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` (recovery tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b6240277`)

**Architecture direction (under review):** Retain productive **`build_central_state_snapshot` / `merge_lifecycle`** and **`evaluate_trade_coordinator`** (+ write gate). Do **not** assume mandatory typed evaluators or `IntegratedTradingExecutionPipeline`. **STOP** — operator approval required for any implementation.

---

## Task 1 — Data ownership inventory

**Legend:** **Auth** = authoritative source; **Mem** = primary in-memory; **Persist** = durable store. **V2 intended** from interface ownership docs; **Actual** from productive code paths.

| Domain | Auth source (actual) | Mem | Persist | Key paths | Productive readers (summary) | Productive writers (summary) | V2 intended vs actual |
|--------|----------------------|-----|---------|-----------|------------------------------|------------------------------|------------------------|
| **Confirmed exchange positions** | Exchange REST / private WS (truth); **normalized** via `hlm_reconcile_positions_normalize_v1` → `hlm.positions.reconcile_normalize` | REST rows in reconcile paths; WS rows in worker | N/A (exchange) | `hlm_bybit_readonly_v1`, `exchange/bybit/*`, worker ingest | PA ingest, executor reconcile, coordinator exposure | Exchange only (HLM reads) | Aligned: exchange truth external |
| **Position authority bundle** | **`src/hlm/positions/confirmed_store._CONFIRMED_STORE`** via `confirmed_runtime.ingest_rest_reconcile` / `ingest_position_hints` | Process-global store keyed by scope | **Projection** on REAL session: `session_doc["position_authority"]` | `confirmed_runtime.py`, `position_authority_integration.py`, `hlm_position_authority_v1` shim | Coordinator `_authority_blocks_writes`, BE auth, flat gates | `ingest_*` → store; `persist_authoritative_position_authority` → session patch | Intended: store authoritative; session is **copy** (docs: TG25 pattern) — **actual matches** |
| **Confirmed exchange orders** | Exchange + **`resolve_order_terminal`** / open-orders fetch | Open-order snapshots per tick; `order_map` on session | Terminal state in session + traces | `hlm_live_order_terminal_v1`, `fetch_worker_open_orders`, OM/history modules | Coordinator (`open_orders`), execution, chart sync | Exchange; HLM updates **bindings** in session `order_map` | V2 reconciliation modules are bodies; **legacy polling authoritative** on prod |
| **Order map** | **REAL session document** `order_map` (logical role → exchange order id / metadata) | Session dict | `{sym}_{setup}_real_exec.json` | `hlm_hedge_execution_v1`, chart sync, entry modules | Hedge execution, coordinator pending checks, snapshot_derive | P1HFG / entry / hedge submit paths mutating `session_doc` before `save_real_session` / `mutate_real_session` | V2 chart port reads; **legacy writers remain authoritative** |
| **Trade accounting (qty, fees, realized)** | **Worker `HlmAccountingState`** (`hlm_setup_ledger_v1` / `hlm.accounting`) replayed from fills; session **`accounting`** field for REAL | Worker setup state; session copy | Worker ledger files under setup + session `accounting` | `hlm_worker_engine_v1`, `hlm_setup_ledger_v1`, `accounting/gate_convergence.py` | Coordinator qty inputs, BE calc, status API | Fill handlers `_persist_fills`, session updates on REAL paths | V2 ledger body modular; **split persist** (3c.2) still dual file layout on prod |
| **Main lifecycle S0–S10** | **Derived** — not independently stored as sole truth | `hlm_main_state` on session (dual-write field) | Same session JSON | `build_central_state_snapshot`, `apply_central_state_snapshot_dual_write` | Coordinator (re-derive each call), UI/status | **Derived write** on every `save_real_session` via persistence port hook | Intended: modular derive; **actual: derived cache on session** |
| **P1HFG substates** | **Session** `hedge_lifecycle_p1hfg` (authoritative mutation target) | Session dict | Session JSON | `hlm_hedge_lifecycle_v1`, P1HFG tick handlers | `merge_lifecycle`, `derive_hlm_main_state`, coordinator | P1HFG modules on fills/submits | `merge_lifecycle` is **read normalizer** only |
| **Pending action / command** | **Session** `pending_intent` | Session | Session JSON | `coordinator_pending_intent.py`, `require_coordinator_write_authorization` | Coordinator gates, finalize on submit | Stage on authorized write; finalize/clear on submit outcome | Aligned with V2 TM design |
| **Trade generation** | **Session** `trade_generation` (monotonic per REAL trade) | Session + worker sync | Session JSON | `hlm_worker_engine_v1`, clean-start/session | Coordinator, PA scope, dedupe keys | `persist_monotonic_session_trade_generation`, clean-start bumps | Worker sync is **safety** (LEG) |
| **REAL session document** | **`persistence/real_session_store.py`** (canonical body) | Loaded dict per request/tick | `HLM_LIVE_REAL_EXEC_DATA_DIR` `*_real_exec.json` | `hlm_live_real_store_v1` shim | Entire REAL stack | **`save_real_session` / `mutate_real_session` / `persist_real_session_patch`** only through store locks | V2 store is **body**; shim is compatibility |
| **Preview document** | **Preview file** per setup (`hlm_live_store_v1`) | In-memory in API handlers | `user_data` preview JSON | `hlm_live_preview_sync_v1`, `hlm_live_store_v1` | Chart UI, coordinator (optional), V2 trading_box compose | `save_preview`, sync merges, drag modules | V2 `preview/service` read model; **legacy still writes** |
| **Action lines** | **Preview** field `action_lines[]` (chart-facing plan) | Preview dict | Preview JSON | `hlm_live_preview_line_lifecycle_v1`, `hlm_live_preview_sync_v1`, chart sync | Browser / `hlm_status`, V2 bridge read | Append/update/remove in preview modules; chart→preview rebuild | 4a V2 writer **optional**; **legacy default** |
| **Prepared orders / order plan** | Preview + session fields (`entry_submit_status`, omap) | Mixed | Preview + session | Entry prepare, conditional prepare | Worker entry paths | Prepare modules (no exchange until arm) | Orchestration legacy |
| **Chart drawings (SIM hlines)** | **Chart session** `drawings` store | Chart RAM | SIM drawing persistence (chart subsystem) | `hlm_live_preview_sync_v1` (`session.drawings`) | Preview build from chart | RESET archives/removes; drag mutates drawings | Legacy owns SIM geometry |
| **Chart overlays (terminal UI)** | **Browser / API payload** (projection) | Built per request | Generally non-persistent (except logged traces) | `workspace_session.py`, `api.py` status | Frontend | Overlay builders read session/preview/WS — **presentation** | C01 delivery path |
| **Trading Box projection** | **Derived HTTP field** `trading_box_v2` | Response dict only | None | `hlm_v2_chart_line_dashboard_integration_v1` → `hlm.chart.dashboard_api_bridge` | Browser | **Read-only compose** when flag on | Aligned: not authoritative state |

**Cross-cutting safety:** `state_revision` + `HlmSessionRevisionStaleError` on patch; per-path file locks in `real_session_store`; coordinator enforcement + economics blocks; `assert_hlm_state_write_allowed` port on persist.

---

## Task 2 — Productive mutation map (LONG-primary)

For each event: **domains written** (session `S`, preview `P`, worker `W`, PA store `PA`, exchange `X`). Multiple writes to same domain called out.

### REAL START

| Step | Mutations | Modules |
|------|-----------|---------|
| Gate / plan | `S`: new/reset session fields, `trade_generation`, clean-start markers, worker gen sync | `hlm_live_real_session_v1`, `hlm_live_real_clean_start_v1`, `HlmLiveRealBridge` |
| Persist | `S`: full document + dual-write `hlm_main_state` on save | `save_real_session` → `real_session_store._save_real_session_locked` |
| Preview | `P`: may rebind/pin (prepare context) | `live_prepare` / start helpers |

**Same-domain notes:** Single session writer path per save (lock). Dual-write runs **once per persist**.

### Primary fill

| Step | Mutations |
|------|-----------|
| WS ingest | `W`: ledger fills; may update worker accounting |
| Session | `S`: accounting, entry flags, `pending_intent` finalize, `order_map`, `hedge_lifecycle_p1hfg` (as applicable) |
| PA | `PA`: hints optional; REST reconcile may update store + `persist_authoritative_position_authority` → `S.position_authority` |
| Persist | `S` via `mutate_real_session` / `save_real_session` |

### Hedge Open / fill

| Step | Mutations |
|------|-----------|
| Decision gate | Read-only coordinator (+ pending stage) |
| Submit | `X`: create order; `S`: lifecycle hedge_state, order_map, pending_intent |
| Post-submit | `S`: dual-write on save; optional `apply_central_state_snapshot_dual_write` in `hlm_hedge_execution_v1` **before** some saves |
| Fill | `S`: lifecycle + accounting + flags; `W`: ledger |

**Same-domain:** `S` may get lifecycle field updates **and** dual-write snapshot fields in one tick — **necessary projection** if both reflect same event; **structural risk** if dual-write runs on stale lifecycle (see Task 3).

### Partial TP create / fill

| Step | Mutations |
|------|-----------|
| Create/amend | `X`; `S`: tp_state, order_map, native amend metadata |
| Chart/preview | `P`: `action_lines` updates (overlay rows) |
| Fill | `S`: tp_state, exchange_lifecycle_confirmations, ledger |

### Close Rest / Re-Hedge create / fill

| Step | Mutations |
|------|-----------|
| Coordination | Coordinator read; `S` lifecycle close_rest / rehedge fields |
| Submit/fill | `X`; `S` lifecycle + order_map + accounting |

### Dynamic BE updates

| Step | Mutations |
|------|-----------|
| Worker publish | `W`: **worker status JSON only** — `combined_be`, `exit_prepare_internal` from `plan_dynamic_be_exit_sync` (**no session**, `order_execution_disabled: True`) |
| Worker bridge tick | Auth: coordinator **read**; optional pending intent; `plan_real_dynamic_exit_sync` → `sync_dynamic_exits_to_real_exchange` → `X` amends |
| Session | `S`: exit leg metadata, pending_intent finalize, dual-write on persist |

**Same-domain:** BE **math** appears in worker status and later in session exit fields — **projection + authoritative session** for executed state.

### Native exchange amendment

| Step | Mutations |
|------|-----------|
| Drag/API | `P` and/or `S` intent; coordinator gate |
| Submit | `X`; confirm modules; `S` order_map / amend flags |
| Persist | `S` |

### Normal confirmed terminal / S10

| Step | Mutations |
|------|-----------|
| Closure | Coordinator + `evaluate_s10_completed_eligibility`; cancel/cleanup actions |
| `S` | main_state via dual-write, trade retirement flags, `pending_intent` cleared |
| `P` | action_lines cleanup (modules) |

### Safe RESET

| Step | Mutations |
|------|-----------|
| Gate | Read PA / flat gate — **no exchange** |
| `P` | discard preview file |
| SIM drawings | archive/remove hlines |
| `S` | REAL session fields reset/archived per reset policy; worker fault clear |
| Persist | `save_real_session` |

*(Manual external closure excluded.)*

---

## Task 3 — Ownership conflicts and classifications

| ID | Finding | Classification |
|----|---------|----------------|
| F1 | `_CONFIRMED_STORE` authoritative; `session.position_authority` updated via `persist_authoritative_position_authority` | **NECESSARY_PROJECTION** |
| F2 | `hlm_main_state` written on save **and** recomputed on every `evaluate_trade_coordinator` call | **NECESSARY_PROJECTION** + **STRUCTURAL_RISK_ONLY** if lifecycle mutated in RAM without persisting before read |
| F3 | `apply_central_state_snapshot_dual_write` on save **and** explicit calls in `hlm_hedge_execution_v1` pre-save | **CONFIRMED_REDUNDANT_MUTATION** (same session fields twice in one path) unless idempotent no-op — evidence: duplicate invocation points |
| F4 | Worker accounting vs session `accounting` | **NECESSARY_PROJECTION** (worker replay) + **LEGACY_COMPATIBILITY_REQUIRED** until single persist path |
| F5 | `plan_dynamic_be_exit_sync` → worker status vs BE execution updating session exit legs | **NECESSARY_PROJECTION** (dashboard) vs **authoritative** post-auth execution — complementary, not duplicate authority |
| F6 | Preview `action_lines` vs SIM `drawings` vs chart sync rebuild | **LEGACY_COMPATIBILITY_REQUIRED** — two sources merged by sync; not duplicate authority if merge rules define precedence |
| F7 | Open orders: exchange truth vs cached worker snapshot | **NECESSARY_SAFETY_MECHANISM** (`open_orders_snapshot_ok`) |
| F8 | Coordinator called at gate **and** at dynamic BE pre-check **and** shadow paths | **NECESSARY_SAFETY_MECHANISM** / **CONFIRMED_REDUNDANT_MUTATION** (read-only re-derive — CPU redundancy, not conflicting writes) |
| F9 | V2 modular bodies behind `hlm_*_v1` shims round-trip | **LEGACY_COMPATIBILITY_REQUIRED** |
| F10 | `CentralStateDerivationEvaluator` / typed TM not on prod | **INSUFFICIENT_EVIDENCE** for conflict — unused |
| F11 | Chart `trading_box_v2` vs preview/session | **NECESSARY_PROJECTION** |

**No CONFIRMED_OWNERSHIP_CONFLICT** found where two writers assert **incompatible authoritative truth** for the same domain with demonstrated production defect in this analysis (per assignment: multiple callers ≠ multiple authorities).

---

## Task 4 — Proposed final ownership model (existing components)

| Domain | Proposed single authority | Component | Boundary | Projections allowed | Legacy shrinkage (after verify) |
|--------|---------------------------|-----------|----------|---------------------|--------------------------------|
| Exchange positions/orders | **Exchange** | External | HLM read-only ingest | PA store, session hints | — |
| Position authority | **`confirmed_store` + ingest APIs** | `hlm.positions.confirmed_runtime` | Only `ingest_rest_reconcile` / `ingest_position_hints` mutate store | `session.position_authority` via `persist_authoritative_position_authority` only | Direct session PA writes outside integration |
| Order map / pending intent | **REAL session** under store lock | `real_session_store` | All mutations via `mutate_*` / locked save | — | Ad-hoc session dict writes without store |
| S0–S10 main state | **Derivation function** | `build_central_state_snapshot` | Never manually set `hlm_main_state` except via `apply_central_state_snapshot_dual_write` on persist | Cached fields on session | Extra pre-save dual_write calls if redundant (F3) |
| P1HFG substates | **Session `hedge_lifecycle_p1hfg`** | P1HFG orchestration modules | Lifecycle writers own mutations | `merge_lifecycle` read view | — |
| Trading decisions | **`evaluate_trade_coordinator`** | `coordinator_evaluate.py` | Read-only; writes via separate authorization | — | Second decision facades |
| Exchange writes | **`HlmLiveRealExecutor`** + per-action orchestration | `execution/real_executor.py` + `hlm_hedge_execution_v1` / live modules | One submit path per action family | — | Parallel pipeline tick |
| Accounting | **Worker ledger replay → session accounting** | `hlm_setup_ledger_v1` / `hlm.accounting` | Fills authoritative | Status snapshots | Split ledger without migration plan |
| Preview / action_lines | **Preview file document** | `hlm_live_store_v1` + line lifecycle | `save_preview` sole durable writer | Chart drawings → preview rebuild | Duplicate line writers without merge contract |
| Trading Box / overlays | **API compose** | `dashboard_api_bridge` / status builders | No durable authority | — | — |
| REAL session blob | **`real_session_store`** | `persistence/real_session_store.py` | File lock + revision | — | `save_real_session` bypass |

**Unresolved dependencies:** PA store vs session patch ordering on concurrent reconcile; preview vs V2 writer suppression flag rollout; worker ledger vs atomic 3c.2 document.

---

## Task 5 — Dynamic break-even authority (complementary split)

| Step | Authority | Path | Overlap? |
|------|-----------|------|----------|
| **Calculation** | `compute_combined_be` | `hlm.strategy.break_even` via `hlm_combined_be_v1` | Shared math |
| **Prepare (no exchange)** | `plan_dynamic_be_exit_sync` | `hlm_exit_sync_v1.py` — sets `order_execution_disabled: True` | Worker/dashboard **projection only** (`hlm_worker_engine_v1._publish_accounting` ~941–966) |
| **Decision (allow action?)** | `evaluate_trade_coordinator` | `hlm_live_real_dynamic_be_authorization_v1._coordinator_allows_dynamic_be` | Read-only |
| **Authorization (write gate)** | `require_coordinator_write_authorization` | Same module ~114–127 when enforcement on | Stages `pending_intent` |
| **Order preparation** | `plan_real_dynamic_exit_sync` | `hlm_live_real_exit_lifecycle_v1` (worker bridge ~1191) | Uses session + ledger |
| **Exchange amend/submit** | `sync_dynamic_exits_to_real_exchange` + executor | Worker bridge after auth | **Authoritative exchange effect** |
| **Confirmation** | Order terminal / confirm modules | Existing REAL confirms | — |
| **Persistence** | `save_real_session` / `mutate_real_session` / patch | After submit/finalize | Dual-write on save |
| **Chart projection** | Status/overlay paths reading session + preview | API | Derived |

**Conclusion:** Worker `plan_dynamic_be_exit_sync` and coordinator auth are **complementary**, not overlapping authorities: **calc + UI status** vs **permission to mutate exchange/session exit state**. **Not a defect** requiring a third “BE manager” — simplification is to **document** the split and avoid treating worker `exit_prepare_internal` as authoritative for trading.

---

## Task 6 — Final report

### A. Current data ownership matrix

See **Task 1** table.

### B. Exact productive mutation map

See **Task 2** per lifecycle event.

### C. Confirmed conflicts and redundant mutations

- **F3:** Duplicate `apply_central_state_snapshot_dual_write` in persistence save hook and hedge execution paths — **CONFIRMED_REDUNDANT_MUTATION** (field-level idempotent).
- **F8:** Repeated coordinator **reads** — redundant work, not write conflict.
- **F2:** Stale derived `hlm_main_state` if lifecycle updated without persist — **STRUCTURAL_RISK_ONLY**.

### D. Necessary safety and compatibility

- PA store vs session projection (F1).
- `state_revision` / stale patch handling.
- Coordinator enforcement + pending intent lifecycle.
- `open_orders_snapshot_ok` gating.
- Shim importers (`hlm_*_v1`) — **LEGACY_COMPATIBILITY_REQUIRED**.
- Trade-generation worker sync.

### E. Proposed final ownership matrix

See **Task 4**.

### F. Unresolved architectural decisions (operator)

1. Collapse duplicate dual-write invocation (F3) — yes/no after trace proof.
2. Single accounting persist (worker ledger vs session) timeline.
3. Preview `action_lines` vs V2 chart writer ownership default.
4. Whether session `hlm_main_state` remains cached or becomes **derive-on-read only** in API.
5. PA session patch: mandatory on every reconcile or lazy on read.

### G. Dependencies between ownership changes

- Removing redundant dual-write (F3) depends on proof that save-hook alone suffices.
- Preview/chart single-writer depends on chart flag + worker lifecycle cutover (LEG-032).
- PA projection rules must stay before coordinator economics trust session copy.
- Any shim removal depends on import cutover per LEG row.

### H. Components unchanged (evidence)

- `real_session_store` locking and revision model.
- `confirmed_store` ingest semantics.
- `evaluate_trade_coordinator` / write authorization.
- `merge_lifecycle` + `build_central_state_snapshot` derivation.
- `HlmLiveRealExecutor` submit path.
- `plan_dynamic_be_exit_sync` as **non-submitting** prepare.
- Trading Box **read compose**.

### I. Smallest independently verifiable ownership boundary

**Clarify BE worker publish vs REAL auth path** — document and test that `exit_prepare_internal` in worker status never triggers exchange writes and that all writes flow through `dynamic_be_exit_worker_writes_authorized` → `sync_dynamic_exits_to_real_exchange` (already largely true; verifiable without changing chart or pipeline).

**Alternative:** Enforce **`position_authority` session field** only written via `persist_authoritative_position_authority` (grep audit) — read-only verification.

---

## Source anchors (productive)

```111:116:src/hlm/persistence/real_session_store.py
    dual = real_session_runtime_ports().apply_central_state_snapshot_dual_write
    ...
            dual_snap = dual(doc)
```

```318:334:src/hlm/core/trading_manager/coordinator_evaluate.py
def evaluate_trade_coordinator(...):
    lifecycle = merge_lifecycle(session_doc)
    snap = build_central_state_snapshot(session_doc, open_orders=open_orders)
```

```21:40:dashboard/research_charts/hlm_exit_sync_v1.py
def plan_dynamic_be_exit_sync(...):
    ...
    "order_execution_disabled": True,
```

```1171:1199:dashboard/research_charts/hlm_live_real_worker_bridge_v1.py
        be_auth = dynamic_be_exit_worker_writes_authorized(...)
        ...
            prep = plan_real_dynamic_exit_sync(...)
```

**END — STOP for joint architecture review.**