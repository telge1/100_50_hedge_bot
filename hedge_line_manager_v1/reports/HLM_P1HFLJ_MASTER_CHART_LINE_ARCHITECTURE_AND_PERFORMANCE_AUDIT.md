# HLM P1HFL-J — Master Audit: Horizontal Lines, Chart Interaction, Order Lifecycle & Performance

**Target status:** `HLM_P1HFLJ_MASTER_CHART_LINE_ARCHITECTURE_AND_PERFORMANCE_AUDIT_COMPLETE`  
**Mode:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — **no code changes, no production state writes, no restart, no exchange writes**

**Production reference (deployed):** commit `66e6f552` · MainPID `2577655` · branch `feature/ema-touch-structure-v2`  
**Workspace git HEAD at audit time:** `c6e681e5` (documentation-only delta after deploy; runtime tree served from deploy tree)  
**Long-limit recovery baseline:** tag `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`

**Evidence mix:** static code trace (A–Z paths), prior verified RCA (`HLM_P1HEGD`, `HLM_P1HFLE`, `HLM_P1HFLI`), isolated pytest (no live exchange), read-only filesystem/API probes. **No unauthenticated production UX trace with Performance panel in this session.**

---

## A. Executive Summary

### Why REAL Long Limit feels reliable while generic H-lines / hedge lines do not

| Dimension | REAL Long Limit (`long_limit_real`) | User H-line + HLM assign + hedge drag |
|-----------|--------------------------------------|----------------------------------------|
| **Representation** | Single canonical overlay `hlm-exit:…long_limit_real` bound to `order_map[LIVE_ENTRY_REF]` | **Dual (or triple) stack:** workspace drawing (`drawings.json`) + HLM preview/REAL overlays + optional DRAFT styling |
| **Persist → bind** | Order created first; chart line is **adapter output**, not user drawing ID | User must **persist drawing** then **assign**; optimistic `d-opt-*` → real ID reconcile |
| **Drag dispatch** | `drawings/event` → `handle_exit_chart_event` → **`live_real_entry_amend`** → **`execute_main_entry_limit_amend`** | Hedge REAL: **`execute_hedge_line_cr`** (cancel/replace). Preview/SIM: separate preview-drag / sim paths |
| **Exchange op** | **`CentralOrderOperations.amend_order`** (price-only `/v5/order/amend`) | Hedge stop: **cancel + conditional recreate** via `run_hedge_line_cancel_replace_safe` |
| **Tool-sync gate** | **`hlm-exit` drag skips `awaitPendingToolSync`** on iframe POST | Plain hline **waits** `awaitPendingToolSync` before persist POST; assign waits again in `awaitHlmAssignReady` |
| **Hit test** | Top-priority `hitTestHlmExitXY` — **intentional** for entry line | Same priority can **steal pointer** from user hlines at nearby prices; separate `hitTestUserHline` for context menu only |
| **UI refresh** | Targeted status + workspace snapshot on release | Assign triggers **`applyWorkspace` + `refreshOverlays` + preview sync + optional `refreshRealState`** |
| **Locking** | `serialized_setup` + `entry_amend_inflight` (tuned fast path when session healthy) | **Same `serialized_setup`** shared with worker CR/submit — **hedge drag holds lock longer** |
| **Failure visibility** | Amend audit + timing marks; user sees “REAL Entry Amend …” | Assign failures often **“Linie wird noch gespeichert”** or silent overlay rollback; CR ambiguity paths |

**Bottom line:** Long limit is a **closed loop** (one overlay role, one map key, one native amend API, fast-path skips). Horizontal hedge workflow is a **multi-owner pipeline** (drawing persistence, assign resolver, preview revision, REAL session, chart adapter, worker) with **intentionally different exchange semantics (CR)** and **heavy overlay refresh**. User symptoms (first assign miss, sluggish drag, immovable lines, stale chart) match **documented race and layering issues**, not a single missing null-check.

---

## B. Full Architecture

### B.1 Layer diagram (logical)

```mermaid
flowchart TB
  subgraph browser_parent["Parent: research_charts.html"]
    RC[research_charts.js]
    HLM[hlm_hedge_manager_v1.js]
    RC <-->|postMessage / __HLM_* flags| IFRAME
  end
  subgraph browser_iframe["Iframe: chart.js per pane"]
    CH[chart.js overlays + hitTest]
    IFRAME[chart pane bridge]
    CH -->|drawing blob JSON| RC
  end
  subgraph api["dashboard/research_charts API"]
    DE["POST /api/research/drawings/event"]
    AS["POST /api/research/hlm/hedge/assign"]
    PD["POST /api/research/hlm/live/preview/drag"]
    RS["POST /api/research/hlm/live/real/state"]
    CA["POST /api/research/hlm/live/real/chart/assign"]
  end
  subgraph workspace["workspace_session.py"]
    WS[WorkspaceSession.handle_event]
    DRAW[(drawings.json per symbol/tf)]
    SNAP[snapshot → overlays]
  end
  subgraph hlm_backend["HLM services"]
    EXIT[hlm_exit_service_v1.handle_exit_chart_event]
    ASSIGN[hlm_hedge_assign_resolve_v1 + hedge service]
    LIVE[hlm_live_service_v1]
    SESS[hlm_live_real_session_v1]
    ADP[hlm_live_real_chart_order_adapter_v1]
    CR[hlm_live_cr_safety_v1.run_hedge_line_cancel_replace_safe]
    OM[CentralOrderOperations / order_engine]
  end
  subgraph persist["On-disk state"]
    PREV[(live_preview.json)]
    REAL[(live_real_exec.json)]
    SIM[(manual-sim / hlm_sim)]
    HLCP[(hedge_lifecycle_p1hfg in session)]
  end
  subgraph worker["Autonomous worker"]
    WQ[hlm_live_worker_queue_v1.serialized_setup]
    WT[process_p1hfg_tick / reconcile]
  end
  RC --> DE & AS & PD
  HLM --> AS & CA
  DE --> WS --> DRAW
  WS --> EXIT & ASSIGN
  EXIT --> LIVE --> SESS --> OM
  EXIT --> CR --> OM
  ASSIGN --> PREV & SIM
  SESS --> REAL
  LIVE --> PREV
  WT --> REAL & PREV
  SNAP --> RC --> CH
  ADP --> CH
```

### B.2 Component inventory (horizontal line touchpoints)

| Component | Role | Key paths |
|-----------|------|-----------|
| **chart.js** | Hit-test, drag state, overlay registry, posts events to parent | `dashboard/static/research_trp/chart.js` |
| **research_charts.js** | Tool sync, optimistic hline, `handleDrawingEvent`, overlay merge, `awaitHlmAssignReady` | `dashboard/static/js/research/research_charts.js` |
| **hlm_hedge_manager_v1.js** | Context assign UI, `handleAssign`, preview/real follow-up | `dashboard/static/js/research/hlm_hedge_manager_v1.js` |
| **workspace_session** | Drawing CRUD, persistence, snapshot | `dashboard/research_charts/workspace_session.py` |
| **hlm_exit_service_v1** | Routes `hlm-exit` drag (prepared, real entry, hedge overlays) | `hlm_exit_service_v1.py` |
| **hlm_hedge_assign_resolve_v1** | Drawing ID resolution for assign API | resolver + `api.py` `/hlm/hedge/assign` |
| **hlm_live_preview_drag_v1** | LIVE preview line drag (non-`hlm-exit`) | preview drag endpoint |
| **hlm_live_entry / hedge amend** | REAL entry amend vs hedge CR | `hlm_live_entry_amend_v1.py`, `hlm_live_hedge_stop_amend_v1.py`, `hlm_live_real_session_v1.py` |
| **Chart order adapter** | Binds REAL orders to `hlm-exit` overlays | `hlm_live_real_chart_order_adapter_v1.py`, `hlm_live_hedge_overlay_v1.py`, `hlm_live_entry_overlay_v1.py` |
| **Worker + WS** | Fill/reconcile under same locks | `hlm_live_worker_*`, private WS readers |
| **Central order ops** | Exchange IO | `order_engine/operations_v1.py`, `amend_v1.py` |

### B.3 How many parallel implementations exist?

| Concern | Count | Notes |
|---------|-------|------|
| **Horizontal price line sources** | **≥4** | User workspace hline; HLM preview lines; REAL/SIM `hlm-exit` overlays; backtester/research prefixed drawings |
| **Drag handlers (price move)** | **≥7** | User hline drag; `livePreviewDrag`; `long_limit_prepared`; `long_limit_real`; hedge REAL CR release; sim hedge drag; manual sim lab |
| **Assign / bind paths** | **≥3** | SIM/manual assign; LIVE preview assign + chart assign; REAL session `order_map` binding post-submit |
| **Persist triggers** | **≥2** | Full workspace snapshot on many events; selective preview/real JSON writers |
| **Overlay refresh entry points** | **≥60 call sites** | `refreshOverlaysVisible` alone **60** references in `research_charts.js` |

---

## 1. Canonical reference: REAL Long Limit E2E

**Overlay role:** `long_limit_real` · **Map key:** `LIVE_ENTRY_REF` (`live-entry`) · **Baseline tag:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`

| Step | Location | Event / API | State / lock | Notes |
|------|----------|-------------|--------------|-------|
| **Create** | `hlm_live_real_session_v1` / entry start APIs | User arms REAL entry | `live_real_exec.json`, `pending_entry_session_active` | Limit GTC via order engine |
| **Order ID bind** | `order_map[LIVE_ENTRY_REF]` | WS/REST confirm | `order_id`, `order_link_id`, `confirmed_limit_price` | Adapter reads map |
| **Overlay create** | `hlm_live_entry_overlay_v1` + adapter | Preview/real state poll | `hlm-exit:…long_limit_real` | Merged in `addOverlay` |
| **Hit-test** | `chart.js` `hitTestHlmExitXY` | pointer down | overlay registry z-order | Runs **before** user drawings |
| **MouseDown / drag start** | `chart.js` dragState | `overlay_id` `hlm-exit:*` | local coords | |
| **MouseMove** | iframe local paint | `type: drag` blobs to parent | optimistic Y | No per-tick exchange |
| **MouseUp / release** | `handleDrawingEvent` | skips `awaitPendingToolSync` for `hlm-exit` drag | `hlmExitDragEarly` | `research_charts.js` ~10351–10354 |
| **Amend request** | `hlm_exit_service_v1` `exit_kind == long_limit_real` | `live_real_entry_amend` | | `hlm_exit_service_v1.py` ~371–406 |
| **Central ops** | `execute_main_entry_limit_amend` | `serialized_setup` RLock | `entry_amend_inflight` | `hlm_live_real_session_v1.py` ~543+ |
| **Exchange** | `CentralOrderOperations.amend_order` | `/v5/order/amend` price | `order_engine/amend_v1.py` | **Native amend** |
| **Confirm** | open order read / WS | updates `confirmed_limit_price` | `save_real_session` | Fast confirm path when eligible |
| **UI sync** | `workspace.snapshot()` in response | parent `applyWorkspace` | chart rollback on failure | timing in `real_entry.timing` |
| **Right-click cancel** | entry cancel route | cancel via session | `entry_cancel_inflight` | Separate lifecycle |
| **Fill** | worker + WS | terminal reconcile | clears pending, archives | |
| **Terminal cleanup** | `reconcile_entry_lifecycle_session` | flat/terminal | `order_map` clear | P1HEGD g5 case: stale map until lifecycle |

**Do not modify this path in P1HFL-J** — reference only.

---

## 2. H-line create A→Z (assign availability)

### 2.1 Nominal sequence

1. User selects **hline** tool → `POST /api/research/drawings/tool` (parent).
2. User clicks chart → iframe `point` → parent `handleDrawingEvent`.
3. **`applyOptimisticHlinePlacement`** → temporary overlay id / `d-opt-*` drawing id.
4. **`state._pendingHlinePersist`** Promise created (single slot).
5. **`awaitPendingToolSync`** (unless `hlm-exit` drag) → then `POST /api/research/drawings/event`.
6. Backend `workspace_session.handle_event` → persist **`drawings.json`** → returns `selected_id` (real UUID).
7. Promise resolves with real id; optimistic overlay reconciled.
8. Right-click → context payload with `drawing_id` / `overlay_id`.
9. **`handleAssign`** → **`awaitHlmAssignReady`** → `POST /api/research/hlm/hedge/assign`.
10. Backend mutates HLM lines / preview → response workspace + hlm → **`refreshOverlays`**, preview sync, optional REAL chart assign.

### 2.2 Audit answers

| Question | Finding |
|----------|---------|
| **When persistent?** | After successful `drawings/event` `point` handling and disk write in workspace (real `selected_id`). Until then, only optimistic client state. |
| **When assignable?** | When `drawing_id` is non-optimistic **and** assign resolver accepts id (see `resolve_assign_drawing_id`). `awaitHlmAssignReady` enforces this. |
| **Why first assign sometimes fails?** | (1) **Single `_pendingHlinePersist`** — second quick hline overwrites waiter. (2) **10s race/timeout** → `drawing_not_persisted`. (3) Context menu captured **optimistic id** before resolve. (4) **Overlay refresh** replacing metadata before assign POST. (5) P1HFLE fixes help API path but **parent/iframe timing** still varies. |
| **Stale drawing id in menu?** | **Possible** if menu opened from optimistic overlay without re-hit after persist; mitigated by `awaitHlmAssignReady` + hit fallback POST. |
| **Snapshot overwrite persisted line?** | **Yes** — `applyWorkspace` / full snapshot can reset pane overlays while user still sees old iframe paint until refresh completes. |
| **Optimistic + persisted coexist?** | **Yes**, briefly; reconcile depends on persist POST completing. |
| **Persist vs assign race?** | **Yes** — assign can run while persist inflight unless `awaitHlmAssignReady` wins; on timeout user gets German wait message (`hlm_hedge_manager_v1.js` ~515–520). |
| **`awaitHlmAssignReady` all paths?** | Wired for assign via `window.__researchAwaitHlmAssignReady`; **not** automatically on all context-menu open paths if bridge functions missing in older cached JS (production cache buster unified — see §11). |
| **`_pendingHlinePersist` reliable?** | **Single-flight only** — not reliable under concurrent multi-line creation. Cleared on both success and failure in `handleDrawingEvent`. |
| **Errors visible?** | Assign: yes via `reportHlmFailure`. Plain hline tool-sync failure: status banner. Drag CR blocked: often rollback without strong UX. |
| **Why first-click fix insufficient in browser?** | Fix addresses **server resolver + await**; user pain also from **hit-test priority**, **overlay storms**, **CR latency**, **worker lock**, **SIM/preview/REAL triple render** — not covered by assign await alone. |

### 2.3 Browser event path (code-level)

`chart.js` `hitTestXY` → **hlm-exit first** (`~5832–5835`) → user hline only if no exit hit → drag posts to parent → `handleDrawingEvent` ordering: optimistic paint → (tool sync) → POST → `applyWorkspace`.

---

## 3. Horizontal line move — variant matrix (A–J)

| Variant | Draggable? | Hit-test owner | Drag owner | Exchange on move | Refresh stomp risk | Lock |
|---------|------------|----------------|------------|------------------|-------------------|------|
| **A Plain user hline** | Yes | user overlay `metadata.drawing_id` | iframe + `drawings/event` drag | No (persist price to workspace) | Medium | workspace lock |
| **B HLM DRAFT** | Visual only until assign | often user line + DRAFT meta | same as A until assigned | No | High on assign | — |
| **C Hedge open assigned (preview)** | Yes (preview) | preview overlay / livePreviewDrag | `preview/drag` | No (preview JSON) | High `refreshOverlaysVisible` | preview writer |
| **D Hedge close 25% preview** | Same | same | same | No | High | same |
| **E Prepared long limit** | Yes unless REAL pending | `hlm-exit` long_limit_prepared | `prepared_entry_limit_drag` | No until confirm path | Blocked if `__HLM_*` pending REAL (`research_charts.js` ~10377–10401) | preview/bundle |
| **F REAL long limit** | Yes | `hitTestHlmExitXY` | `live_real_entry_amend` | **On mouseUp only** — native amend | Low if session healthy | `serialized_setup` |
| **G Hedge open during pending REAL entry** | Preview/sim lines may still show | competing overlays | mixed | scope-dependent | **High** | entry + hedge locks |
| **H Active REAL hedge conditional** | Yes (REAL overlay) | `hlm-exit` hedge role | `execute_hedge_line_cr` | **CR on release** | Medium — adapter refresh | `serialized_setup` |
| **I Prepared hedge partial TP** | Preview only | preview | preview drag | No | High | BLOCKED for REAL amend |
| **J Active REAL partial TP** | **Blocked** | overlay may still show | CR returns `real_partial_tp_amend_blocked_no_safe_path` | **0 writes** | Stale line vs exchange | `execute_hedge_line_cr` ~959–975 |

**Why F beats others (code proof):**

1. Skips tool-sync on drag (`hlmExitDragEarly`).
2. Single `order_map` key and amend preflight dedicated module.
3. Native single REST amend vs multi-step CR.
4. Inflight guards (`entry_amend_inflight`) fail fast instead of stacking CR attempts.

**Layer stealing:** Non-draggable or stale **hlm-exit** overlay at same price can block user hline hit-test (by design for entry/hedge REAL lines).

**Duplicate lines same price:** Possible — user drawing + assigned HLM line + REAL adapter overlay; adapter may hide sim drawing id but not always user hline.

---

## 4. Performance audit

### 4.1 Measurement posture this audit

| Source | What was measured |
|--------|-------------------|
| **Prior production RCA (P1HEGD)** | REAL entry amend drag **~5.94s HTTP wall** with **~3.76s reconcile** inside amend; journal shows **process-wide stall** on parallel polls |
| **Isolated pytest** | `test_drawing_persist_p6_continuous_hline_v1.py` — optimistic before tool sync order; delayed tool 2s still persists |
| **Isolated pytest** | `test_hlm_p1heg_real_entry_amend_fast_path_v1.py` — 4 passed (fast path preconditions) |
| **Static analysis** | `refreshOverlaysVisible` **60** invocations in `research_charts.js` |
| **Browser perf trace (production UX)** | **NOT RUN** in this session — see §10 |

### 4.2 Dominant latency buckets (evidence-backed)

| Bucket | Symptom | Mechanism | Priority |
|--------|---------|-----------|----------|
| **L1 Serialized setup lock** | Whole UI feels frozen during hedge amend | `serialized_setup` wraps amend **and** worker tick/CR | P0 |
| **L2 Full workspace snapshot on hot paths** | Drag release → long POST response | `handle_exit_chart_event` returns `_timed_workspace_snapshot` | P0 |
| **L3 Overlay refresh storm** | Sluggish pointer, frame drops | assign/drag/status → `refreshOverlaysVisible` cascade | P1 |
| **L4 Pending entry reconcile on entry drag** | Rare catastrophic entry drag delay | `reconcile_pending_entry_session` up to **4s** terminal poll (P1HEGD g5) | P1 (entry) |
| **L5 Hedge cancel/replace** | Hedge drag slower than long limit | 2+ exchange ops + confirm polling | P1 |
| **L6 Parent/iframe flag lag** | Wrong overlay draggable | `__HLM_*` not in iframe (P1HEGD prepared case) | P1 |
| **L7 Concurrent HTTP polls** | logs/changed, forming-bar, OB lease same wall time | single-worker GIL + lock | P2 |
| **L8 awaitHlmAssignReady + tool sync** | “Slow line usable” after draw | sequential awaits up to 10s | P2 |

### 4.3 Performance matrix (expected ranges — not live-traced in J)

| User action | Local paint (expected) | Network (typical) | Full visual settle |
|-------------|------------------------|-------------------|-------------------|
| Hline click | optimistic **<1 frame** | persist POST **50–500ms** + tool sync | overlay refresh **100ms–2s** |
| Assign hedge | optimistic color immediate | assign POST + workspace | + preview sync **+480ms debounce** |
| REAL long drag release | local already moved | amend **0.3–3s** exchange + snapshot | rollback if fail |
| REAL hedge drag release | local moved | CR **1–8s+** under load | adapter rebind |

**To obtain numeric browser traces:** run isolated harness with CDP Performance — recommended in implementation plan §G.

---

## 5. Single source of truth

| Field | Owner (authoritative) | Readers | Conflict winner | Risk |
|-------|----------------------|---------|-----------------|------|
| **Line price (user hline)** | `drawings.json` via workspace | chart overlays | latest workspace snapshot | snapshot overwrites mid-drag |
| **Line price (HLM preview)** | `live_preview.json` lines[] | preview overlays, drag API | preview `revision` | stale revision ignored in UI (`rev < local`) |
| **Line price (REAL hedge/entry)** | Exchange confirmed + `order_map` | adapter overlays | exchange + session save | stale `order_map` until lifecycle reconcile |
| **drawing_id** | workspace persistence | assign resolver | server resolver | optimistic `d-opt-*` |
| **action_line_id / live_line_ref** | preview/HLM schema | CR, submit | backend | |
| **order_id** | exchange + `order_map` | adapter, worker | exchange | UNKNOWN reconciliation window |
| **order_link_id / generation** | session entry generation | entry exclusivity | session | g2/g3… generation overlays |
| **Order qty** | preview line / prepare body | submit | prepare snapshot | |
| **Order status** | session + worker + WS | UI badges | worker reconcile | SIM shows divergent state |
| **Draggable** | composite: JS flags + overlay role + session inflight | chart.js | **most restrictive** | iframe lacks `__HLM_*` |
| **Line color/label** | HLM assign + hlm metadata | renderer | post-assign workspace | optimistic assign rollback |
| **Prepared/Active/Terminal** | `live_real_exec.json` + lifecycle | REAL overlays | terminal reconcile | DEFINITIVELY_REJECTED vs map |

**Stale snapshot races:** Documented g5: session terminal while `order_map` retained until `entry_terminal_cancel_reconciled` (P1HEGD).

**SIM + LIVE Preview + REAL:** All three can emit horizontal overlays for same symbol; REAL armed path should dominate entry via exclusivity checks, but **preview refresh timers** still run after assign (`schedulePreviewExchangeSync`).

---

## 6. Order lifecycle audit (vs long limit)

| Order type | Create/bind | Overlay | Drag/amend | Cancel | Fill | Notes |
|------------|-------------|---------|------------|--------|------|-------|
| **Long limit REAL** | shared REAL session | entry adapter | **native amend** | entry cancel | worker | **Reference** |
| **Short limit** | parallel entry paths (if armed) | similar adapter pattern | amend if same engine body | same family | worker | Verify scope guards |
| **Hedge stop market** | submit_line_order conditional | hedge overlay | **CR only** | cancel leg of CR | worker/WS | See §7 |
| **Hedge partial TP** | prepare/submit | overlay | **BLOCKED** REAL amend | — | worker | `real_partial_tp_amend_blocked_no_safe_path` |
| **Close rest / re-hedge** | scope `initial_p1hfg` limits | preview/REAL | CR or deferred | worker | | execution scope module |
| **Long/short TP/SL (BE exits)** | sim exit service | hlm-exit sim | sim handlers | sim | sim | not REAL hedge scope |

Shared today: `serialized_setup`, `order_map`, chart adapter frame, `handle_exit_chart_event` router, audit JSONL. **Not shared:** exchange amend vs CR, preflight modules, assign drawing resolver, preview drag endpoint.

### 7. Hedge stop market — amend vs cancel/replace

| Topic | Long limit REAL | Hedge stop REAL |
|-------|-----------------|-----------------|
| **Implementation** | `execute_main_entry_limit_amend` → `amend_order` | `live_real_hedge_stop_amend` / drag → `execute_hedge_line_cr` → `run_hedge_line_cancel_replace_safe` |
| **API** | `/v5/order/amend` with `price` | Cancel + conditional create (new trigger) |
| **Canonical order_engine** | `amend_order_body` supports **price + qty only** (`order_engine/payload_builders.py` ~113–119) | No `triggerPrice` in canonical amend |
| **Vendor OM** | `amend_order_direct` supports price/tp/sl/qty — **no `triggerPrice` field** (`bybit_order_manager.py` ~2742–2810) |

**Native trigger amend feasibility (read-only conclusion):**

- Bybit v5 `order/amend` **may** accept `triggerPrice` for conditional orders per exchange API (outside this repo’s implemented canonical body).
- **Current production code cannot** call native trigger amend without extending `order_engine` payload + vendor wrapper + **targeted tests** on Untriggered StopOrder rows.
- **Safe integration proposal (no exchange test in J):**
  1. Add `trigger_price` optional field to `amend_order_body` and `amend_order_direct`.
  2. Gate with feature flag `HLM_HEDGE_STOP_NATIVE_AMEND=0` default off.
  3. Preflight: order row `stopOrderType` + status Untriggered; block if Partial TP or ambiguous ACK.
  4. Parity tests mirroring `test_hlm_p1heg_real_entry_amend_fast_path_v1.py` for hedge ref.
  5. Keep CR path as fallback when amend returns retCode unsupported.

### 7.1 Partial TP

**Status:** **BLOCKED** for REAL chart drag amend (`execute_hedge_line_cr` when `hedge_close_25` + `tp_ack` / `TP_ACTIVE`).  
**Missing for safe path:** exchange-supported amend for PartialTakeProfit trading-stop rows without duplicate TP (see P1HFF native TP audit). **Do not repeat unsafe trading-stop writes.**

---

## 8. Worker and race scenarios

| Scenario | Risk | Mitigation today | Gap |
|----------|------|------------------|-----|
| User drags hedge during long fill | worker updates `order_map` under lock | `entry_amend_inflight` / hedge preflight blocks | UI may still show old overlay until refresh |
| Drag during worker reconcile | stale CR base order | CR safety checks | user sees rollback |
| Hedge fill during drag | terminal transition | worker tick | drag may 409/block |
| Exchange ACK during UI refresh | double apply | revision / inflight flags | not universal for drawings |
| Assign during preview refresh | line list mismatch | preview revision | debounced sync 480ms |
| External amend during drag | chart desync | UNKNOWN reconciliation | slow |
| Flat reconcile during polling | overlays disappear | flat reconcile module | surprising UX |
| Symbol/tf/layout switch | in-flight persist lost | pane tear-down | **_pendingHlinePersist** orphaned |
| Browser reload | optimistic loss | disk drawings remain | assign id ok if persisted |
| Rapid consecutive drags | CR overlap | inflight guards on entry; hedge less strict | **hedge CR stack** |

**Lock order:** `serialized_setup(symbol, live_setup_id)` — **worker tick and interactive REAL writes serialize**. Slow exchange under this lock **blocks** other REAL operations — consistent with P1HEGD journal coupling.

---

## 9. Legacy / competing paths (active vs historical)

| Artifact | Status | Interaction |
|----------|--------|-------------|
| Old preview CR-only UI paths | partially superseded by REAL chart adapter P1HFL-H | adapter merge in `addOverlay` |
| Manual sim lab overlays | active when `HLM_SIM_ENABLED=1` | parallel horizontal lines |
| `livePreviewDrag` vs `hlm-exit` drag | both active | chosen by `overlay_id` prefix |
| Legacy hitTest blocking | `hitTestUserHlineXY` for menu vs global `hitTestHlmExitXY` | assign vs drag differ |
| Duplicate polling | forming-bar, logs/changed, HLM real state | amplifies lock stalls |
| Old emergency market fallback | guarded P1HFL-I ambiguous ACK | **do not weaken** |
| Multiple pytest browser harnesses | `hlm_p1heg*_browser_e2e_harness_v1.py` | use for future isolated traces |

**No deletions in J** — inventory only.

---

## 10. Browser-level analysis (this audit session)

### 10.1 Executed (isolated, no exchange writes)

```text
pytest research_charts/tests/test_drawing_persist_p6_continuous_hline_v1.py
       research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py
       research_charts/tests/test_hlm_p1hegb_browser_e2e_v1.py
Result: 10 passed in ~4.5s (HLM_AUDIT_READ_ONLY=1, HLM_FORBID_LIVE_EXCHANGE_WRITES=1)
```

| Scenario | Result |
|----------|--------|
| Optimistic hline before tool-sync ordering | **PASS** (static + API mini client) |
| Dynamic hedge assign sync / partial TP block | **PASS** |
| P1HEGB prepared vs REAL overlay exclusivity (browser e2e test module) | **PASS** |

### 10.2 NOT reproduced (explicit)

| Scenario | Status |
|----------|--------|
| Operator draws hline → **immediate** right-click → hedge open 50% **first click** under production load | **NOT_REPRODUCED** — no authenticated Playwright/CDP session with Performance trace in J |
| Subjective sluggishness / immovable line | **NOT_REPRODUCED** live |
| Multi-drag rapid hedge CR | **NOT_REPRODUCED** live |

**No browser PASS claimed** for production UX. Recommend next step: run `dashboard/research_charts/scripts/hlm_p1hegi_browser_e2e_harness_v1.py` (fake exchange) with trace flags for assign-first-click matrix.

---

## 11. Production read-only snapshot (2026-12-04 audit)

| Check | Value |
|-------|-------|
| MainPID | **2577655** active |
| `/api/health` `:3000` | **200** healthy |
| Template cache buster | `hlm-p1hflh-real-hedge-lifecycle-v1` (`research_charts.html`, `pane.html` chart.js) |
| On-disk JS SHA256 | `research_charts.js` `17a57750…`; `hlm_hedge_manager_v1.js` `9426681b…`; `chart.js` `10884b90…` |
| `live_real_exec` `baee881d` | `real_session_active: false`, `order_map: {}`, `pending_entry_session_active: false` |
| `hedge_lifecycle_p1hfg.hedge_state` | **`null`** (stale history entry `HEDGE_PENDING_TRIGGER` retained under nested history) |
| Worker tick | `worker_last_tick.reconciled: true` in session file |
| Deploy env (MainPID) | `HLM_HEDGE_EXECUTION_ENABLED=1`, `SCOPE=initial_p1hfg`, `OBSERVE_ONLY=0`, `LIVE_USER_REAL_ARMED=1` |
| Exchange | Per P1HFLI preflight: flat — **not re-queried with credentials in J** (use checkpoint if fresh exchange read required) |

**Version skew:** Parent and iframe share same query `v=` — **no evidence of split cache buster** in templates; browser hard-cache still operator-dependent.

---

## C. Root-cause matrix

| ID | Symptom | Repro | Root cause | Location | Evidence | Types | Impact | Pri | Fix direction |
|----|---------|-------|------------|----------|----------|-------|--------|-----|---------------|
| RC-01 | First assign fails | intermittent | optimistic id / persist race | `research_charts.js` `awaitHlmAssignReady`, `_pendingHlinePersist` | code + P1HFLE tests | hedge assign | wrong line/action | P0 | multi-flight persist map; disable assign until persist ack |
| RC-02 | Line “not saved” message | repeatable fast user | 10s timeout / single persist slot | same | code | assign | blocked hedge | P0 | per-drawing promises; UI disable |
| RC-03 | Can’t drag user line | nearby REAL/HLM overlay | `hitTestHlmExitXY` first | `chart.js` ~5832 | code | user hline | drag stolen | P1 | z-order / mode switch |
| RC-04 | Sluggish chart | under load | overlay refresh storm | `refreshOverlaysVisible` ×60 | static count | all | jank | P1 | coalesce refresh rAF |
| RC-05 | Hedge drag slow vs entry | often | CR + lock + snapshot | `execute_hedge_line_cr`, `serialized_setup` | code + P1H logs | hedge stop | latency | P1 | native amend flag + shrink snapshot |
| RC-06 | Chart stale vs session | g5 class | terminal session before map clear | `hlm_live_pending_entry_v1`, lifecycle reconcile | P1HEGD | long limit | ghost line | P1 | map clear on demotion |
| RC-07 | Prepared drag when REAL pending | known | iframe missing `__HLM_*` | P1HEGD | report | prepared | wrong drag | P1 | sync flags to iframe |
| RC-08 | Partial TP drag no-op | deterministic | explicit block | `execute_hedge_line_cr` ~959–975 | test | partial TP | confusion | P2 | UI disable + label |
| RC-09 | Assign then preview revert | intermittent | preview revision / debounced sync | `hlm_hedge_manager_v1.js` schedulePreviewExchangeSync | code | preview | flicker | P2 | revision monotonic apply |
| RC-10 | Worker + UI lock contention | under fill | shared `serialized_setup` | `hlm_live_worker_queue_v1` | P1HEGD journal pattern | REAL ops | freeze | P0 | shorten critical section / RW lock split |

---

## D. Performance matrix

See §4.2–4.3. **Dominant:** L1 lock + L2 snapshot + L3 overlay refresh. **Entry fast path** exists when reconcile skipped (`test_hlm_p1heg_real_entry_amend_fast_path_v1`). **Hedge** lacks equivalent fast amend.

---

## E. Long-limit parity matrix

| Component | Long limit REAL | Hedge stop REAL | Preview/SIM hedge |
|-----------|-----------------|-----------------|-------------------|
| `handle_exit_chart_event` router | yes | yes | partial |
| `serialized_setup` | yes | yes | no |
| `order_map` binding | LIVE_ENTRY_REF | per `live_line_ref` | N/A |
| Chart adapter overlay | yes | yes P1HFL-H | yes |
| Native `amend_order` | **yes** | **no (CR)** | no |
| Skip tool-sync on drag | **yes** | **yes** (`hlm-exit`) | N/A |
| Dedicated preflight module | `entry_amend_preflight` | `hedge_stop_amend_preflight` | preview guards |
| Drag audit JSONL | yes | partial | rare |
| Terminal lifecycle reconcile | yes | hedge_lifecycle_p1hfg | sim only |

---

## F. Target architecture — Chart Order Line System (COLS)

1. **One visible line per role** at a price: adapter suppresses duplicate user drawing after assign (optional auto-delete hline).
2. **Unified drag pipeline:** pointer → role resolver → `{persist_local | preview_patch | exchange_amend | exchange_cr}` with shared inflight UX.
3. **Drawing lifecycle state machine:** `optimistic → persisted → assigned → bound → terminal` explicit in client; assign disabled until `persisted`.
4. **SSOT tiers:** exchange > REAL session > preview > workspace decoration.
5. **Exchange strategy adapter:** `AmendStrategy` vs `CancelReplaceStrategy` behind same interface; feature-flag native trigger amend.
6. **Refresh scheduler:** single `requestOverlayRefresh(reason)` debounced per symbol/pane.
7. **Iframe contract:** mandatory `syncHlmCoordinationFlags()` on every REAL/pending transition.

---

## G. Consolidated implementation plan (ordered)

| Phase | Scope | Depends | Risk |
|-------|-------|---------|------|
| **G1 State ownership** | Map clear on session demotion; preview revision rules | none | low |
| **G2 Drawing lifecycle** | Multi-id `_pendingHlinePersist`; assign gate | G1 | medium |
| **G3 Chart interaction** | Hit-test policy per mode; iframe `__HLM_*` | G2 | medium |
| **G4 Order binding** | Adapter exclusivity tests; auto-hide user hline | G2 | medium |
| **G5 Exchange sync** | Native hedge amend behind flag + fallback CR | G4 | **high** — exchange |
| **G6 Performance** | snapshot diet; lock scope; refresh coalescing | G3 | medium |
| **G7 Browser verification** | harness: draw→assign→drag matrix + CDP traces | G1–G6 | low |

**Protect:** REAL long limit path (freeze), pool systems, P1HFL-I safety gates.

---

## Related reports (historical evidence)

- `HLM_P1HEGD_STATE_SYNC_AND_LATENCY_ROOT_CAUSE_REPORT.md` — g5 stale map, 5.9s wall, iframe flags  
- `HLM_P1HFLE_DYNAMIC_HEDGE_LINE_ASSIGNMENT_AND_REAL_SYNC_PASS.md` — assign resolver  
- `HLM_P1HFLI_REAL_HEDGE_CHART_LIFECYCLE_DEPLOYED_READY.md` — deploy + safety gate  
- `HLM_P1HEGM_REAL_ENTRY_FAST_LIFECYCLE_LIVE_VERIFIED_AND_FROZEN.md` — long limit baseline  
- `HLM_LIVE_P1A_DRAG_SYNC_ENDPOINT_REUSE_AUDIT.md` — drag endpoint reuse  

---

## Audit completion

| Item | Status |
|------|--------|
| Code A–Z traces | **Done** |
| Architecture diagram | **Done** |
| Root-cause matrix | **Done** |
| Performance (evidence-bound) | **Done** (no live CDP) |
| Production read-only | **Done** (filesystem + health; API auth blocked) |
| Isolated tests | **10 passed** |
| Production UX reproduce | **NOT_REPRODUCED** |
| Code changes | **None** |

**Status:** `HLM_P1HFLJ_MASTER_CHART_LINE_ARCHITECTURE_AND_PERFORMANCE_AUDIT_COMPLETE`