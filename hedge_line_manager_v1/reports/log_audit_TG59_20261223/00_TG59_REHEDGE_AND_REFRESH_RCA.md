# TG59 — Re-Hedge Missing Root Cause (A) + Chart Refresh Audit (B)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / PRODUCTION_READ_ONLY / ROOT_CAUSE_ANALYSIS.
- **Production authority:** TG58 `38f19a3d`. BE overlay fix verified working in prod
  (operator-confirmed). READ_ONLY; active session untouched; SHORT untouched.

---

## A. Missing Re-Hedge order

### A.1 Affected generation

Latest trade **TG63** (`hlm-dogeusdt-baee881d-live`, 18:00:39Z–, still active in
trace window 18:00:39–18:07:05Z). Comparison trade TG61 (17:35:12–17:39:42Z,
same setup, TG57 code) where the identical sequence succeeded.

### A.2 Log inventory (A-relevant)

| Source | Path | Window | Findings |
|---|---|---|---|
| Execution trace | `hlm_execution_trace_v1/…baee881d-live_e2e_execution_trace.jsonl` | TG63 full + TG61 comparison | Complete chain below: plan ✔, gate ✔, submit ✘ 110072, intent discarded, coordinator re-evaluates forever, no retry submit. TG61: create retCode 0, acked, cancelled only at closure 17:39:39Z. |
| REAL audit | `hlm_live_real_audit_v1/…baee881d-live_real_audit.jsonl` | 17:35 + 18:01 windows | `trading_stop_sync`/fill entries normal; no rehedge-specific audit rows (obs goes to trace) — no contradiction. |
| WS/REST (in trace) | `bybit_transport` rows | both windows | TG63: `POST /v5/order/create` → `{"retCode":110072,"retMsg":"OrderLinkedID is duplicate"}` at 18:01:59Z, action `tc-RE_HEDGE_50-23b3fdbcdc69`. TG61: same endpoint retCode 0, orderId `851ecf59…`. |
| Worker/persistence (in trace) | `pending_intent_transition`, `session_saved`, `coordinator_evaluation` | both | TG63 intent: reserved 18:01:58 → discarded (`rejected_or_skipped`) 18:01:59. TG61: reserved → acked (`exchange_ack`). Post-discard coordinator keeps offering `RE_HEDGE_50` (new action-ids each tick) but no new `order_plan`/submit ever occurs. |
| Accounting/lifecycle (in trace) | `accounting_apply`, positions timelines | TG63: long 500 @18:00:42, short 250 @18:01:48 | Partial-TP (hedge_close_25) placement acked 18:01:57 (S5→S6), state machine correctly transitions to `S6_PARTIAL_TP_PENDING`, primary action RE_HEDGE_50. No accounting/persistence anomaly upstream of submit. |
| Session store | `hlm_live_real_exec_v1/…live_real_exec.json` | current (TG63 active) | Not deep-parsed (active session, read-only caution); lifecycle state proven via guard code + absent retries (below). |
| Observability logs | `hlm_observability_v1/*.log` | targeted 18:01–18:02 | No rehedge-specific errors; generic worker lines only. |

Missing evidence: none blocking for A. (Bybit retention exact window not needed:
26 min between TG61 create and TG63 retry suffices empirically.)

### A.3 Sequence reconstruction (TG63 vs TG61)

1. Hedge fill confirmed (TG63 short 250 @18:01:48; TG61 @17:35:14). ✔
2. BE armed/placed both legs ✔ (TG58 fix working; TG61 BE worked in-memory).
3. Partial TP: HEDGE_CLOSE_25 gate authorized → trading-stop acked (TG63 18:01:57). ✔
4. Coordinator S6_PARTIAL_TP_PENDING → primary RE_HEDGE_50 "rehedge_after_tp_ack_and_binding" ✔.
5. Qty/trigger plan: `prepare_automatic_rehedge` → qty 125, trigger (TG61: 0.04805 down), `order_plan` emitted ✔ both trades.
6. **Submit:** TG61 → `POST /v5/order/create` retCode 0, order `851ecf59-4577-4a46-aa61-cb5cb75486b8`, intent acked ✔.
   TG63 → **retCode 110072 "OrderLinkedID is duplicate"**, intent **discarded** ✘.
7. Retry: none. Lifecycle state set `REHEDGE_REJECTED`
   (`hlm_live_rehedge_execution_v1.py` submit-outcome branch); the submitter's
   top guard treats REJECTED (with ACTIVE/SUBMITTING/FILLED/CROSSED) as terminal
   `rehedge_already_handled` — coordinator evaluations continue (shadow) but the
   executor never re-prepares. First missing/incorrect transition: **exchange
   submit rejection**, compounded by terminal-state handling.

### A.4 Root cause (confirmed)

`prepare_automatic_rehedge` (`hlm_live_rehedge_prepare_v1.py:27`) calls
`hedge_line_order_link_id(live_setup_id, live_line_ref, hedge_action=RE_HEDGE_ACTION)`
**without `generation`** → default `generation=1` → deterministic link
`h:bb600d70:830a6c6c` for **every** trade generation of this setup (the
`hedge_action` branch ignores `live_line_ref` entirely). TG61 was the first-ever
use that day → accepted. TG63 reused the identical `orderLinkId` 26 minutes
later → Bybit 110072 (duplicate within retention, even though TG61's order was
cancelled at closure). Sibling paths do this correctly: TG63 MAIN_LONG_OPEN link
`…:g32`, HEDGE_OPEN_50 link `…:g63` (generation = trade generation, threaded via
`hlm_live_conditional_prepare_v1.py` `order_link_generation`).

**Not** a TG56/TG57/TG58 persistence omission (Item A.6): the link never had a
generation input to lose; no owned-field change in TG56–TG58 touches this path
(TG58 diff = 1 owned-key line in the bridge). The existing duplicate-recovery
module (`hlm_order_link_duplicate_recovery_v1.py`, used by
`hlm_live_real_fallback_v1.py:54`) is not wired into the rehedge submit path —
grep finds no recovery call in `hlm_live_rehedge_execution_v1.py`.

### A.5 Isolated reproduction

`/tmp/tg59_rehedge_probe.py` (TG58-identical prepare bytes, SHA256-verified):
real `prepare_automatic_rehedge` with production TG61/TG63 refs produces the
**identical** link `h:bb600d70:830a6c6c`; simulated Bybit registry: TG61 create
OK, TG63 create `(110072, 'OrderLinkedID is duplicate')` — exact production
outcome. With `generation=61/63`: distinct links (`…:g61`, `…:g63`), both accepted.

### A.6 Minimal correction plan (A — for approval, not implemented)

1. Thread generation through the rehedge prepare:
   `prepare_automatic_rehedge(..., generation=int(session_doc["trade_generation"]))`
   → `hedge_line_order_link_id(..., generation=generation, ...)` (mirrors
   MAIN/HEDGE_OPEN conditional prepares; ≤36-char limit respected, probe-verified).
   Files: `hlm_live_rehedge_prepare_v1.py` (signature + call),
   `hlm_live_rehedge_execution_v1.py` (pass `session_doc` trade_generation).
2. Regression test: two generations → distinct links; duplicate-registry sim second create OK.
3. Optional hardening (separate approval): on 110072 in rehedge submit, invoke
   existing `recover_duplicate_order_link_create` and allow one regenerated retry
   instead of terminal `REHEDGE_REJECTED`. Not required once (1) lands; prevents
   stall if a duplicate ever recurs.
4. Note: TG63's already-persisted `REJECTED` lifecycle state will not self-heal
   after (1) within the same generation (terminal guard) — operator decision for
   the active session; no automatic reset proposed here.
5. Re-run TG55/TG56/TG57/TG58 suites + rehedge lifecycle suites
   (p11d failures are baseline-identical, TG57 QA).

---

## B. Chart polling / overlay refresh audit (READ_ONLY — no optimization while A unresolved)

### B.1 Producer inventory (measured in TG63 window 18:00:39–18:07:05Z, 385 s)

| Producer | Trigger / interval | Endpoint / path | Scope | Measured cadence |
|---|---|---|---|---|
| Real light poll `_realPollTimer` | setInterval **1000 ms** while REAL/pending session (`hlm_hedge_manager_v1.js:4562`) | POST `/api/research/hlm/live/real/state` (`worker_tick:false`) | Symbol-bound (`_realPollSymbol`, `ensureRealPoll`) ✔ optimization active in prod | drives below |
| Real full poll `_realWorkerPollTimer` | setInterval **20000 ms** + every 40th light tick (~40 s) | same, `full:true, force_panel_refresh:true` | Symbol-bound | `/status` 27×, worker/status 28× in window (trace FULL-mode sampling) |
| Private-WS readiness poll | setInterval **12000 ms** | `/api/research/hlm/worker/status` | Panel only, no overlays | — |
| SSE state push | server publish on worker/state change (38 sse events / 385 s ≈ 10 s) | server→client push; panel apply with `skipOverlay` (`source==="sse"`, js:4387) | Symbol session | panel updates without overlay refresh request |
| Chart candle polls (research app) | `POLL_MS=5000`, `FORMING_MS=250` | candles/pools endpoints | Per-pane | **No coupling to HLM overlay refresh found** — `refreshOverlaysVisible` calls in research_charts.js are drag-result paths only; pool updates do not trigger order-line refreshes |
| Drag-end / operator actions | on drag end, tab switch (`__researchRefreshOverlays`) | overlays fetch | Symbol | event-driven |

Overlay refresh execution (`loadOverlays`, research_charts.js:14376):
`GET /api/research/overlays?symbol&timeframe` per pane → stale `fetchGen`
guard rejects out-of-order responses ✔ → exclusivity merges with
`pane.pendingOverlays` → `syncOverlays` (ID+fingerprint diff: unchanged
overlays are **not** removed/recreated ✔ code-proven).

Scheduling: `applyRealStateBody` schedules a productive overlay refresh when
`sessionLive || fpChanged` (js:4387ff) — during a REAL session this is
**every light-poll apply**, debounced 140 ms + coalesced
(`scheduleProductiveOverlayRefresh`). Measured: 69 `hlm_overlay_refresh_completed`
in 385 s ≈ **every 5.6 s**, not every 1 s (coalescing + in-flight dedupe in
`refreshRealState`).

### B.2 Flicker mechanism (evidence)

Trace `hlm_overlay_sync_operation` in TG63 shows **stable overlay IDs** with
**alternating prices**: `hedge_open_real` flips **0.04878 ↔ 0.04901**
(7 adds / 3 updates), `hedge_close_25_real` flips **0.04888 ↔ 0.04883**
(122+16 operations) — lines visibly move then return, matching the operator
observation. Since IDs/fingerprints are stable and unchanged payloads are not
recreated, the movement is **price alternation between successive refreshes**,
i.e. competing producers/merges disagree on the authoritative price per cycle:
poll-fetch (`loadOverlays` server rows) vs state-push `syncOverlays` payloads
(`pushMeta` path exists) vs client exclusivity merges against
`pane.pendingOverlays` (stale local copies). The fetch-gen guard protects
within the poll producer only; there is **no cross-producer monotonic guard**
(push vs poll) for HLM kinds, so a stale snapshot from either producer can
temporarily win until the next refresh restores the confirmed price.
Stale async *within* loadOverlays cannot replace prices (guard proven);
cross-producer staleness can.

### B.3 Symbol-scoped optimization

Verified active in production: symbol-bound `ensureRealPoll`
(`_realPollSymbol`, TG53 Plan A lineage), symbol-scoped overlay refresh
(`__researchRefreshOverlaysForSymbol(key)`), SSE overlay-skip. Unrelated
symbols do not trigger DOGEUSDT HLM refreshes; pool/candle polls do not call
HLM overlay refresh (code-proven above).

### B.4 Minimal separation proposal (only if pursued later; NOT implemented)

Single-writer rule for HLM overlay kinds: poll-fetch (`loadOverlays`) as the
sole producer into `syncOverlays` for `hlm_exit_kind` rows; state-push
payloads must not call `syncOverlays` for those kinds (panel data only), or
push-applied overlays must carry the same `fetchGen`/revision guard keyed on
session `state_revision`. Either is a small, contained change in
`research_charts.js` push handling — **deferred until A is resolved** per
assignment; evidence (alternating sync-op prices) justifies the proposal but
per-flip producer attribution is limited because poll-path sync ops emit
without `diagMeta` (update_kind=None rows).

### B.5 Missing evidence (B)

Browser paint-level capture not available (trace is sync-operation level —
sufficient for mechanism, not for pixel timing). Per-flip producer attribution
(push vs poll) partially obscured by missing diagMeta on poll-path ops.

---

## Verdicts

- **A:** `TG59_REHEDGE_ROOT_CAUSE_CONFIRMED` — deterministic generation-1
  `orderLinkId` reuse across trade generations
  (`hlm_live_rehedge_prepare_v1.py:27` omits `generation`); Bybit 110072;
  terminal REJECTED lifecycle state prevents retry. Not caused by TG56/TG57/TG58.
  Minimal fix §A.6(1) (thread trade_generation, mirrors hedge-open `g63` pattern).
- **B:** Refresh cadence measured (light poll 1 s → coalesced overlay refresh
  ≈5.6 s; full poll 20 s; SSE ≈10 s panel-only; pools uncoupled). Flicker =
  cross-producer price alternation at sync level (stable IDs, proven guard
  within poll path; no cross-producer guard). Separation proposal §B.4 deferred
  until A is fixed. No frontend changes made.

STOP — awaiting approval. No functional changes, restarts or exchange writes.
