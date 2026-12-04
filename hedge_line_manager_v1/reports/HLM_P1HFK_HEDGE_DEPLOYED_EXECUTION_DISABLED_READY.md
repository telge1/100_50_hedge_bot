# HLM P1HF-K — Hedge deployed, execution disabled, production ready

**Status:** `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY`  
**HLM commit (pre-P1HF-K code):** `15dd0f20` · **Order Lab matrix:** `054dda2`  
**Policy:** `HLM_HEDGE_EXECUTION_ENABLED=0` (unset = off) · `HLM_AUTONOMOUS_OBSERVE_ONLY=1`  
**Cursor / CI audit:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — **no exchange writes**

---

## 1. Order Execution Lab backup

| Check | Result |
|-------|--------|
| Existing GitHub remote on `bybit_order_execution_lab` | **None** (`git remote -v` empty) |
| `gh` authenticated | **No** — cannot auto-discover private repos |
| `git@github.com:telge1/bybit_order_execution_lab.git` | **Repository not found** |
| Local commit secured | **`054dda2`** on branch `main` |
| Recovery tag (local) | `ORDER_LAB_P1HFK_REAL_VERIFICATION_MATRIX_054dda2` |
| Offline bundle | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HFK_HEDGE_DEPLOYED_20261204/order_lab_main_054dda2.bundle` |
| Secrets | `.gitignore` excludes `.env`, `data/` — **not pushed** |
| Matrix | `docs/REAL_ORDER_VERIFICATION_MATRIX.md` @ `054dda2` preserved |

**Operator action:** attach `origin` to a **private** GitHub repo and `git push main --tags` (see §8). Do **not** create a new repo from Cursor without explicit approval.

---

## 2. Regression (full bundle)

```bash
cd dashboard && PYTHONPATH=research_charts:.. python3 -m pytest \
  research_charts/tests/test_hlm_p1hfj_worker_open_orders_v1.py \
  research_charts/tests/test_hlm_p1hfh_hedge_execution_safety_v1.py \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  research_charts/tests/test_hlm_p1hfe_priority_fill_v1.py \
  research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py \
  research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py \
  research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py \
  research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py \
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py \
  research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py \
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py \
  research_charts/tests/test_hlm_p1hege_entry_coordination_v1.py \
  research_charts/tests/test_hlm_p1hegb_entry_overlay_exclusivity_v1.py \
  research_charts/tests/test_hlm_p1ga_test_isolation_v1.py \
  research_charts/tests/test_hlm_p1hee_production_state_isolation_v1.py \
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  research_charts/tests/test_hlm_worker_realtime_v1.py \
  research_charts/tests/test_hlm_p1gc_pending_entry_ownership_v1.py -q
```

**Result:** **118 passed** (76 core + P1HF-J/K + isolation/ownership/flat/worker).

---

## 3. Hedge safety integration (confirmed in code + tests)

| Rule | Mechanism |
|------|-----------|
| Long not filled → no hedge open | `long_qty <= 0` early exit; `net_initial_hedge_open_qty` error `no_confirmed_long` |
| Long confirmed → hedge target 50% | `initial_hedge_qty` / `net_initial_hedge_open_qty` |
| Hedge filled → first partial TP 50% of hedge fill | `first_hedge_partial_tp_qty` + U-M trading-stop prep |
| Long flat → hedge conditional | `plan_open_hedge_cancels` + `execute_open_hedge_cancel_batch`; worker open-order snapshot |
| Failed open-order fetch ≠ empty book | `WorkerOpenOrdersSnapshot.ok`; `open_orders_snapshot_ok=False` blocks cancel writes and new opens |
| No duplicate opens | `order_map` + pending sell qty from confirmed book |
| No foreign cancels | `order_belongs_to_setup` |
| UNKNOWN fail-closed | `HEDGE_CANCEL_UNKNOWN`, `no_blind_retry` |
| No premature session release | unchanged flat/entry lifecycle guards |

### Remaining race: `SHORT_WITHOUT_LONG`

Bybit does not atomically tie short conditionals to long size. If long goes flat externally while a short conditional or fill remains, exposure can diverge from strategy intent until REST/WS reconcile and owned cancel complete. Mitigation: orphan detect (`reconcile_orphan_short_without_long`), long-flat race flag, observe-only default — **not a zero-risk guarantee**. Capture on authorized live cycles.

---

## 4. Production deployment

- **Hedge writes:** remain **off** (`HLM_HEDGE_EXECUTION_ENABLED` unset).
- **Autonomous:** `HLM_AUTONOMOUS_OBSERVE_ONLY=1` (drop-in `hlm-p1hfb-autonomous-observe-only.conf`).
- **Restart:** `systemctl --user restart dashboard.service` after HLM commit push.

Prior recovery tags (**unchanged**): e.g. `HLM_P1HFJ_*`, `HLM_P1HFH_*`, `HLM_P1HFG_*`, entry/WS tags.

---

## 5. Dashboard verification (personal browser)

1. Open HLM research chart (`:3000`) — full hedge setup (not entry-only).
2. Confirm **Hedge Open 50%** and **Hedge Close 25%** lines visible; prepared qty on preview.
3. LIVE panel: `hedge_panel_status.primary_label` — gate off / keine automatische Ausführung.
4. `hedge_execution_enabled: false` in API/light state when inspecting `hedge_panel_status`.
5. States: `HEDGE_PREPARED` / `TP_PREPARED` allowed; **no** exchange hedge submits without gate.
6. Error strings: min qty, trigger crossed, snapshot unavailable — German labels where defined.

---

## 6. Production post-checks (after restart)

Recorded in checkpoint `CHECKPOINT.md` (health PID, ports, worker flags).

---

## 7. Fill evidence gaps (unchanged)

Partial TP/SL **EXCHANGE_FILL_VERIFIED** still open for S/T/U-M/V — see `REAL_ORDER_VERIFICATION_MATRIX.md`. No re-test required solely for missing JSONL archives.

---

## 8. Order Lab GitHub push (operator)

```bash
cd /home/telgenbuescher/projects/bybit_order_execution_lab
git remote add origin git@github.com:telge1/<PRIVATE_REPO_NAME>.git   # after repo exists
git push -u origin main
git push origin ORDER_LAB_P1HFK_REAL_VERIFICATION_MATRIX_054dda2
```

Restore from bundle:

```bash
git clone /path/to/order_lab_main_054dda2.bundle bybit_order_execution_lab_restored
```

---

## 9. Personal browser test flow (post-deploy smoke, no new Lab orders)

1. **Health:** `GET /api/health` → 200.
2. **HLM preview:** assign lines → LIVE preview rev increments; no auto hedge submit.
3. **REAL arming:** unchanged personal dual-consent; do **not** set `HLM_HEDGE_EXECUTION_ENABLED=1`.
4. **Order Lab :3003:** UI loads; matrix doc on disk matches tiered U-M attestation (no mandatory new REAL run).
5. **Optional:** export Lab execute JSON on next **authorized** partial-TP fill cycle only.