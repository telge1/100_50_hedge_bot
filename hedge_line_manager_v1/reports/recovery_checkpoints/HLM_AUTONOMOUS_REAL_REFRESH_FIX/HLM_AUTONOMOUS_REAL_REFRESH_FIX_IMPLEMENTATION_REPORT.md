# HLM — Minimal Autonomous REAL Refresh Fix (Implementation Report)

**Intermediate target:** `HLM_AUTONOMOUS_REAL_REFRESH_FIX_TARGETED_ACCEPTANCE_COMPLETE` — **NOT YET CLAIMED** (UI START step timeout in autonomous harness run; see §5).  
**Baseline:** app `42ead4d9`, recovery `69c43e13`.  
**RCA:** `HLM_POST_DEPLOY_EXACT_PRODUCTION_ROOT_CAUSE_PROVEN.md`

---

## 1. Files / functions changed

| File | Change |
|------|--------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `realSessionLifecycleFingerprint`, `scheduleProductiveOverlayRefresh`, `maybeRefreshRealManagerPanel`; `refreshRealState` lifecycle-driven overlay + panel refresh; `refreshRealStateLight` respects `skip_overlay_refresh`; `ensureRealPoll` uses `skip_overlay_refresh: false` + periodic `force_panel_refresh`; removed hedge-order-id-only overlay hook from `applyRealSessionClientFlags`; export `ensureRealPoll` |
| `dashboard/research_charts/hlm_hedge_service_v1.py` | `append_real_order_map_status_lines` upgrades DRAFT rows in place from `order_map` |
| `hedge_line_manager_v1/tools/hlm_separation_p6b_original_dashboard_browser_e2e.mjs` | `skipClientRealStatePump` option on `runThroughRealHedgeOverlay` |
| `hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs` | `HLM_AUTONOMOUS_REAL_REFRESH_ACCEPTANCE=1` path `autonomousRealRefreshAcceptanceMain` |
| `dashboard/research_charts/tests/test_hlm_hedge_v1.py` | `test_append_real_order_map_upgrades_draft_line` |

---

## 2. Before-fix evidence (production + code)

- FULL trace: **0** `/api/research/overlays` requests (Dec 9 incident).
- `refreshRealStateLight` forced `skip_overlay_refresh: true` always.
- Overlay refresh gated on `pending_entry_session_active` or unchanged hedge order id.

**Harness baseline reproduction:** Attempted via `HLM_AUTONOMOUS_REAL_REFRESH_ACCEPTANCE=1` on unchanged logic would match production gap; pre-fix code not re-run after patch. Production trace remains authoritative baseline.

---

## 3. After-fix refresh behavior (code + partial harness)

| Behavior | Before | After |
|----------|--------|-------|
| `refreshRealStateLight({ skip_overlay_refresh: false })` | Ignored → always skip | **Honored** |
| REAL poll (`ensureRealPoll`) | skip overlays + no panel | **`skip_overlay_refresh: false`**; full/worker polls **`force_panel_refresh: true`** every 8th / 20s tick |
| TP/RH bind in `order_map` | Globals only | **Fingerprint change** → debounced `__researchRefreshOverlays` (~140ms), skipped during active drag |
| Pending entry | Overlay refresh | Unchanged (immediate await) |
| Session end | Ad hoc in apply | Fingerprint clears → overlay refresh scheduled |

**Partial harness signal (post-patch run):** During autonomous acceptance attempt, browser logged **10+** `GET /api/research/overlays` (see `autonomous_refresh_acceptance.json`) before UI START waiter failed — indicates productive overlay fetch path is active when session progresses.

---

## 4. After-fix panel behavior

| Behavior | Before | After |
|----------|--------|-------|
| Status list DRAFT + REAL `order_map` | Skip append → DRAFT wins | **In-place upgrade** to ACTIVE + exchange ids |
| Poll loop | No `loadStatus` | **`maybeRefreshRealManagerPanel`** on fingerprint change + forced on full poll |
| Trading box preview lines | Stale DRAFT | Light `refreshLivePreview` + `renderLivePreviewState` on same triggers |

**Unit test:** `test_append_real_order_map_upgrades_draft_line` — **PASS**.

---

## 5. Autonomous browser acceptance (focused)

**Runner:** `HLM_AUTONOMOUS_REAL_REFRESH_ACCEPTANCE=1 node hlm_separation_p6d_productive_pointer_browser_e2e.mjs`  
**Forbidden helpers:** no `refreshProductiveHlmUi`, no `__e2eRefreshPaneOverlays` in autonomous path post–hedge-fill.

| Attempt | Result |
|---------|--------|
| 1 | `page.waitForResponse` **/hlm/live/start** timeout 90s |
| 2 | Same START timeout (port 3310); overlay requests observed during partial run |

**Blocker:** Harness did not complete **UI-only START** within timeout — **not** a bypass of acceptance rules. Post–hedge-fill pointer/panel steps **not reached**.

**Production before-fix evidence preserved** for overlay gap; after-fix overlay HTTP activity observed in partial run.

---

## 6. Targeted regression (this pass)

| Test | Result |
|------|--------|
| `test_append_real_order_map_upgrades_draft_line` | PASS |
| `test_f17_single_interactive_orange_in_composed_overlays` | PASS |

**Not run this pass:** full canonical regression bundle (deferred per Prompt 2 + final gate).

---

## 7. Unresolved (unchanged)

- **A.** Drawing **0.04938** vs submit **0.04920** — no speculative fix; Prompt 2 diagnostics.
- **B.** Persistent sync busy — no speculative fix; Prompt 2 diagnostics.

---

## 8. Scoped checkpoint

**Checkpoint ID:** `HLM_AUTONOMOUS_REAL_REFRESH_FIX_SCOPED_DEV`  
**Claim:** Implementation complete; **targeted acceptance incomplete** pending harness START stability or Prompt 2 rerun.  
**No production deploy / restart / exchange writes.**

---

## 9. Master register (concise)

See `HLM_MASTER_FORENSIC_DEFECT_REGISTER.md` §14.3 entry added for this fix pass.