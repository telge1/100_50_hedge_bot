# HLM V1 SHORT primary — S4 research and implementation plan (revised)

**Status:** `HLM_V1_SHORT_PRIMARY_S4_REVISED_IMPLEMENTATION_PLAN_READY`  
**Prior status:** `HLM_V1_SHORT_PRIMARY_S4_RESEARCH_IMPLEMENTATION_PLAN_READY` (superseded on trigger + immutability corrections)  
**Branch:** `feature/hlm-short-s2-v1`  
**Implementation baseline:** `afab1ee3` (S3A accepted)  
**LONG personally REAL-verified reference:** `0bc51292` (`HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210`)  
**S4 implementation:** not authorized (this document only).

---

## Revision summary (operator review 2026-12-11)

1. **Trigger directions:** Corrected to match operator strategy and traced LONG execution at `0bc51292` (not the erroneous first-draft S4 summary, and not the S2 `planned_*` helpers where they diverge).
2. **Direction immutability:** Stricter worker contract proposed; must land **before** S4 hedge lifecycle wiring.
3. **Quantity contract:** unchanged (400 / 200 / 100 / 100 / 100).

---

## 1. Existing LONG-primary lifecycle reference (`0bc51292`)

Same shared engine: coordinator → prepare → ownership → WS → merge → ledger → session/lifecycle.

| Phase | Central state | LONG execution (verified) |
|------|---------------|---------------------------|
| Initial hedge | `S4_HEDGE_PENDING` | Chart/sim line `hedge_open_50`; default `down` (`hlm_hedge_schema_v1.DEFAULT_DIRECTION_BY_ACTION`); `prepare_sell_stop_market_conditional` → Sell, idx 2, Bybit `triggerDirection=2` (falling) |
| Partial hedge TP | `S6` / `S7` | Auto: `_first_partial_tp_prep` → trading-stop Partial **takeProfit** on idx 2 short (price **falls**). Manual/chart: `hedge_close_25` line with explicit `trigger_direction` (SIM: `down`, `test_hlm_p10d_manual_sim_close_rest_v1.py`) |
| Rehedge | `S8` | `process_automatic_rehedge_v1`: line `trigger_direction` or **`DIRECTION_DOWN` default**; `prepare_automatic_rehedge` → Sell stop idx 2; rehedge price **below** partial TP (`hlm_live_rehedge_validation_v1.rehedge_below_partial_tp`) |
| Close rest | `S8` → flat hedge | `process_automatic_close_rest_v1`: crossing check **`DIRECTION_UP`**; `prepare_automatic_close_rest` → **`short_close_buy_stop_market_conditional`**, idx 2, **`trigger_direction=1` (rising)** — Buy to close remaining short on **upward** reversal |

**Qty rules (accepted, unchanged):** `partial_close_25_qty(Q0)`; auto partial TP `first_hedge_partial_tp_qty(cum_hedge)` (= 50% of cum hedge = 25% Q0 when hedge is 50%).

---

## 2. Trigger direction investigation (Issue A)

### 2.1 Operator strategy-level matrix (binding for SHORT mirror)

| Action | LONG primary (strategy) | SHORT primary (strategy) |
|--------|-------------------------|---------------------------|
| Initial hedge | Sell, price **falls** (DOWN) | Buy, price **rises** (UP) |
| Partial hedge TP | **Downward** movement (25% Q0) | **Upward** movement (25% Q0) |
| Rehedge | Sell, continued **down** beyond rehedge level | Buy, continued **up** beyond rehedge level |
| Close rest | Buy, **upward** reversal (close remaining short) | Sell, **downward** reversal (close remaining long) |

### 2.2 Verified LONG execution evidence (`0bc51292`)

| Action | Chart / schema default | Strategy movement | Order | Type / mechanism | Internal `trigger_direction` | Exchange `triggerDirection` | Notes |
|--------|------------------------|-------------------|-------|------------------|------------------------------|----------------------------|--------|
| `hedge_open_50` | `DEFAULT_DIRECTION_BY_ACTION` → **down** | Falling | Sell | Sell stop market | `down` → `_bybit_trigger_direction` **2** | 2 | `hlm_live_conditional_prepare_v1.prepare_sell_stop_market_conditional` |
| `hedge_close_25` (1st) | Operator assigns line (required) | Falling (profit on short) | — | Trading-stop Partial **TP** idx 2 | Chart line (SIM: **down**) | N/A (TP trigger) | `hlm_hedge_execution_v1._first_partial_tp_prep` |
| `re_hedge_50` | Default **down** if line omits | Continued down | Sell | Sell stop market idx 2 | `rh_line.get(...) or DIRECTION_DOWN` | 2 default | `hlm_live_rehedge_execution_v1` L144; `prepare_automatic_rehedge` L26 |
| `hedge_close_rest` | Auto offset from hedge entry | Upward reversal | **Buy** | Buy stop close short idx 2 | Hardcoded **`DIRECTION_UP`** in execution | **1** in prepare | `hlm_live_close_rest_execution_v1` L163–165; `prepare_automatic_close_rest` L32 |

Schema defaults (`hlm_hedge_schema_v1.py` L32–37): `re_hedge_50: down`, `hedge_open_50: down` — **aligned** with execution.

SIM evidence: `test_hlm_p10d_manual_sim_close_rest_v1.py` — partial TP `direction="down"`, close rest `DIRECTION_UP`; rehedge at lower price than partial TP.

### 2.3 Origin of first-draft S4 discrepancy

| Source | Rehedge LONG | Close rest LONG | Classification |
|--------|--------------|-----------------|----------------|
| **First S4 research draft** | Said Sell **UP** | Said UP for SHORT close rest only; confused LONG/SHORT close rest | **A — incorrect research summary** |
| **`planned_rehedge_trigger_direction` / `planned_close_rest_trigger_direction`** (`hlm_direction_config_v1.py` L297–308) | Says **UP** / **DOWN** | Marked “preparation contracts only; not wired to execution” | **B — S2 helpers disagree with verified LONG execution**; do **not** use for S4 wiring |
| **`0bc51292` automatic + chart paths** | Sell **DOWN** | Buy **UP** | **Authoritative for mirror** |
| **LONG REAL codebase at baseline** | Matches table §2.2 | Matches table §2.2 | **Not D** — operator intent matches **verified execution**; no LONG strategy change |

**S4 SHORT mirror (implementation target — strategy + LONG execution symmetry):**

| Action | Order side | idx | Strategy trigger | Prepare mirror (to implement) |
|--------|------------|-----|------------------|-------------------------------|
| Partial TP | Sell reduce long | 1 | **UP** | Partial trading-stop **TP** on long (mirror short TP) |
| Rehedge | Buy | 1 | **UP** | `prepare_buy_stop_market_conditional`, default **up** if line omits |
| Close rest | Sell close long | 1 | **DOWN** | Mirror `short_close_buy_stop_market` → **long close sell stop**, `trigger_direction=2` |

**Validation geometry (mirror):** LONG rehedge below partial TP → SHORT rehedge **above** partial TP (up continuation).

### 2.4 `resolve_action_qty` trigger guards (LONG today — SHORT must mirror)

- `hedge_close_rest`: requires `trigger_direction == DIRECTION_UP` (LONG, short leg) — `hlm_live_qty_state_v1.py` L171–172.  
- Partial TP reuse: requires `DIRECTION_DOWN` (LONG).  
- SHORT S4: add parallel guards on **long** leg with **UP** first partial / reuse rules mirrored per LONG semantics.

**Do not modify `0bc51292` LONG execution modules.** SHORT additions are parallel branches only.

---

## 3. LONG vs SHORT direction matrix (implementation contract)

| Action | LONG (`0bc51292`) | SHORT (S4 mirror) |
|--------|-------------------|-------------------|
| `HEDGE_OPEN_50` | Sell stop **DOWN**, idx 2 | Buy stop **UP**, idx 1 (S3) |
| `HEDGE_CLOSE_25` | Partial close short, idx 2, **down**-ward TP semantics | Partial close long, idx 1, **up**-ward TP semantics |
| `RE_HEDGE_50` | Sell stop **DOWN**, idx 2 | Buy stop **UP**, idx 1 |
| `HEDGE_CLOSE_REST` | Buy stop **UP**, idx 2 (close short) | Sell stop **DOWN**, idx 1 (close long) |

Quantities: §4 below (unchanged).

---

## 4. Authoritative quantity calculations

| Step | Rule | SHORT @ Q0=400 |
|------|------|----------------|
| Initial hedge | 50% confirmed primary | 200 long |
| Partial TP | 25% Q0 (prepare) / 50% cum hedge (auto) | 100 |
| Rehedge | `max(0, 0.5×Q0 − long_hedge)` | +100 |
| Close rest | remaining long after partial TP | 100 |
| Primary | unchanged | 400 short throughout S4 |

---

## 5. Coordinator and lifecycle transitions

Unchanged from prior plan: reuse `S3_SHORT_CONFIRMED` → `S4`–`S8`; mirror hedge-leg qty in `S8` using **long_qty** when `primary_side==short`.

---

## 6. Session direction immutability (Issue B)

### 6.1 Required contract

- Direction established at authoritative session/setup init (`live_prepare` / REAL session open / explicit `primary_side` on preview+session agreement).
- **Immutable** for trade lifecycle; prepare already enforces via `direction_change_forbidden` (`hlm_direction_config_v1.py` L210–244).
- **`MAIN_SHORT_OPEN` must never convert an established LONG session to SHORT.**
- Preview alone cannot override session `primary_side`.
- Conflicting metadata → **fail closed** (no silent `primary_side` / `bias` rewrite).
- Legacy docs without `primary_side` keep S2 default (`primary_side_from_preview` → long) until an **explicit** migration contract applies — not WS tags alone.

### 6.2 Current S3A defect

`hlm_worker_engine_v1.py` (~355, ~395) treats `preview_primary == "short"` or `action == MAIN_SHORT_OPEN` as sufficient to write `sess["primary_side"] = "short"` even when `sess_primary == "long"`.

### 6.3 Narrow correction proposal (pre-S4 code — not authorized here)

Add helper (module-local or `hlm_direction_config_v1.py` read-only):

```python
def resolved_session_primary_for_accounting_sync(
    *,
    session_doc: dict[str, Any],
    preview_doc: dict[str, Any] | None,
    action: str,
) -> tuple[str | None, str | None]:
    """Returns (primary_side or None, block_reason or None). None side = do not write direction fields."""
```

**Rules:**

1. If `sess_primary` in (`long`, `short`): if `preview_primary` and `preview_primary != sess_primary` → `(None, "PRIMARY_DIRECTION_CONFLICT")`.
2. Else return `(sess_primary, None)` — **never change** established side on hedge fills.
3. If `sess_primary` empty and `action == MAIN_SHORT_OPEN`: allow `short` **only if** `preview_primary != "long"` (conflict if preview says long).
4. If `sess_primary` empty and `action == MAIN_LONG_OPEN`: symmetric → `long` only if `preview_primary != "short"`.
5. If `sess_primary` empty and hedge action: **no direction write**; accounting sync only if `preview_primary` and `action` are consistent with that preview (optional) or skip session write.
6. **Never** set `primary_side=short` when `sess_primary==long` for any action.
7. Legacy repair: optional numeric `accounting` sync without mutating `primary_side` unless operator-defined migration flag (out of scope for automatic S3A repair).

**Worker changes (`hlm_worker_engine_v1.py`):**

- Replace `short_primary = action == MAIN_SHORT_OPEN or ...` with `resolved_session_primary_for_accounting_sync(...)`.
- Split **accounting** sync from **direction** sync: update `accounting` only when resolved side matches action semantics (e.g. `HEDGE_OPEN_50` on SHORT session).
- `MAIN_SHORT_OPEN` block (~389–404): gate `primary_side`/`bias` writes on rule 3; if `sess_primary=="long"` → skip direction write entirely (fill should have been quarantined at ownership if wrong setup).

**Dependencies:** none required beyond worker; optional trace event `direction_sync_blocked`.

### 6.4 Focused immutability verification (add before S4)

| # | Scenario | Expected |
|---|----------|----------|
| 1 | SHORT session, `MAIN_SHORT_OPEN` fill | `primary_side=short`; accounting updated |
| 2 | SHORT session, `HEDGE_OPEN_50` fill | accounting updated; direction unchanged short |
| 3 | LONG session, preview `primary_side=short` conflict | no `primary_side` flip; sync blocked / trace |
| 4 | LONG session, `MAIN_SHORT_OPEN` event (wrong setup) | no direction flip; prefer quarantine; no short accounting on long session |
| 5 | Legacy LONG session (no `primary_side`, default long) | remains long; hedge fills don't force short |
| 6 | LONG entry lifecycle `MAIN_LONG_OPEN` | remains long |

---

## 7. Current SHORT S4 blockers (unchanged list)

Coordinator deny `S5`–`S8`; prepare/ledger/qty/mock gaps as in prior plan §3 — see git history of this file. Trigger wiring must follow **§2–3**, not S2 `planned_*` helpers.

---

## 8. Implementation sequence (updated)

1. **Direction immutability narrow fix** (`hlm_worker_engine_v1.py` + tests §6.4) — **pre-S4 gate**.
2. Ledger + merge `primary_side` plumbing.
3. `resolve_action_qty` + prepare (SHORT partial/rehedge/close rest per §3).
4. Coordinator allowlist + `S6`–`S8` hedge-leg mirror.
5. `hlm_hedge_execution_v1` SHORT auto partial TP (UP / long idx).
6. Mock adapter (Sell idx 1 reduce long; direction-aware stops).
7. Session accounting sync for lifecycle fills (direction rules from §6).
8. S4 mock lifecycle tests §9 + trigger direction assertions.

---

## 9. Focused verification (S4 + additions)

**Lifecycle (unchanged):** A–H from prior plan (400→200→100, rehedge, close rest, reconcile, dedupe, LONG slice, REAL START blocked).

**Add:**

| Case | Assertion |
|------|-----------|
| I | SHORT partial TP prep uses **up** strategy / TP on long idx 1 |
| J | SHORT rehedge prep: Buy stop, default **up**, rehedge trigger above partial TP |
| K | SHORT close rest: Sell stop **down**, idx 1 |
| L | Immutability §6.4 cases 1–6 |

Post-implementation acceptance: `HLM_V1_SHORT_PRIMARY_S4_HEDGE_LIFECYCLE_MOCK_VERIFIED`.

---

## 10. Risks and deferred work

- **S2 `planned_rehedge` / `planned_close_rest`:** Wrong vs `0bc51292` for LONG; do not wire to execution; optional doc-only comment in S4 — **do not change LONG behavior**.
- **S2 test** `planned_close_rest_trigger_direction(SHORT)==UP` conflicts with operator matrix (**DOWN** for SHORT close rest); update test when implementing SHORT close rest, not before.
- SIM/LIVE lane, S5/S6, REAL SHORT — unchanged from prior plan.

---

## 11. S4 implementation readiness

**Revised plan ready for operator review:** `HLM_V1_SHORT_PRIMARY_S4_REVISED_IMPLEMENTATION_PLAN_READY`.

**Recommended approval bundle:**

1. Immutability pre-fix (§6).  
2. S4 hedge lifecycle (§8 steps 2–8) per corrected trigger matrix (§3).

**S4 implementation remains unauthorized** until explicit operator approval.

---

## Recovery preservation

Preserve S2/S3/S3A recovery tags and LONG freeze `0bc51292`. No changes to verified LONG execution at baseline.