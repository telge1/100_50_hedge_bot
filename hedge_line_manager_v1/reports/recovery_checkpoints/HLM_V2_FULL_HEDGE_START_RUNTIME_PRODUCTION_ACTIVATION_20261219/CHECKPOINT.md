# HLM V2 — full_hedge START/runtime — production activation (2026-12-19)

**Mode:** CONTROLLED / PRODUCTION_ACTIVATION  
**Candidate:** `f6be4d6285274503feb38a36f43523bb3f2e7b83` · tag `HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219`

| Role | SHA |
|------|-----|
| Rollback (pre-change tag) | `78db4b875eba0d15b23c1b6fbc9024ffad0357da` — `recovery-pre-hlm-full-hedge-start-runtime-20261219T1805Z` |
| Prior production restart evidence | `88f23e4e9f43afebeb42e6c16010c69ab01330c0` (Trading Box activation 2026-12-19) |
| Authorized deploy | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |

Functional delta vs `88f23e4e` includes productive: `hlm_live_entry_preparation_v1.py`, `hlm_live_service_v1.py`, `hlm_trade_coordinator_v1.py` (manifest diff).

See `PRODUCTION_ACTIVATION_PREFLIGHT_20261219.md` and `ACTIVATION_EVIDENCE.txt`.