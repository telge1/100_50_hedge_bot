# P1HE-D — Unexpected Hedge Action Line Duplication (Root Cause Verified)

**Status:** `HLM_P1HED_UNEXPECTED_HEDGE_LINES_ROOT_CAUSE_VERIFIED`  
**Production code:** `8517cd50` · **MainPID:** `2438792`  
**Symbol:** `DOGEUSDT` · **Active registry setup:** `hlm-dogeusdt-baee881d`  
**Mode:** read-only · `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`  
**No exchange writes, no drawing deletes, no session changes, no restart.**

---

## Executive summary

The six identical **「Hedge Open 50% ↓ @ 0.09000 · DRAFT」** rows in the Hedge Manager are **six persisted chart hlines** in production `drawings.json`. They are **not** exchange orders, **not** in the active LIVE preview `action_lines`, and **not** caused by P1HE-C flat-position reconciliation or browser refresh overlay duplication.

**Root cause:** Pytest fixtures in `test_hlm_live_p5b_v1.py` and `test_hlm_live_p6_real_bridge_v1.py` patch `workspace_session.USER_DATA_DIR` to a temp directory but **do not** patch module-level `DRAWINGS_PATH` (fixed at import). `assign_hedge_action()` always calls `persist_drawings()`, which writes to **production** `drawings.json`. Each test run uses an **isolated** `hlm_symbol_setups.json` (new `hedge_setup_id` per run) while persisting drawings to the **shared** production file. The UI lists **all** DOGE hedge hlines via `list_hedge_lines()` (symbol-wide, intentionally not filtered to the registry setup id).

---

## 1. Exchange safety (GET only)

| Check | Result |
|--------|--------|
| Long position | **0** |
| Short position | **0** |
| Open orders | **0** |
| Conditional / stop orders (open fetch) | **0** (empty `orders`) |
| Private read | `order_writes_disabled: true` |

**Audit since P1HE-C flat reconcile (`2026-12-04T08:42:26Z`):** no events with `actual_exchange_writes > 0` on `DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`.

**Order history (read-only, canonical OM):** recent activity is the known entry fill @ ~0.055 and subsequent closing market sell — **no** hedge trigger orders @ 0.09.

**Classification:** None of the six UI lines correspond to **tatsächliche Exchange-Orders**.

---

## 2. Per-line provenance (all six)

| Drawing-ID | Action-ID | Symbol | Preis | created_at / updated_at | Erzeugungsquelle | Setup (metadata) | Speicherpfad | Audit-Event |
|------------|-----------|--------|-------|-------------------------|------------------|------------------|--------------|-------------|
| `d-72b35b6a0e50` | `hedge_open_50` (no separate `action_id`) | DOGEUSDT | 0.09 | `null` / `null` | Persisted chart metadata (`owner: HLM_SIM`, `execution_status: DRAFT`) | `hlm-dogeusdt-49a81c2a` (orphan) | `user_data/drawings.json` | **none** (drawings persist is not audit-logged) |
| `d-777c87da3a23` | `hedge_open_50` | DOGEUSDT | 0.09 | `null` / `null` | same | `hlm-dogeusdt-8cd0f467` | `drawings.json` | none |
| `d-94dc55adc86e` | `hedge_open_50` | DOGEUSDT | 0.09 | `null` / `null` | same | `hlm-dogeusdt-c8487660` | `drawings.json` | none |
| `d-a508f4c466e5` | `hedge_open_50` | DOGEUSDT | 0.09 | `null` / `null` | same | `hlm-dogeusdt-a8f111ca` | `drawings.json` | none |
| `d-b5673f3369f3` | `hedge_open_50` | DOGEUSDT | 0.09 | `null` / `null` | same | `hlm-dogeusdt-c61ab3b5` | `drawings.json` | none |
| `d-e574b4e40fbc` | `hedge_open_50` | DOGEUSDT | 0.09 | `null` / `null` | same | `hlm-dogeusdt-305826af` | `drawings.json` | none |

**Where data lives**

| Store | Content |
|-------|---------|
| `drawings.json` | **6** matching hlines (confirmed on disk) |
| `hlm_sim_prod_v1/hlm_symbol_setups.json` | `DOGEUSDT` → **`hlm-dogeusdt-baee881d` only** (orphan setup ids **not** registered) |
| `hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` | `"action_lines": []` (entry-only LIVE) |
| LIVE REAL session | `ENTRY_POSITION_FLAT_RECONCILED` — no hedge line execution state |
| Frontend-only | **No** — list is driven from API `hlm.lines` backed by persisted drawings |

**Backup comparison:** `drawings.json.bak_before_exit_pool_clear` contains **0** `hedge_open_50` @ 0.09 for DOGE → lines were added **after** that backup. Current file mtime: **2026-12-04 09:52:20 +0100** (28 drawings total vs 1026 in backup — separate cleanup event).

---

## 3. Cause reconstruction

### 3.1 Ruled out

| Hypothesis | Verdict |
|------------|---------|
| P1HE-C `entry_position_flat_reconciled` | **Ruled out** — no drawing or assign code in flat reconcile path; no audit writes after 08:42Z tied to hedge @ 0.09 |
| Browser refresh overlay duplication | **Ruled out** — six distinct `drawing_id` values in JSON; not one id rendered six times |
| LIVE preview sync duplicating lines | **Ruled out** — preview `action_lines` empty; entry-only mode |
| Automatic default-line factory on worker tick | **Ruled out** — no server path creates six DRAFT SIM lines at 0.09 without user/test assign |
| Exchange placement | **Ruled out** — flat book, zero open orders, no hedge_open audit |

### 3.2 Confirmed mechanism

1. **`DRAWINGS_PATH` is bound at import** (`workspace_session.py` ~350–355):

   ```python
   DRAWINGS_PATH = USER_DATA_DIR / "drawings.json"
   ```

   Monkeypatching `USER_DATA_DIR` alone does **not** move `DRAWINGS_PATH`.

2. **`assign_hedge_action`** (`hlm_hedge_service_v1.py` ~30–68) calls `get_or_create_setup_id()` then **`session.persist_drawings()`** → always writes **`DRAWINGS_PATH`**.

3. **`persist_drawings`** (`workspace_session.py` ~693–703) does **not** call `assert_hlm_state_write_allowed()` (unlike live REAL/preview stores in `hlm_test_isolation_v1.py`).

4. **Leaking fixtures** (patch `USER_DATA_DIR`, **not** `DRAWINGS_PATH`):
   - `tests/test_hlm_live_p5b_v1.py` — `p5b_env`: `("hedge_open_50", 0.09, "down")` + **7** tests using fixture
   - `tests/test_hlm_live_p6_real_bridge_v1.py` — `p6_env`: price **0.09** + **2** tests

   Pattern matches production rows: **fixture price 0.09**, **`hedge_open_50`**, **`HLM_SIM`**, **`DRAFT`**, **unique orphan `hedge_setup_id` per pytest invocation** (isolated tmp registry).

5. **Why the UI shows all six:** `list_hedge_lines()` (`hlm_hedge_service_v1.py` ~182–211) iterates **all** DOGE hlines with hedge metadata; comment explicitly keeps lines when registry setup id rotated. `hlm_hedge_manager_v1.js` ~370 renders `(data.lines || [])` without filtering to `data.hedge_setup_id`.

### 3.3 Why exactly six?

**Not** “one line × six refreshes.” **Six separate persist events** created six hlines (six distinct `drawing_id` / six distinct orphan `hedge_setup_id` values).

Observed count **6** fits **a subset** of repeated pytest runs of the leaking fixtures (up to **9** cases: 7× `p5b_env` + 2× `p6_env`); not every case may have been executed on the machine that shares this `user_data` tree.

**Idempotency:** Re-running the same test adds **another** hline (new drawing id + new tmp registry setup id), unless production drawings are isolated — i.e. the bug is **accumulative**, not refresh-idempotent.

### 3.4 P1HE-B / P1HE-C test data

- P1HE-C tests (`test_hlm_p1hc_entry_only_preparation_v1.py`) **correctly** patch both `USER_DATA_DIR` and `DRAWINGS_PATH` — **not** the leak source.
- P1HE-B isolation regression (`test_hlm_p1ga_test_isolation_v1.py`) patches `DRAWINGS_PATH` — **not** the leak source.
- Price **0.09** + **`hedge_open_50`** is standard in **p5b/p6/p11** mock tests; only **p5b/p6** lack `DRAWINGS_PATH` patch among assign+persist paths.

---

## 4. Classification matrix

| Artifact | Six duplicate UI rows? |
|----------|-------------------------|
| Tatsächliche Exchange-Order | **No** |
| Persistierte HLM-Aktionslinie (chart `drawings.json`) | **Yes** |
| Chart-Drawing (visible on research chart) | **Yes** (same persistence) |
| Ausschließlich visuelles Overlay | **No** |

---

## 5. Minimal correction proposal (not applied in P1HE-D)

1. **Fail-closed drawings persist in pytest** — in `ResearchWorkspace.persist_drawings()`, call `assert_hlm_state_write_allowed(DRAWINGS_PATH)` (same pattern as `hlm_live_real_store_v1.py`).
2. **Centralize path rebinding** — extend `apply_hlm_test_isolation()` to `monkeypatch.setattr(workspace_session, "DRAWINGS_PATH", ud / "drawings.json")` (and `SETTINGS_PATH`) or resolve `DRAWINGS_PATH` via a property from `USER_DATA_DIR` at write time.
3. **Fixture hygiene** — add `DRAWINGS_PATH` patch to `p5b_env` / `p6_env` (defense in depth).
4. **UI / listing (optional)** — filter `list_hedge_lines()` to active `setup_id_for_symbol(sym)` **or** orphan `HLM_SIM` + non-matching `hedge_setup_id` behind a “stale lines” purge using existing `purge_sim_hedge_hlines_for_reset` / `should_purge_sim_hedge_hline`.
5. **One-time ops cleanup (separate approved task)** — remove the six orphan hlines from production `drawings.json` or run symbol-scoped SIM purge; **not** part of this read-only audit.

---

## 6. References (code)

| File | Function / area | Lines (approx.) |
|------|-----------------|-----------------|
| `workspace_session.py` | `DRAWINGS_PATH` import-time binding | 350–355 |
| `workspace_session.py` | `persist_drawings` (no write guard) | 693–703 |
| `hlm_hedge_service_v1.py` | `assign_hedge_action` → `persist_drawings` | 47–68 |
| `hlm_hedge_service_v1.py` | `list_hedge_lines` (symbol-wide) | 182–211 |
| `hlm_setup_registry_v1.py` | `get_or_create_setup_id` | 37–47 |
| `hlm_test_isolation_v1.py` | guards REAL/preview, not drawings | 20–42 |
| `tests/test_hlm_live_p5b_v1.py` | `p5b_env` leak | 44–58 |
| `tests/test_hlm_live_p6_real_bridge_v1.py` | `p6_env` leak | 34–42 |
| `static/js/research/hlm_hedge_manager_v1.js` | `renderPanel` → `data.lines` | 367–395 |

---

**Verified:** 2026-12-04 (read-only audit, production disk + Bybit GET).