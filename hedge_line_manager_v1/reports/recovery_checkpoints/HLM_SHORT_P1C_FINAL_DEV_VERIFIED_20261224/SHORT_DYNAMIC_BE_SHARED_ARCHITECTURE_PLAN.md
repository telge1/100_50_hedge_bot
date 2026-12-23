# SHORT Dynamic BE — shared architecture plan (READ_ONLY)

**Baseline:** **R22** `34d1e9b5` **`SHORT_P1C_FINAL_DEV_VERIFIED`**  
**LONG reference (behavioral, not byte port):** TG60 **R15** `4b670573`  
**Status:** **`SHORT_DYNAMIC_BE_SHARED_ARCHITECTURE_PLAN_READY`** — **NOT_RELEASED** for implementation  
**Principle:** One shared BE chain; **no** separate SHORT-BE engine. **SHORT primary:** `short_tp` + `long_sl` (hedge SL on long leg).

---

## 1. End-to-end chain (LONG @ TG60 — target semantics)

| Step | Component | Role |
|------|-----------|------|
| 1 | Worker fill ingest + `arm_dynamic_exits_on_session` | Hedge fill arms phase transition |
| 2 | `dynamic_exits_armed` + `hlm_exit_phase_v1` / bridge persist (TG58) | Session + exit-state persistence |
| 3 | `compute_combined_be` → `hlm.strategy.break_even` | Direction-agnostic BE math |
| 4 | `composite_exit_revision` + `should_skip_automatic_exit_sync` | Recompute only on new fill / revision (TG57) |
| 5 | `plan_dynamic_be_exit_sync` + `dl007_be_tick_exit_prices` | TP/SL targets from tradeable BE |
| 6 | `hlm_exit_trading_stop_v1` + cancel/replace | Native trading-stop prepare |
| 7 | `sync_dynamic_exits_to_real_exchange` + executor | Submit + REST/WS confirm |
| 8 | `hlm_live_real_exit_leg_v1` | Exchange-confirmed price authority |
| 9 | `bind_manual_override_meta` + operator amend paths | Independent leg drag (TG55/TG57) |
| 10 | Partial TP / re-hedge lifecycle (coordinator S5–S8) | Fills → BE replan |
| 11 | Terminal exit + `TRADE_EXIT_ORDER_CLEANUP` / opening cancel | P1C-complete on SHORT |
| 12 | Preview + chart overlays + `enrich_hlm_status_from_real_session` | Trading box projection |

---

## 2. SHORT @ `34d1e9b5` — gap matrix

| Area | State | Notes |
|------|--------|------|
| Combined BE calculator | **Verified shared** | `hlm_combined_be_v1` / `hlm.strategy.break_even` — direction-agnostic |
| Initial primary TP (`short_tp`) | **DEV_VERIFIED** | P1B Step 2 + P1C; `build_full_primary_tp_trading_stop` + profile |
| Initial-phase lifecycle / DL007 / REAL cleanup | **DEV_VERIFIED** | P1C §5.11–§5.12 |
| Persistence trio (TG56–58) | **DEV_VERIFIED** | §5.6 @ R17 bytes; SHORT-ported tests 19/19 |
| `dynamic_exits_armed` arm on hedge fill | **Present, LONG-path tested** | `arm_dynamic_exits_on_session` — SHORT hedge fill wiring **not** independently verified in pytest |
| Coordinator `DYNAMIC_BE_EXIT_SYNC` | **Blocked for SHORT** | `SHORT_PRIMARY_UNSUPPORTED_PHASE` @ S5; `coordinator_direction._SHORT_PRIMARY_BLOCKED` + write gate |
| `_dynamic_be_exit_eligible` | **LONG-shaped** | Requires `long_q > 0 and short_q > 0` unless already armed — wrong leg pairing for SHORT-primary hedge fill |
| `plan_dynamic_be_exit_sync` | **LONG-hardcoded legs** | Always plans `long_tp` + `short_sl`; no `short_tp` + `long_sl` branch |
| `build_e2_full_short_sl_trading_stop` | **Hedge SL for LONG-primary** | **No** `build_*_long_sl_trading_stop` for SHORT-primary hedge (positionIdx=1 SL) |
| `dl007_be_tick_exit_prices` keys | **LONG naming** | Returns `long_tp_price` / `short_sl_price`; SHORT needs semantic map to `short_tp` / `long_sl` |
| `plan_real_dynamic_exit_sync` | **Partial LONG bias** | Clears `short_sl_price` when `short_qty<=0` — incorrect when short is **primary** flat but long hedge open |
| `build_real_exit_levels` / overrides | **Partial** | Manual mirror includes `short_tp` for SHORT; dynamic exit levels still `long_tp`/`short_sl` keys |
| Worker bridge dynamic BE block | **Wired but gated off** | Calls `dynamic_be_exit_worker_writes_authorized` — coordinator denies SHORT |
| REAL overlay / chart BE projection | **LONG TG9 tests** | `test_hlm_real_be_exit_overlay_integration_v1.py` — LONG ledger shape |
| TG59 re-hedge order IDs | **No SHORT blocker** | Order-link generation is setup/generation scoped; verify parity in implementation QA |
| TG60 chart stabilization | **No BE chain delta** | Poll/revision guard JS only — **no** functional dependency for SHORT Dynamic BE port |

---

## 3. BE overlay test failures (pre-existing)

| Test | Root cause (READ_ONLY) |
|------|-------------------------|
| `test_tg9_sync_persists_both_confirmed_legs` | LONG-primary TG9 session; overlay/status enrichment — fails when exchange write guard blocks trading-stop submit under current env patches |
| `test_independent_native_exit_drag_paths` | Direct `submit_trading_stop_prep` for E1/E2; **`ok: False`** with `HLM_FORBID_LIVE_EXCHANGE_WRITES` / guard message despite partial patches |

**Relevance to SHORT Dynamic BE:** These tests exercise **LONG** leg builders (`long_tp`, `short_sl`) and global write-guard interaction. They are **not** SHORT-primary coverage; fix or waive separately. They do **not** block architecture planning but **must** be addressed before claiming full shared-chain REAL acceptance (LONG parity regression).

---

## 4. Minimal implementation plan (single assignment proposal)

**Name:** `SHORT_P1B_STEP_3_DYNAMIC_BE_SHARED_EXIT_SYNC` (working title)  
**Parent baseline:** **R22** `34d1e9b5`  
**Coordinator release:** **After** Agent 4 plan QA — separate §5 permit (not in this document).

### 4.1 Production files (ordered)

| Order | File | Change |
|-------|------|--------|
| 1 | `src/hlm/core/direction/profile.py` (or small `be_exit_legs.py` under `hlm.core.direction`) | **Add** profile accessors: `primary_tp_leg`, `hedge_sl_leg`, DL007 price key mapping (no second engine) |
| 2 | `dashboard/research_charts/hlm_exit_decisions_v1.py` | **Parametrize** `dl007_be_tick_exit_prices` output keys OR thin adapter mapping to profile legs |
| 3 | `dashboard/research_charts/hlm_exit_trading_stop_v1.py` | **Add** `build_full_hedge_sl_trading_stop` for long SL (positionIdx=1) mirroring E2 pattern |
| 4 | `dashboard/research_charts/hlm_exit_sync_v1.py` | **Extend** `plan_dynamic_be_exit_sync(..., profile)` — plan `short_tp`+`long_sl` when SHORT primary; preserve LONG byte path behind `LONG_PRIMARY_PROFILE` |
| 5 | `dashboard/research_charts/hlm_live_real_exit_lifecycle_v1.py` | Profile-aware `build_real_exit_levels`, `exit_targets_from_plan`, `should_skip_automatic_exit_sync`, `plan_real_dynamic_exit_sync` |
| 6 | `src/hlm/core/trading_manager/coordinator_direction.py` | **Remove** `DYNAMIC_BE_EXIT_SYNC` from SHORT block list; keep `ENTRY_LIMIT_AMEND` blocked until separately released |
| 7 | `src/hlm/core/trading_manager/coordinator_evaluate.py` | Profile-aware `_dynamic_be_exit_eligible`; remove `SHORT_PRIMARY_UNSUPPORTED_PHASE` deny for dynamic BE; retain hedge-fill gating (no BE before hedge fill) |
| 8 | `dashboard/research_charts/hlm_live_real_exit_leg_v1.py` | REST/trading-stop field map for `long_sl` leg if missing (mirror `short_tp` / `short_sl` patterns) |
| 9 | `dashboard/research_charts/hlm_live_real_exit_sync_v1.py` | Ensure submit path uses profile leg set (likely thin — verify dispatch) |
| 10 | `dashboard/research_charts/hlm_live_preview_sync_v1.py` + overlay projection | SHORT dynamic BE lines in chart/box (reuse existing overlay kinds with profile mapping) |

**Explicitly frozen unless plan revised:** worker bridge **behavior** changes only via existing hooks; no new stores; no evidence-store edits.

### 4.2 Tests (single bundle)

| Module | Purpose |
|--------|---------|
| New `test_hlm_short_dynamic_be_exit_sync_v1.py` | Coordinator allow + prepare + mock executor path post-hedge-fill |
| Extend `test_hlm_short_p1b_step2_*` or new REAL chain file | Nine-path analog: arm → plan → sync → REST confirm for `short_tp`/`long_sl` |
| Port selected nodes from `test_hlm_tg8_real_be_execution_path_v1.py` | SHORT-primary profile variant |
| `test_hlm_tg57_planner_post_fill_be_targets_v1.py` | Add SHORT-primary parametrized cases (fill-gated recompute) |
| Regression | Mandatory SHORT bundle + Step 2 + P1C **9/9** + persistence **19/19** |

### 4.3 Dependencies

- **Requires:** R22 P1C cleanup + Step 2 REST confirm + §5.6 persistence (done).
- **Does not require:** TG60 JS merge into SHORT (chart poll guard optional hygiene).
- **TG59:** validate re-hedge `order_link_id` ownership under SHORT profile in implementation QA only.

### 4.4 LONG parity criteria

- LONG-primary: existing TG8/TG9/TG57 pytest nodes unchanged in outcome (or explicit profile-parametrized duplicate).
- Same coordinator action `DYNAMIC_BE_EXIT_SYNC`; same executor entrypoints; same `dynamic_exits_armed` semantics; hedge SL **only after** confirmed hedge fill.
- No new authorization type; extend existing gates profile-parametrically.

### 4.5 Acceptance

- Coordinator enforcement **on**: `DYNAMIC_BE_EXIT_SYNC` allowed only S5+ with both legs economically open per profile.
- BE recompute only when `composite_exit_revision` changes after relevant fill (TG57 skip semantics).
- Exchange-confirmed prices on `short_tp` and `long_sl` for SHORT PRIMARY REAL mock chain.
- No premature hedge SL during initial phase (before hedge fill).

---

## 5. STOP

**No implementation authorized** until operator approves §5 permit + Agent 4 plan QA.