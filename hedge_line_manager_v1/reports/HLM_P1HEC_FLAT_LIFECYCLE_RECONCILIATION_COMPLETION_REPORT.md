# HLM P1HE-C — Flat Position Lifecycle Reconciliation — Completion Report

**Target status:** `HLM_P1HEC_AUTOMATIC_FLAT_LIFECYCLE_RECONCILIATION_PASS`  
**Base production commit (pre P1HE-C):** `9d25928e` · MainPID `2434931`  
**No exchange writes** · **No production restart** (operator approval still required for code on :3000)

---

## 1. One-time recovery — `hlm-dogeusdt-baee881d-live`

**Preflight (fresh GET, write guards on):**

| Check | Result |
|-------|--------|
| Long / Short | 0 / 0 |
| Open + conditional | 0 |
| Inflight | `entry_amend_inflight=false` |
| g3 history | **Filled**, cumExecQty 200 |
| Eligibility | `flat_confirmed` |

**Actions (local only):**

- Backup: `pre_flat_position_reconcile_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261204T084226Z`
- `real_session_active` → **false**
- `entry_submit_status` → **`ENTRY_POSITION_FLAT_RECONCILED`**
- `live-entry` mapping archived (incl. stale `cancelled_no_fill` from g2 in `terminal_entry_records`)
- `entry_order_link_generation` → **4**
- Symbol guard → **cleared** (`hlm_active_live_symbols.json` empty for DOGE)
- Audit event: `entry_position_flat_reconciled`
- `assess_entry_start_dedup` → **unblocked**

---

## 2. Automatic flat reconciliation (code)

**Module:** `hlm_live_flat_position_reconcile_v1.py`

- Fail-closed rules: flat long+short, zero open orders, no inflight amend/submit, complete position+order bundles.
- **Keep ownership:** either leg > 0, or any open order, or incomplete snapshot.
- Status: `ENTRY_POSITION_FLAT_RECONCILED`, outcome `position_flat_externally`.
- Generation isolation: archive record includes `entry_order_link_generation` + `prior_session_terminal_outcome`.
- Read-only history via canonical OM (no REAL write gate on GET).

**Integration:**

- `live_real_state` — runs before worker tick, reuses fetched positions/open orders.
- `process_real_worker_tick` — early flat hook; skips dependent submits if released.
- `reconcile_entry_lifecycle_session` — filled + flat defers (no re-lock to `ORDER_CONFIRMED`).

---

## 3. Browser / worker

Flat reconcile runs on **`POST /api/research/hlm/live/real/state`** (panel poll) and at **worker tick** start. No new REST surface; bundles reused to avoid extra calls when invoked from `live_real_state`.

**Note:** Until production **restart** with this commit, the **running** MainPID still loads previous bytecode; **session recovery already applied on disk** and is effective for START/guard. Automatic flat path on server requires deploy + restart when approved.

---

## 4. Tests

```text
pytest research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py
     + P1HE-B / P1HA / P1H amend / prepared drag regressions
```

All executed suites **passed** in CI-local run.

---

## 5. Operator

- Hard refresh UI; confirm REAL inactive, no REAL entry overlay.
- New REAL START allowed after normal preview validation (generation **4** link id).
- Manual hedge drawings unchanged.

---

## 6. Git

- Commit + push on `feature/ema-touch-structure-v2`
- Tag: `HLM_P1HEC_AUTOMATIC_FLAT_LIFECYCLE_RECONCILIATION_PASS`