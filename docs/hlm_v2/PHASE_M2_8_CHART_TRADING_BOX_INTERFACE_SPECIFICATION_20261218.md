# HLM V2 — Phase M2_8: Architecture interface specification (read-only)

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Canonical DEV:** `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`.  
**Production byte authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Immutable recovery reference:** `b624027770272e868d131dd722fd29a9e4d2ddb8` (tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` where applicable)  
**Architecture audit anchor:** `524a489cb034c14bdcb0e59af897ddc4ee8613f0`

**Functional status (unchanged):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — this document is **interface analysis only**; not functional verification, not production acceptance, not M3 implementation approval.

**Preservation:** Extracted from operator-reviewed M2 interface analysis session (Cursor agent transcript `1f9db94e-b7f2-49ac-b37f-7cde2ad9d03f`). Wording preserved; do not treat as DEV_VERIFIED.

**STOP** — await joint architecture review before M3.

---

# M2.8 — Chart and Trading Box Interface Specification

## A. Productive Chart and Trading Box architecture

The research chart stack is a **three-layer projection model**: durable workspace drawings, LIVE preview documents, and REAL session + exchange-backed overlays. The Trading Box is a **read-mostly operator panel** fed by `hlm_status`, preview strategy fields, optional `trading_box_v2`, and polling—not a second strategy authority.

```mermaid
flowchart TB
  subgraph FE["Browser"]
    RC["research_charts.js\nchart engine + drag dispatch"]
    HHM["hlm_hedge_manager_v1.js\nTrading Box + polls"]
    TRACE["hlm_execution_trace_client_v1.js"]
  end
  subgraph API["dashboard/research_charts/api.py"]
    DE["POST /api/research/drawings/event"]
    PD["POST /api/research/hlm/live/preview/*"]
    LS["POST /api/research/hlm/live/start"]
    RS["GET/POST live/real/state, worker"]
  end
  subgraph WS["workspace_session.WorkspaceSession"]
    DRAW["drawings store + persist_drawings"]
    CO["composed_overlays()"]
  end
  subgraph HLM["HLM live modules"]
    PREV["hlm_live_store_v1 preview JSON"]
    SYNC["hlm_live_preview_sync_v1"]
    DRAG["hlm_live_preview_drag_v1"]
    EXIT["hlm_exit_service_v1"]
    REAL["hlm_live_real_session_v1 + stores"]
    OVR["hlm_live_*_overlay_v1 append_*"]
  end
  subgraph V2opt["Opt-in V2 bridge"]
    INT["hlm_v2_chart_line_dashboard_integration_v1"]
    BR["src/hlm/chart/dashboard_api_bridge.py"]
  end
  RC --> DE
  RC --> PD
  HHM --> PD
  HHM --> LS
  HHM --> RS
  DE --> WS
  PD --> DRAG
  DRAG --> PREV
  DRAG --> SYNC
  LS --> REAL
  WS --> CO
  CO --> OVR
  OVR --> EXIT
  DRAG --> INT
  INT --> BR
  HHM --> RC
```

**Authoritative boundaries (confirmed, from M2.5–M2.7):**

- **Exchange truth** → REST reconciliation, order confirmation modules, `order_map` on REAL session.
- **REAL session truth** → `hlm_live_real_store_v1` / `src/hlm/persistence/real_session_store.py` (when modular path active).
- **Preview truth (pre-exchange planning)** → `hlm_live_store_v1.save_preview` / `load_preview`.
- **Chart geometry (SIM hedge hlines)** → workspace `drawings` + `persist_drawings`; synced into preview `action_lines` via `hlm_live_preview_sync_v1`.
- **REAL-bound line display** → `composed_overlays` + `append_hlm_exit_overlays` + per-kind `append_real_*_overlay` modules—not mutable by naive drawing edits once REAL overlays own the role.

**Compatibility / legacy:**

| Bridge | Role |
|--------|------|
| `hlm_v2_chart_line_dashboard_integration_v1` | Gates `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION`; attaches `trading_box_v2`, `operator_panel_v2`; optional `CentralChartLineManagerWriter` for preview-only drags |
| `src/hlm/chart/dashboard_api_bridge.py` | V2 read models (`chart_lines_from_preview`, `build_trading_box_v2`); **does not replace** productive overlay path when flag off |
| `manual_long_box_orders_v1` | MLB drawing drag → entry sync on `drawings/event` (non-dev only); separated from HLM exit overlays by `hlm_drawing_ownership_v1` |
| `hlm_manual_sim_lab_v1` / SIM tab | Parallel SIM bundle path; REAL tab uses LIVE preview + REAL session |

---

## B. Component inventory and interfaces (Task 1)

| Source path | Function / entry | Responsibility | Input | Output | Data authority | Dependencies | Mutation permissions |
|-------------|------------------|----------------|-------|--------|----------------|--------------|------------------------|
| `dashboard/static/js/research/research_charts.js` | Chart init, overlay render, drag release handlers (`hlm_exit_drag`, `live_preview_drag`) | Lightweight-charts UI; routes drag to correct API; rollback/revert on `chart_rollback` | Pointer events, overlay metadata | HTTP POST bodies, local overlay cache | **Visual until API ack**; after ack, preview/session/overlay payloads | `HlmHedgeManager`, execution trace | May optimistically move line; must revert on `revert_price` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `renderTradingBoxFromPreview`, `paintTradingBoxV2`, `ensureRealPoll`, REAL START/RESET clicks | Trading Box DOM, client flags (`__HLM_*`), preview mutation queue | `hlm_status`, preview, `trading_box_v2` | User edits → prepare/start payloads | **Display**: backend fields; **inputs**: operator prefs until prepare/start | `research_charts.js` refresh hooks | Mutates **client globals only**; durable state via API |
| `dashboard/templates/research_charts.html` | DOM ids (`hlmTradeQty`, cards, START/RESET) | Layout shell | — | — | Static template | JS modules | None |
| `dashboard/research_charts/workspace_session.py` | `composed_overlays`, `handle_event`, `persist_drawings` | Workspace drawings + overlay composition | symbol, timeframe | Serialized overlay list | **Drawings file** per symbol workspace | `hlm_exit_service_v1`, overlay appenders | Mutates drawings on chart edit paths |
| `dashboard/research_charts/api.py` | Routers: `drawings/event`, `hlm/live/preview/*`, `hlm/live/start` | Auth boundary, timing scopes | JSON bodies | Snapshots + HLM payloads | Routes only | `get_workspace()`, live services | None (delegates) |
| `hlm_live_store_v1.py` | `save_preview`, `load_preview`, `new_live_line_ref` | Preview document I/O | symbol, `live_setup_id` | preview dict | **Preview JSON files** | filesystem root env | Preview writes via approved handlers only |
| `hlm_live_preview_sync_v1.py` | `action_lines_from_chart_drawings`, `sync_chart_hedge_hline_price`, `apply_sync_state` | Chart ↔ preview `action_lines` sync | workspace session, preview | updated lines, sync_state | **`live_line_ref` stable per `hedge_action`** | drawings metadata `hedge_action` | Preview + drawing price on drag |
| `hlm_live_preview_drag_v1.py` | `preview_drag_update_price` | Preview drag validation, rounding, CR **plan**, initial TP branch | body: price, revision, drawing refs | preview + `cancel_replace_plan` | **Preview** (then optional REAL CR via `live_drag`) | precision, trigger guard, finalize | Preview revision++; session finalize when REAL active |
| `hlm_live_service_v1.py` | `live_drag`, `live_start`, `live_prepare`, `live_safe_reset_setup`, `live_real_hedge_stop_amend` | LIVE API orchestration | workspace + body | composite responses | Delegates to modules below | gates, real session | Coordinates exchange writes on REAL paths |
| `hlm_live_hedge_line_drag_sync_v1.py` | `prepare_hedge_line_cancel_replace` | **Prepare-only** CR plan for preview drags | line, snap | plan dict (`prepare_only: True`) | Plan metadata in preview | `prepare_line_order` | No exchange I/O |
| `hlm_exit_service_v1.py` | `handle_exit_chart_event`, `append_hlm_exit_overlays` | REAL/SIM **exit overlay** drags & projection | `hlm-exit:*` overlay ids | amend results + workspace snap | **REAL session + order_map** on REAL kinds | native amend modules | Exchange amend on REAL overlay drags |
| `hlm_live_real_session_v1.py` | `submit_line_order`, `execute_hedge_line_cr`, `execute_*_native_trigger_amend` | REAL line submit, CR, native amends | line refs, prices | execution outcomes | **REAL session**, executor | `HlmLiveRealExecutor`, locks | Exchange + session mutation |
| `hlm_live_real_chart_order_adapter_v1.py` | `bind_chart_line_to_exchange` | Bind `live_line_ref` → exchange order in `order_map` | session, line | updated omap | **order_map** | confirmation flow | Session write |
| `hlm_live_*_overlay_v1.py` | `append_real_*_overlay` | Project exchange/session state to chart overlays | symbol | overlay dicts | **Derived from REAL + preview** | worker/status hooks | Read-only projection |
| `hlm_hedge_service_v1.py` | `hlm_status` | Operator panel aggregate | workspace | status blob | **Composed** from SIM + LIVE + REAL readers | many sub-readers | Read-only |
| `hlm_v2_chart_line_dashboard_integration_v1.py` | `attach_trading_box_v2_payload`, `try_v2_operator_action_line_drag` | V2 payload attachment | API out dict | `trading_box_v2` | `chart_lines_from_preview` when enabled | `dashboard_api_bridge` | Writer path preview-only |
| `src/hlm/chart/dashboard_api_bridge.py` | `build_trading_box_v2`, `apply_operator_drag_via_writer` | V2 trading box cards | preview | cards by `hedge_action` | Central chart line model | strategy qty helpers | Preview writer when flag on |
| `hlm_live_real_worker_bridge_v1.py` / `hlm_autonomous_worker_v1.py` | Worker tick | Automatic hedge actions | session | fills, submissions | **Worker + coordinator** (M2.5) | not chart | No direct chart mutation |
| `hlm_worker_status_v1.py` | Status projection | Dynamic BE display hints | session | worker fields | **Projection** | M2.5 SM | Read-only to UI |

---

## C. Trading line ownership matrix (Task 2)

**Identity model (confirmed):**

- **Chart line identity**: `sim_drawing_id` (workspace drawing / action line) + overlay id `hlm-exit:{hedge_setup_id}:{kind}` for REAL projections.
- **Logical order reference**: `live_line_ref` (stable per hedge action within setup; allocated in `hlm_live_preview_sync_v1._live_line_ref_for_action` / `new_live_line_ref`).
- **Exchange identity**: `order_map[live_line_ref]` → `order_id`, `order_link_id` (`hlm_live_real_chart_order_adapter_v1.bind_chart_line_to_exchange`).

| Line type | Creation authority | Price authority | Qty authority | Preview representation | REAL session representation | Update authority | Retirement | After fill | After cancel | After RESET |
|-----------|-------------------|-----------------|---------------|------------------------|----------------------------|------------------|------------|------------|--------------|-------------|
| **Primary entry** | `live_start` / entry prepare (`hlm_live_service_v1.live_start`) | Operator limit or market; amend via `hlm_prepared_entry_drag_v1` / real entry drag in `hlm_exit_service_v1` | Operator `planned_long_qty` + validation | `append_live_preview_prepared_limit_overlay`, `long_limit_prepared(_real)` overlays | pending_entry session fields, exchange order | Operator drag (prepared/real overlays); coordinator for auto paths | Entry cancel btn / setup complete | Position authority updates; entry overlay retired | Cancel API + session patch | `safe_reset_setup` clears pending; preserved qty/type in Trading Box |
| **Hedge Open** | Preview prepare/sync → drawing + `action_lines`; REAL submit via worker/coordinator + `submit_line_order` | Preview: operator drag → `trigger_price_exchange`; REAL bound: native amend (`execute_hedge_native_trigger_amend`) or preview-drag CR | P1HFG / prepare (`prepare_line_order`) — M2.5 qty divergence note for partial TP only | SIM hline + `hedge_action=hedge_open_50` | `hedge_open_real` overlay + `order_map` | **Dual path**: preview `/preview/drag`+CR **or** overlay drag `live_real_hedge_stop_amend` when REAL overlay bound | Fill / lifecycle state; overlay refresh | Chart shows position + retires open line per overlay rules | CR or cancel in executor | Archived drawings; preview discard in RESET |
| **Partial TP** | Worker gate + submit | Native amend when `partial_tp_native_amend_enabled`; else CR blocked in `execute_hedge_line_cr` | `first_hedge_partial_tp_qty` (SM/P1HFG) vs F2 preview fraction (M2.5) | `hedge_close_25` action line | `hedge_close_25_real` overlay | `hlm_live_partial_tp_native_amend_v1` via exit drag | TP state machine fields | Overlay update post-fill (C01 evidence: timing) | Reconcile + overlay | RESET archives |
| **Re-Hedge** | Worker / manual presubmit | Native amend `execute_rehedge_native_trigger_amend`; presubmit drags use `serialized_setup` lock | Coordinator prepared qty | `re_hedge_50` line | `re_hedge_real` overlay | Exit overlay drag + amend lock | Lifecycle flags | Position/qty refresh | Cancel/reconcile | RESET |
| **Close Rest** | Deferred until gate (worker/status) | Signed v2 offset semantics (`dashboard_api_bridge`); native amend module | Close-rest qty from strategy/session | `hedge_close_rest` + offset fields | `hedge_close_rest_real` | Native amend + trading box close-rest card | Setup completion | Full close visualization | Cancel | RESET preserves **offset %** in Trading Box inputs |
| **Initial Long TP** | Strategy / preview field | `kind==initial_long_tp` in `preview_drag_update_price`; operator amend `execute_initial_long_tp_operator_amend` | Long position qty | Strategy field + exit overlay kinds `long_tp` | Session `dynamic_exits_armed` retires ownership | Blocked when `initial_tp_ownership_retired` | When dynamic exits arm | N/A (exit leg) | Amend/cancel per exit service | RESET |
| **Dynamic BE exits** | State machine / worker prepare | `hlm_exit_service_v1` + dynamic exit sync modules | Derived from combined BE math (M2.5) | Overlays `short_sl`, dynamic long TP | Exchange orders when armed | Operator drag where overlay kind allows (`execute_exit_drag`) | When BE disarmed or trade completes | Overlay refresh | Cancel paths in executor | RESET |

**Planned vs confirmed vs derived:**

- **Planned**: preview `action_lines` with `exchange_status` draft/replacing; no `order_map` entry.
- **Confirmed live orders**: `order_map` + REAL overlay metadata (`order_id`, draggable flags).
- **Executed positions**: `hlm_status.position`, position authority fields (M2.5); chart may show position overlays.
- **Derived**: `trading_box_v2` cards, `combined_be`, expected PnL modules—never exchange authority.

---

## D. Chart line lifecycle (summary)

1. **Prepare** → `POST .../preview/prepare` → preview strategy + `rebuild_order_preparation` → drawings via sync/persist.
2. **Sync** → `preview/sync` → `action_lines_from_chart_drawings` preserves `live_line_ref`.
3. **REAL START** → entry order + session activation → REAL overlays appended in `composed_overlays`.
4. **Submit hedge line** → `submit_line_order` → confirm → `bind_chart_line_to_exchange`.
5. **Operator amend** → preview drag and/or exit overlay drag → native amend or `run_hedge_line_cancel_replace_safe`.
6. **Worker fill** → session/worker patch → overlay appenders refresh prices/qty on next fetch.
7. **RESET** → `safe_reset_setup` → archive drawings, discard preview, preserve Trading Box prefs.

---

## E. Preview and REAL drag sequence diagrams (Task 3)

### E1. Preview mode (no REAL session active)

```mermaid
sequenceDiagram
  participant U as Operator
  participant RC as research_charts.js
  participant API as POST .../preview/drag
  participant DR as preview_drag_update_price
  participant PR as save_preview
  participant WS as workspace drawings

  U->>RC: drag release (SIM hedge hline)
  RC->>API: trigger_price, revision, sim_drawing_id
  API->>DR: validate revision, round_trade_price
  DR->>DR: resolve_preview_drag_target
  opt V2 flag + not REAL
    DR->>DR: apply_operator_drag_via_writer
  else legacy
    DR->>DR: mutate line trigger fields
  end
  DR->>WS: sync_chart_hedge_hline_price
  DR->>DR: finalize_preview_from_session FINALIZE_SYNC
  DR->>PR: revision++
  API-->>RC: preview, validation, trading_box_v2?
  RC->>RC: confirmLiveDragPriceDisplay / renderLivePreviewState
```

### E2. REAL active — preview action-line drag (cancel/replace path)

```mermaid
sequenceDiagram
  participant RC as research_charts.js
  participant LD as live_drag
  participant PD as preview_drag_update_price
  participant PR as save_preview
  participant RS as HlmLiveRealSession
  participant EX as executor CR pipeline

  RC->>LD: POST preview/drag
  LD->>PD: update preview + CR plan (prepare_only)
  PD->>PR: save first
  LD->>RS: execute_hedge_line_cr (if armed + active)
  RS->>RS: serialized_setup lock
  RS->>EX: run_hedge_line_cancel_replace_safe
  EX-->>LD: actual_exchange_writes
  LD-->>RC: real_cancel_replace, chart_rollback if fail
  RC->>RC: refreshRealState / rollback revert_price
```

### E3. REAL active — bound `hedge_open_real` overlay drag (native amend)

```mermaid
sequenceDiagram
  participant RC as research_charts.js
  participant DE as POST drawings/event
  participant EXS as handle_exit_chart_event
  participant PF as hedge_stop_amend_preflight
  participant NA as execute_hedge_native_trigger_amend
  participant BY as CentralOrderOperations

  RC->>DE: type=drag, overlay_id=hlm-exit:...:hedge_open_real
  DE->>EXS: resolve preview line + order_map
  EXS->>PF: eligibility
  PF-->>EXS: ok / block
  EXS->>NA: live_real_hedge_stop_amend
  NA->>NA: personal_amend_lock
  NA->>BY: /v5/order/amend triggerPrice
  EXS-->>RC: real_hedge_stop_amend, chart_rollback, revert_price
```

**Task 3 findings (confirmed):**

| Topic | Behavior | Source |
|-------|----------|--------|
| Price normalization | `round_trade_price` / instrument meta; V2 uses `ChartPricePrecision` | `hlm_live_preview_drag_v1`, `dashboard_api_bridge` |
| Revision / stale | `expected_rev` vs `preview.revision` → `HlmHedgeValidationError` | `preview_drag_update_price` |
| Trigger vs last price | `trigger_block_for_last_price` → `chart_rollback`, `revert_price` | same |
| Pending intent | Coordinator gates on worker path (M2.5); chart drag does not bypass | `coordinator_pending_intent` (cited M2.5) |
| Presubmit REAL | `re_hedge_50`, `hedge_close_25` drags under `serialized_setup(..., blocking=True)` | `preview_drag_update_price` |
| Partial TP + CR | Active TP blocks CR; directs to native amend drag | `execute_hedge_line_cr` |
| Failure display | `chart_rollback` + `revert_price`; JS `rollbackHedgePreviewDragChart` | `research_charts.js`, `hlm_exit_service_v1` |
| Authority after amend | On success: exchange-confirmed trigger in session/order; preview finalized with `FINALIZE_FULL` when REAL active | `preview_drag_update_price` |
| Temporary divergence | **Yes**: between drag release and HTTP response, and between optimistic chart position vs `revert_price`; **authoritative** after response: preview `trigger_price_exchange` if ok; on REAL native amend, session/order_map + overlay refresh | client + server fields |
| Unknown exchange outcome | Reconcile paths in amend modules (M2.6); UI polls `refreshRealState` | `hlm_live_hedge_native_trigger_amend_v1` |

**Insufficient evidence:** Chart drag causing the **~2926 ms** gap before `order_plan` (Agent2 latency doc)—not attributed to chart processing.

---

## F. Trading Box input and output authority matrix (Task 4)

| UI element (`research_charts.html`) | Display source | User mutable | Frontend handler | Backend endpoint | Receiver | Authoritative storage | Preview vs REAL |
|-------------------------------------|----------------|--------------|------------------|------------------|----------|----------------------|-----------------|
| `hlmTradeQty` | Operator input; hydrated from preview strategy on render | Yes (pre-REAL) | prepare/start builders | `preview/prepare`, `live/start` | `hlm_live_order_prepare_v1` / start validators | preview `strategy.planned_long_qty` | Same field; RESET preserves |
| `hlmTradeEntryType` | Select | Yes | start payload | `live/start` | start pipeline | preview + session entry mode | REAL arms entry type |
| `hlmTradeLimitPrice` | Operator | Yes (limit) | prepare/start | prepare/start | entry prepare | preview pending entry | Cleared on RESET |
| `hlmCloseRestOffsetPct` | Operator | Yes | prepare, RESET payload | prepare, `safe-reset-setup` | signed v2 stamp (`stamp_close_rest_signed_v2_on_strategy`) | preview strategy + `hedge_lifecycle_p1hfg` | Display via `close_rest_offset` API fields |
| `hlmHedgeOpenPx/Qty/St` (cards) | `renderTradingBoxFromPreview` from `action_lines`; V2: `paintTradingBoxV2` | Read-only display | skip map during active drag roles | preview/drag, status polls | `trading_box_v2` or preview | preview lines / V2 projection | Drag skip prevents clobber mid-drag |
| `hlmCloseRestCard` | `paintCloseRestTradingBoxCard` ← `hedge_panel_status.close_rest_trading_box` | Display | `applyOperatorPanelV2Extensions` | `live/real/state`, drag responses | worker/status compose | session lifecycle + defer reasons | REAL-oriented |
| Long/Short size, entry, PnL | `hlmLongSize`, etc. | Read-only | `renderFromSnap(hlm)` | status / real state | `hlm_status`, position authority | **REST observed** (SM prefers observed — M2.5) | REAL |
| `hlmBreakEven` | `combined_be` / `pnl.break_even` | Read-only | operator panel V2 | status | accounting compose | derived | REAL when position |
| `hlmLiveStartBtn` | enabled from validation | Click | REAL START flow | `POST /api/research/hlm/live/start` | `hlm_live_service_v1.live_start` | creates/extends REAL session | REAL only |
| `hlmSafeResetSetupBtn` | — | Click + confirm | `HlmSafeResetClientV1` + `enqueuePreviewMutation` | `POST .../preview/safe-reset-setup` | `hlm_safe_reset_setup_v1.safe_reset_setup` | archives drawings, discards preview | Exchange-flat gated |

### REAL START trace (confirmed)

`hlm_hedge_manager_v1.js` (START handler) → confirm dialogs → `POST /api/research/hlm/live/start` (`api.py`) → `live_start` → (timing scopes, entry submit, session activation) → response sets `real_session_active`, `pending_entry_session_active` → client `applyRealSessionClientFlags`, `ensureRealPoll` (5s state, 20s worker), `refreshRealState`, `__researchRefreshOverlays`.

### RESET trace (confirmed)

Operator confirm → `safe-reset-setup` with preserved `planned_long_qty`, `entry_type`, `close_rest_offset_pct` → backend `safe_reset_setup` → client `invalidateLivePreviewClientState`, `clearTradingBoxAfterReset`, `noteV2ChartResetWatermark` when V2 enabled → overlay bump + preview refresh.

---

## G. Frontend and backend mutation boundaries (Task 6)

| Operation | Visual only | Preview config | Durable drawings | REAL session | Exchange | SM/worker |
|-----------|-------------|----------------|------------------|--------------|----------|-----------|
| Chart pan/zoom | ✓ | | | | | |
| SIM hedge hline drag (preview only) | optimistic | ✓ | ✓ (`sync_chart_hedge_hline_price`) | | | |
| Preview drag + REAL CR | optimistic | ✓ | ✓ | ✓ | ✓ | indirect via fills |
| REAL overlay drag | optimistic | finalize may touch preview | | ✓ | ✓ | |
| Trading Box typing | | ✓ on prepare | | | | |
| REAL START | | ✓ | ✓ | ✓ | ✓ | ✓ gen sync |
| RESET | | discard | archive/remove | clear | none (flat check) | |
| Poll `refreshRealState` | | | | read | read | read |

**Direct cross-component mutation (actual paths, not hypothetical):**

- Chart drag handlers **do not** write REAL session files directly; only via API.
- `finalize_preview_from_session` with `FINALIZE_FULL` **does** read exchange/session into preview (preview is subordinate to REAL when active).
- Frontend **does not** call coordinator; worker path isolated.
- V2 writer suppresses legacy inline preview line mutations when flag on (`legacy_preview_line_writes_suppressed`).

---

## H. Chart synchronization and data authority (Task 5)

**Sources for displayed prices/qty (productive):**

| Source | Used for |
|--------|----------|
| Workspace drawings | SIM hedge hline geometry |
| Preview `action_lines[]` | Trading Box (legacy), preview drag ack |
| Preview `strategy` / `hedge_lifecycle_p1hfg` | Offsets, lifecycle labels |
| REAL session `order_map` | Bound order prices, ids |
| Exit overlay appenders | REAL draggable lines |
| `hlm_status` / `live/real/state` | Positions, panel, defer reasons |
| `trading_box_v2` (flag) | Cards from `chart_lines_from_preview` |
| Worker status projection | Close-rest defer, dynamic BE hints |

**May disagree temporarily (permissible):**

- Optimistic drag price vs `trigger_price_exchange` until HTTP returns.
- Preview revision vs client `__HLM_LIVE_PREVIEW_REVISION` until `reject_stale_preview_rehydrate` / watermark after RESET.
- Overlay fetch generation vs worker tick (poll 5s/20s).
- Coordinator `current_*` vs SM `observed_rest_*` (M2.5 **confirmed functional divergence** for assessment paths—not chart-specific).

**Confirmed discrepancies (structural):**

- **Two REAL amend paths** for hedge open: preview-action-line CR vs `hedge_open_real` native amend—selection depends on overlay binding (`research_charts.js` blocks SIM hedge-open drag when REAL order bound).
- **Partial TP qty semantics** differ between P1HFG and F2 preview (M2.5)—Trading Box may match preview fractions while worker uses hedge fill basis.
- **C01–C03**: partial-TP overlay delivery timing vs session patch (post-deploy trace analysis)—overlay authority lags session unless refresh bump succeeds.

No additional synchronization mechanisms proposed (assignment restriction).

---

## I. Concurrency and timing evidence (Task 7)

| Mechanism | Scope | Evidence |
|-----------|-------|----------|
| `serialized_setup(sym, sid)` | REAL setup mutations, hedge line CR, presubmit drags | `hlm_live_real_session_v1`, `hlm_live_worker_queue_v1` |
| `personal_amend_lock` | Native trigger amends per setup/kind | `hlm_setup_cooperative_yield_v1`, amend modules |
| `entry_amend_timing_scope` | Initial TP operator amend | `hlm_entry_amend_timing_v1` |
| Preview `revision` check | Stale drag rejection | `preview_drag_update_price` |
| Client `enqueuePreviewMutation` | Serialize RESET/preview mutations | `hlm_hedge_manager_v1.js` |
| `isLiveDragUiLockActive` | Trading Box skip during drag | `hlm_hedge_manager_v1.js` |
| HTTP timing scopes | `drawings/event`, start | `hlm_http_request_timing_v1` |
| tg11 latency | Hedge create gate → create ~3709 ms; ~2926 ms inside `submit_line_order` untraced | Agent2 `LATENCY_CORRELATION_20261218.md` |

**Not measured:** lock contention rates, recursive lock incidence, end-to-end overlay paint vs amend ACK (only spot timings in trace docs).

---

## J. Normal lifecycle visualization (Task 8)

| Phase | Authoritative event | Backend mutation | Frontend transfer | Chart | Trading Box |
|-------|---------------------|------------------|-------------------|-------|-------------|
| 1 Preview creation | `preview/prepare` | preview + drawings sync | `renderLivePreviewState` | hedge hlines | strategy fields |
| 2 REAL START | `live/start` exchange ACK | REAL session, pending/real flags | flags + polls | entry/hedge overlays scheduled | status chip |
| 3 Primary entry ACK/fill | confirmation / position authority | session position fields | `refreshRealState` | entry overlay update | long size/entry |
| 4 Hedge open ACK/fill | worker + submit_line_order | order_map, lifecycle | overlay refresh | `hedge_open_real` | open card status |
| 5 Partial TP | gate + submit | tp_state | poll/worker | `hedge_close_25_real` | TP card |
| 6 Re-hedge | worker/amend | session lc fields | status | `re_hedge_real` | re-hedge card |
| 7 Close rest | gate | close-rest order | defer labels in box | close-rest overlay | close-rest card |
| 8 Initial TP retirement | `dynamic_exits_armed` | blocks initial TP drag | error rollback | exit overlays replace | — |
| 9 Dynamic BE | SM/worker | dynamic exit orders | BE price in panel | short_sl / long TP overlays | BE display |
| 10 Trade completion | setup_completed | session terminal | polls stop or idle | overlays cleared | mode DRAFT |
| 11 RESET | `safe-reset-setup` | archive preview/drawings | invalidate client | lines removed | prefs preserved |
| 12 Next trade | new prepare | new live_setup_id / epoch | watermark | fresh hlines | operator inputs |

Manual external closure excluded per assignment.

---

## K. Verification coverage (Task 9)

**Existing tests (representative; production tree `dashboard/research_charts/tests/`):**

| Area | Files |
|------|-------|
| Chart line / drag / price display | `test_hlm_p1d_unified_line_lifecycle_v1.py`, `test_hlm_realtime_drag_price_display_v1.py`, `test_hlm_trading_drag_role_price_isolation_v1.py`, `test_hlm_prepared_line_price_sync_v1.py` |
| Preview sync | `test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py`, `test_hlm_p1hflb_preview_ui_sync_v1.py`, `test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py` |
| Drawing ownership | `test_hlm_separation_p1_drawing_ownership_v1.py`, `test_hlm_real_drawing_ownership_lifecycle_v1.py`, `test_hlm_real_drawing_ownership_browser_e2e_v1.py` |
| Native amend / latency | `test_hlm_partial_tp_native_amend_v1.py`, `test_hlm_native_amend_latency_p2_yield_v1.py`, `test_hlm_persistent_sync_busy_lifecycle_v1.py` |
| Exit overlays / BE | `test_hlm_p6a_exit_lines_v1.py`, `test_hlm_p6f_exit_sync_v1.py`, `test_hlm_real_be_exit_overlay_integration_v1.py` |
| Trading panel / box UI | `test_hlm_p5b_chart_panel_corrections_v1.py`, `test_hlm_trading_panel_ui_redesign_v1.py`, `test_hlm_trading_box_2x2_ui_browser_v1.py` |
| REAL START | `test_hlm_real_start_canonical_input_state_v1.py` |
| RESET / sim | `test_hlm_p11f_sim_reset_regression_v1.py` |
| Separation REAL vs preview | `test_hlm_separation_p2_active_real_sync_isolation_v1.py`, `test_hlm_p5b_s2_preview_only_execution_v1.py` |
| V2 modular store (DEV worktree) | `tests/hlm_v2/test_real_session_store.py` (not on production tree) |

**Independently testable interfaces:** `preview_drag_update_price` (with fake session), `build_trading_box_v2`, `append_hlm_exit_overlays`, `prepare_hedge_line_cancel_replace`, `handle_exit_chart_event` overlay id parsing, `chart_lines_from_preview`.

**Gaps (missing or weak coverage):**

- End-to-end **browser** concurrency for simultaneous preview drag + worker tick (only partial busy-lifecycle tests).
- **Authoritative price** after failed amend + poll ordering (stale poll wins)—no dedicated regression named.
- **Dual hedge-open drag paths** (CR vs native) unified contract test.
- Production-byte **`research_charts.js`** vs Git manifest drift (C02/C03) — checksum tests in deployment preflight, not functional chart tests.
- Full Trading Box V2 with flag on in CI (depends on env `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION`).

---

## L. Interfaces and UI behavior that must remain unchanged

- Trading Box layout, German labels, START/RESET confirm text (`hlm_hedge_manager_v1.js` / template).
- Overlay id scheme `hlm-exit:{setup}:{kind}` routing in `workspace_session.handle_event`.
- Preview drag endpoint and `revision` stale semantics.
- `chart_rollback` / `revert_price` client rollback contract.
- REAL overlay drag → native amend for bound hedge open (`hedge_open_real` branch).
- Partial TP CR block when native amend required (`execute_hedge_line_cr`).
- RESET preserves qty, entry type, close-rest offset; clears limit price.
- Poll intervals 5s / 20s after REAL START.
- Opt-in V2: when flag off, legacy preview line writes and absence of `trading_box_v2` on responses.

---

## M. Confirmed discrepancies, structural risks, insufficient evidence

| ID | Type | Finding |
|----|------|---------|
| M2.8-01 | Confirmed | Dual amend pathways for hedge lines (preview CR vs REAL overlay native). |
| M2.8-02 | Confirmed (M2.5) | Partial TP quantity basis differs P1HFG vs preview F2. |
| M2.8-03 | Confirmed (M2.5) | Coordinator vs SM position qty sources diverge. |
| M2.8-04 | Risk | V2 integration flag bifurcates mutation authority (writer vs inline preview fields). |
| M2.8-05 | Risk | Overlay delivery lag vs session (C01–C03 trace). |
| M2.8-06 | Insufficient evidence | ~2926 ms in `submit_line_order` before traced plan (not chart-attributed). |
| M2.8-07 | Insufficient evidence | Rate of stale poll overwriting post-drag confirmed prices in production. |

---

## N. Unresolved architecture decisions (operator approval)

1. **Single operator amend surface**: Should bound REAL overlays remain the only drag target for hedge open, deprecating preview-action-line CR for active orders?
2. **Trading Box authority when V2 flag enabled**: Is `trading_box_v2` the sole display contract, or must legacy `action_lines` rendering remain byte-identical for operators without the flag?
3. **Partial TP display qty**: Align Trading Box with `first_hedge_partial_tp_qty` vs keep F2 preview fraction display.
4. **Post-amend poll cadence**: Whether faster overlay bump is required without new sync layers (product decision, not implementation here).
5. **Chart line manager rollout**: Criteria for mandating `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION` in production systemd env.

---

**STOP — M2.8 complete; awaiting joint interface review.** No implementation plan included per assignment.
