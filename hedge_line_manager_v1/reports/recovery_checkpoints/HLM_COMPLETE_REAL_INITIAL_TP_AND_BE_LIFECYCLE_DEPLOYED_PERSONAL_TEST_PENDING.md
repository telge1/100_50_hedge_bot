# HLM — Complete REAL initial TP + dynamic BE lifecycle deployed (personal test pending)

**Status:** `HLM_COMPLETE_REAL_INITIAL_TP_AND_BE_LIFECYCLE_DEPLOYED_PERSONAL_TEST_PENDING`  
**Rollback baseline (immediate):** `8568cae4b79be68e499a3de15c73ffd788a00e58`  
**Functional commits preserved:**  
- `739eb9003c88fce61b6f3531a9d38b147c5d87ef` — REAL BE exit legs + chart overlays  
- `26b1d5fbbc9c4ab1a503bb84d2c430edce516f79` — initial long TP REAL lifecycle integration  
**Deployment head (post dedupe):** `629a194acf60fac40026a0a9373c54b2d3cf496c`  
**Prior checkpoint:** `HLM_EXISTING_INITIAL_LONG_TP_REAL_LIFECYCLE_READY_FOR_PERSONAL_TEST`  
**Branch:** `hlm-real-chart-sync-long-exit-cleanup`

---

## Deployed change summary

1. **Initial-phase overlay dedupe** — `append_real_be_exit_overlays` no longer emits green `hlm-exit:long_tp` before hedge fill; blue `initial_long_tp` hedge line remains the sole Full Long TP chart representation (`exit_legs` authority).
2. **REAL state chart binding** — `initial_long_tp_chart` on enriched REAL exit status (authoritative price, pending REST, suppress-canonical flag).
3. **Client safety net** — overlay filter + REAL state flags (`__HLM_SUPPRESS_CANONICAL_INITIAL_LONG_TP`); cache bump `hlm-initial-tp-overlay-dedupe-20261210`.
4. **Targeted tests** — scenarios E (race / remainder / cleanup gate) and F (delayed REST reconcile, no duplicate submit) added; **28** focused tests pass (initial TP + BE regressions).

---

## Pre-deploy verification (read-only)

| Check | Result |
|-------|--------|
| Exchange long/short flat (DOGEUSDT) | **PASS** (0 / 0) |
| Open orders | **0** |
| Active REAL / pending entry session files | **none** |
| `hlm_active_live_symbols.json` | **[]** |
| Preflight blockers | **none** |
| `HLM_LIVE_MOCK_EXECUTION` / `HLM_DEV_MODE` on :3000 MainPID | **unset** |
| Ancestry `739eb900`, `26b1d5fb`, rollback `8568cae4` | **reachable from HEAD** |
| TG8 Decimal OM guard (`8568cae4`) | **present** on branch |

---

## Deployment procedure

```bash
systemctl --user restart dashboard.service
```

No production flag changes. Ports **3001** / **3002** untouched. No pool module changes.

---

## Post-deploy verification checklist

- [ ] `git rev-parse HEAD` on runtime tree matches `629a194a…` (or documented successor)
- [ ] New MainPID owns sole `:3000` listener
- [ ] `/api/health` → 200
- [ ] Autonomous worker online; private WS authenticated
- [ ] Exchange flat; zero open orders; zero active REAL sessions
- [ ] Frontend serves `hlm-initial-tp-overlay-dedupe-20261210` for `research_charts.js` / `hlm_hedge_manager_v1.js`
- [ ] No startup faults in journal

---

## Focused test bundle

```bash
cd dashboard
../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_real_initial_long_tp_lifecycle_v1.py \
  research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py \
  research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py -q
```

**Result at checkpoint authoring:** **28 passed**

---

## Remaining limitations

- No browser E2E for blue-line price sync from `initial_long_tp_chart` (REST-confirmed price flows via existing preview drag + `exit_legs`; optional future chart hline sync hook).
- Race coverage is mocked-transport / closure-path focused, not full dual-fill live replay.
- Concurrent hedge-open fill + delayed cancel with partial BE leg success not replayed as a single integrated fixture (individual gates proven: DL-007 remainder, cleanup evidence gate, skip resubmit).
- Personal REAL test still required; deployment does not execute automated REAL lifecycle on production.

---

## Recovery

- **Rollback code:** `git checkout 8568cae4b79be68e499a3de15c73ffd788a00e58` then `systemctl --user restart dashboard.service`
- **Do not** restore stale session JSON from older checkpoints; operator drawings preserved by policy (no destructive drawing cleanup in this deploy).