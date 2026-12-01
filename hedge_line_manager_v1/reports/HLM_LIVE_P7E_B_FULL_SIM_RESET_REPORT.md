# HLM-P7E-B — Full Reset Simulation Cleanup

## Root cause (proven on production data)

| Layer | Finding |
|--------|---------|
| **Drawings store** | **330** DOGE SIM hedge hlines at 0.08 / 0.085 / 0.09 / 0.11 with **87不同的 `hedge_setup_id`** (registry rotated; current: `hlm-dogeusdt-baee881d`). |
| **P7E-A purge** | Deleted only lines matching **current** setup id → **329+ orphans remained** → identical price labels + autoscale distortion. |
| **Frontend** | `afterSimLabMutation` refreshed overlays but **not** TRP drawing layers (`reloadVisible` missing) → stale **PriceLine** registry until full reload. |
| **Exit state** | **10** orphaned `hlm_exit_levels` rows for DOGEUSDT (per old setup ids). |
| **New drawing IDs on reset?** | **No** — purge uses `remove_drawing` only. |

## Fix

1. **Symbol-scoped SIM purge** — all `is_hlm_sim_metadata` + hedge hlines on symbol (REAL-protected excluded).
2. **`delete_exit_states_for_symbol`** — all SIM exit rows for symbol.
3. **`purge_sim_lab_artifacts_for_symbol`** — all `DOGEUSDT_*` lab `.json`/`.reset` in sim data dir.
4. **Frontend** — `window.__researchReloadVisible` + await on `removed_sim_hedge_lines` before overlay refresh.

## Verified (prod `drawings.json` copy, dry-run)

| Metric | Before | After reset |
|--------|--------|-------------|
| SIM hedge drawings | 330 | **0** |
| HLM panel lines | 330 | **0** |
| HLM exit overlays | 0 (DRAFT) | **0** |
| Exit state rows removed | — | **10** |
| 10× reset | — | idempotent (0 removed) |

## Tests

`test_hlm_f0c_state_isolation_v1.py` — **5 passed** (incl. orphan setup id + 10× idempotent).

## Commit / runtime

See `feature/ema-touch-structure-v2` after push.
**Exchange writes:** 0.