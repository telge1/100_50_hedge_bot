# P1HE-E — Production State Write Protection & Orphan Cleanup

**Status:** `HLM_P1HEE_PRODUCTION_STATE_ISOLATION_AND_ORPHAN_CLEANUP_PASS`  
**Prior:** P1HE-D tag `HLM_P1HED_UNEXPECTED_HEDGE_LINES_ROOT_CAUSE_VERIFIED` (`bd3627da`)  
**Production code:** branch `feature/ema-touch-structure-v2` (this commit)  
**MainPID:** unchanged (no restart)  
**Exchange:** read-only only · `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

---

## Summary

1. **Central pytest isolation** — `apply_hlm_test_isolation()` now patches workspace `USER_DATA_DIR`, `DRAWINGS_PATH`, `SETTINGS_PATH`, `OVERLAY_FLAGS_PATH`, HLM registry, sim lab dir, symbol guard path, and sets `HLM_SIM_ENABLED=1` so SIM stores resolve under the isolation root.
2. **Fail-closed writes** — `assert_hlm_state_write_allowed` on `persist_drawings`, settings/open-interest, overlay flags, setup registry, exit state, sim lab bundles, and worker registry sync.
3. **Runtime storage paths** — `drawings_storage_path()` / `settings_storage_path()` / `overlay_flags_storage_path()` so `USER_DATA_DIR` monkeypatch affects reads and writes.
4. **UI** — `list_hedge_lines()` omits SIM hedge lines whose `hedge_setup_id` ≠ active registry id (REAL/LIVE lines unchanged).
5. **Production cleanup** — six P1HE-D orphan drawing IDs removed from `drawings.json` with timestamped backup (disk only, not in git).

---

## Production orphan cleanup

**Pre-check (Bybit GET):** long 0, short 0, open orders 0.

**Backup:**  
`dashboard/research_charts/user_data/drawings.json.bak_p1hee_orphan_cleanup_20261204T090439Z`

**SHA256:**

| | Digest |
|---|--------|
| Before | `4f028687c28a4337db6d7cbbfd9ac5d2ae86d9cc66f82b493243a6d7920dd30f` |
| After | `1c16858a7d95db30270d0cd69c8c1d27ef2c84b638a33820a7c965b8918a1199` |

**Removed (only these):**

- `d-72b35b6a0e50`
- `d-777c87da3a23`
- `d-94dc55adc86e`
- `d-a508f4c466e5`
- `d-b5673f3369f3`
- `d-e574b4e40fbc`

**Counts:** 28 → 22 drawings. All other user drawings preserved. Atomic `os.replace` write.

**Post-check:** no exchange writes during cleanup (local JSON only).

---

## Regression / isolation

`test_hlm_p1hee_production_state_isolation_v1.py`:

- Autouse workspace path rebind verified.
- `persist_drawings` / `assign_hedge_action` / `_persist_open_interest` raise `HlmTestProductionWriteForbidden` when targeting production paths without `HLM_TEST_ISOLATION_ROOT`.
- Orphan SIM lines hidden in `list_hedge_lines`.
- Subprocess pytest over p5b, p6, prepared drag, entry-only, flat reconcile: **production `user_data` SHA256 inventory unchanged** (0 unintended writes).
- **Known pre-existing:** `test_hlm_live_p6_real_bridge_v1.py::test_start_returns_execution_plan_without_writes` may still fail (empty `execution_plan` / `preview_not_ready_for_start`) — not introduced by P1HE-E; documented in test module.

**Local run:** `15 passed` in `test_hlm_p1hee_production_state_isolation_v1.py` + `test_hlm_p1ga_test_isolation_v1.py` suite batch.

---

## Code touchpoints

| Area | Change |
|------|--------|
| `hlm_test_isolation_v1.py` | `patch_workspace_user_data_paths`, `patch_hlm_registry_and_sim_lab`, `production_state_inventory`, extended `apply_hlm_test_isolation` |
| `workspace_session.py` | Storage path helpers + write guards |
| `hlm_hedge_service_v1.py` | Active-setup filter for `list_hedge_lines` |
| `hlm_setup_registry_v1.py`, `hlm_exit_state_v1.py`, `hlm_manual_sim_lab_v1.py`, `hlm_live_real_worker_bridge_v1.py` | Write guards |
| `tests/test_hlm_live_p5b_v1.py`, `test_hlm_live_p6_real_bridge_v1.py` | Shared isolation patches |
| `tests/test_hlm_p1hee_production_state_isolation_v1.py` | New regression suite |

---

## Tags

1. `HLM_P1HED_UNEXPECTED_HEDGE_LINES_ROOT_CAUSE_VERIFIED` — P1HE-D report (`bd3627da`)
2. `HLM_P1HEE_PRODUCTION_STATE_ISOLATION_AND_ORPHAN_CLEANUP_PASS` — this phase (recovery tag on implementation commit)