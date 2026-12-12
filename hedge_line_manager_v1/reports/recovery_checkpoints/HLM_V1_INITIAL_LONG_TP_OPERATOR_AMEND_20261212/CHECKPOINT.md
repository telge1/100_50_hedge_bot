# HLM V1 — Initial LONG TP operator amend (2026-12-12)

**Capability:** Immediate coordinator-backed `INITIAL_LONG_TP_SYNC` on confirmed initial LONG TP chart pointer release (no 15s periodic wait).

**Pre-change tag:** `recovery-pre-hlm-initial-long-tp-operator-amend-20261212T1500Z`

**Prior unified manifest entries:** WS private ingestion wake `8ab548c9`, Close Rest deferred activation `568e2e4d`, Order Authority lifecycle `07565e3c`.

**Frozen REAL baseline (unchanged):** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292`.

**Verified commit:** `708fbad5` — tag `recovery-hlm-initial-long-tp-operator-amend-verified-708fbad5` (supersedes misnamed `recovery-hlm-initial-long-tp-operator-amend-verified-6fac40c8` on same tree).

**Production:** Not deployed; MainPID `779586` disarmed; no restart.

## Verified (fake transport)

`dashboard/research_charts/tests/test_hlm_tg20_initial_long_tp_operator_amend_v1.py` — **8 passed** (scenarios A–G + timing).

## Operator path

Chart `initial_long_tp` drag release → `preview_drag_update_price` → `execute_initial_long_tp_operator_amend` → `plan_real_initial_long_tp_sync` + `sync_dynamic_exits_to_real_exchange` (`manual_drag_leg=long_tp`) with `initial_long_tp_worker_writes_authorized` / coordinator `INITIAL_LONG_TP_SYNC`.

## Limitations

- Setup lock contention: concurrent periodic worker tick blocks with `setup_lock_busy` until `serialized_setup` acquires (no Cooperative Yield).
- Price normalization: exchange-confirmed leg may use instrument-trimmed strings (e.g. `0.071` vs `0.07100`); revision gating uses strategy/manual override canonical price.