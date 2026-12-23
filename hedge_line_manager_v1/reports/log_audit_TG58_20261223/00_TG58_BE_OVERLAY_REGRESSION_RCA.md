# TG58 — LIVE BE Overlay Regression RCA

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / PRODUCTION_READ_ONLY / ROOT_CAUSE_ANALYSIS.
- **Production authority:** TG57 `44a27613`. **Last good baseline:** TG56 `5e6ac3d1`.
- READ_ONLY. Active REAL session not interfered with; SHORT PRIMARY untouched.

## Operator observation — verification

Confirmed exactly. Session is setup `hlm-dogeusdt-baee881d` (`-live`), **TG61**
(trace 17:35:12–17:39:42Z, screenshot 17:37Z inside window; retired to TG62 at
17:39:42Z). Long 500 @ 0.04866, short 250 @ 0.04861, BE center `0.04887090`
(matches Trading Box), BE sync `writes=2` at 17:35:42Z, Bybit orders placed
(REAL audit `trading_stop_sync` long_tp 17:35:40Z / short_sl 17:35:42Z).
Chart overlays throughout TG61: **zero** `combined_be`/`long_tp`/`short_sl`
kinds in every refresh (kinds present only: zone, entries, hedge_open/close_25_real,
re_hedge_real) — position/Partial-TP/Re-Hedge lines visible, BE lines absent. ✔

## 1. Log inventory

Runtime root `dashboard/research_charts/user_data/`. Trace `ts_utc` Zulu.

| Source | Path | Window | Relevant events | Findings |
|---|---|---|---|---|
| Execution trace | `hlm_execution_trace_v1/DOGEUSDT_…baee881d-live_e2e_execution_trace.jsonl` | TG61 17:35:12–17:39:42Z (3,432 TG61 rows) | 34× `real_dynamic_exits_armed`; BE plan every tick (`be_center 0.04887090`, then `exit_revision_current`); sync applied writes=2 17:35:42Z; ~90 `hlm_overlay_refresh_completed` | BE/arm events repeat every tick (re-arm); overlay kinds never contain BE kinds. Status payloads: `exit_levels.exit_phase='initial'` throughout despite BE sync; `long_tp_price/short_sl_price=0.04888` present from 17:35:57Z. |
| REAL audit | `hlm_live_real_audit_v1/DOGEUSDT_…baee881d-live_real_audit.jsonl` | 17:35–17:39Z (93 lines `17:3x`) | `trading_stop_sync` 17:35:40Z (lt) / 17:35:42Z (ss) | Exchange BE placement confirmed — orders correct, not an exchange/planner defect. |
| Session store | `hlm_live_real_exec_v1/DOGEUSDT_…baee881d-live_real_exec.json` | current (TG62, post-retirement) | — | TG62 doc `dynamic_exits_armed=False`, legs empty (post-closure state; TG61 doc overwritten at retirement — TG61 disk state proven via trace status payloads instead). |
| Observability | `hlm_observability_v1/{hlm_app,chart,persistence,…}.log` | 17:35–17:39Z targeted | hlm_app 316, chart 5, persistence 45 generic lines | No BE-overlay errors; nothing contradicting trace. |
| Frontend diagnostics (in trace) | `hlm_overlay_refresh_completed` rows | TG61 full | ~90 refreshes | Frontend alive, polling/rendering normally; BE kinds absent from payloads it receives — rendering is not the defect. |
| Worker/WS/REST (in trace) | `real_be_exit_plan/sync_*`, `positions_normalize` | TG61 full | plan per tick, writes=2 once | Planner in-memory state correct every tick (BE targets, revision-current skips). |

Missing evidence: TG61 disk session snapshot no longer exists (retired to TG62);
disk content reconstructed from status payloads + re-arm trace (arm function
early-returns when flag present in loaded doc — 34 arms ⇒ flag absent on disk
every tick). No other gaps.

## 2. Chronology (TG61)

| Time | Event |
|---|---|
| 17:35:12–38 | Entry/hedge fills; BE armed in-memory per tick (34 arm events total); `initial_long_tp` overlay present until 17:35:46 |
| 17:35:39 | Plan: be_center 0.04887090, targets None (BE calc) |
| 17:35:40–42 | Exchange BE placement both legs (audit), sync writes=2 |
| 17:35:46+ | Overlay kinds drop `initial_long_tp`, BE kinds **never appear**; status `exit_phase='initial'` |
| 17:35:50–17:39:27 | Every tick: re-arm → plan (revision-current) → persist (flag dropped) → status/overlay from disk (no flag) |
| 17:39:42 | Flat/retired → TG62 |

## 3. Per-overlay trace — first missing component (identical for all three)

For Combined BE, Long TP, Short SL alike:

1. Hedge fill ✔ (accounting events) → 2. BE calc ✔ (`0.04887090`) →
3. Exchange placement ✔ (writes=2, audit) → 4. Confirmations ✔ →
5. Persisted exit legs ✔ (status `long_tp_price/short_sl_price=0.04888` from
17:35:57Z — legs ARE on disk) → 6. **Lifecycle/phase state ✘ FIRST MISSING:**
disk session `dynamic_exits_armed` never persisted; status phase stays
`'initial'` → 7. API payload has prices but phase=initial →
8. `append_real_be_exit_overlays` gate `if dynamic and be_price:` false →
**zero BE rows generated** → 9. Frontend receives none (renders correctly what it gets).

Prices are present; lifecycle state on disk is wrong; rendering predicate is
correct given that state. Defect layer: **worker persistence (TG57 owned-diff sites)**.

## 4. Root cause

`arm_dynamic_exits_on_session` (`hlm_live_real_exit_lifecycle_v1.py`) sets
`sess_doc["dynamic_exits_armed"]=True` in memory (bridge TG57-candidate
`hlm_live_real_worker_bridge_v1.py:897/:901`). In TG56 this reached disk via the
post-fill whole-document persist (`session_patch=dict(sess_doc)`) and the early
whole-doc persist. TG57 replaced those sites with field-scoped owned-diff
patches whose key sets (`_WS_INGEST_SESSION_OWNED_KEYS` = TG56 P1HFG 15 keys +
`order_authority`; TG56 post-P1HFG set likewise) **do not contain
`dynamic_exits_armed`** — so the flag is computed every tick and discarded at
persist time. Originating write site: post-fill
`_persist_owned_session_field_delta(...)` call (TG57 bridge, candidate numbering
~`:1016`; prod TG57 `44a27613` equivalent), root omission in
`_WS_INGEST_SESSION_OWNED_KEYS`/`_P1HFG_WORKER_OWNED_SESSION_KEYS` definitions
(bridge `:169-196` candidate numbering). Every other TG57 change is exonerated
by evidence: projector removal (overlay gate reads session flag, not exit_state;
exit_state arming still persists via `arm_dynamic_exits`), WS-owned `exit_legs`
removal (legs demonstrably on disk with correct prices), post-fill/closure
patches (same omission family — flag missing from all owned sets).

## 5. TG56 vs TG57 isolated reproduction (genuine overlay path)

`/tmp/tg58_overlay_probe.py` (isolated store, real `arm_dynamic_exits_on_session`,
real persist sites, real `append_real_be_exit_overlays` on **disk-reloaded** doc):

- TG57 path (owned-diff): disk `dynamic_exits_armed=None`, next-tick re-arm
  returns True again, overlay kinds = `['short_entry_real']` — **BE rows absent**.
- TG56 path (whole-doc): disk flag `True`, kinds =
  `['combined_be','long_tp','short_entry_real','short_sl']` — **BE rows present**.

Byte-for-byte the production divergence. 

## 6. Why previous tests missed it

Candidate/final-QA tests seeded `dynamic_exits_armed=True` directly in fixtures
(e.g. simplified suite line 81) and asserted confirmed-price equality via
`build_real_exit_levels`/`confirmed_exit_price` on **in-memory** docs. None
exercised the arm→persist→reload→overlay-generation round trip, and none
asserted overlay *existence* from a disk-reloaded session. A correct
`confirmed_exit_price` alone was treated as chart proof — it is not: the gate
is the persisted phase flag.

## 7. Minimal correction plan (for approval — not implemented)

One-line ownership addition, reusing TG57's own machinery:

```python
_P1HFG_WORKER_OWNED_SESSION_KEYS = (
    ...,
    "dynamic_exits_armed",   # added
)
```

`_WS_INGEST_SESSION_OWNED_KEYS` and `_CLOSURE_SESSION_OWNED_KEYS` spread the
P1HFG tuple, so all three TG57 sites (early-WS diff baseline = tick-load
snapshot, post-fill diff, closure diff) pick the flag up with no other change.
Persistence semantics: flag flips False→True once per relevant fill (arm after
confirmed fill); diff includes it exactly on that tick; operator never writes
it; no price fields involved — TG55/TG56/TG57 lost-update protections, manual
override stability, independent legs and post-fill BE placement (lifecycle
byte-identical planner) all unaffected.

Regression tests to add:
1. Arm→post-fill-delta persist→reload: `dynamic_exits_armed is True`; second arm = no-op (no re-arm event).
2. Genuine overlay path: `append_real_be_exit_overlays` on disk-reloaded post-arm session contains `combined_be`, `long_tp`, `short_sl` kinds at confirmed prices (the §5 probe as a test).
3. Full TG55/TG56/TG57 suites + planner post-fill suite unchanged (58 passed baseline for this candidate lineage).
4. LIVE acceptance (operator): TG61-shaped session — assert BE kinds present in overlay refreshes and chart lines visible at BE/dragged prices.

Rejected alternatives: gating overlay on exit_state file (reintroduces second
authority TG57 deliberately removed); frontend changes (frontend is faithful);
projector restoration (wrong store, proven irrelevant above).

## Verdict

`TG58_BE_OVERLAY_REGRESSION_ROOT_CAUSE_CONFIRMED`

Root cause: TG57 field-scoped persistence omits `dynamic_exits_armed` from every
owned-key set, so the dynamic-phase flag set in memory each tick never reaches
disk; `append_real_be_exit_overlays` correctly refuses BE rows for a session
whose persisted phase is still `initial`. Exchange orders, legs and prices were
correct throughout. Minimal fix: add the key to
`_P1HFG_WORKER_OWNED_SESSION_KEYS` (one line, flows to all TG57 sites) + the
round-trip overlay regression tests above.

STOP — awaiting approval. No changes made.
