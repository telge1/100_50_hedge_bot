# HLM V1 SHORT primary S4A — direction immutability (mock)

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S4A_DIRECTION_IMMUTABILITY_MOCK_VERIFIED`  
**Pre-S4A:** `recovery-pre-hlm-short-s4a-direction-immutability-20261211T1700Z` → `84306c2a`  
**Implementation baseline before S4A:** `afab1ee3` (S3A); branch also had research `84306c2a`.

## Contract

- Session `primary_side` is authoritative when explicitly persisted.
- Legacy sessions without `primary_side` default to LONG (S2).
- `MAIN_SHORT_OPEN` ledger/session updates require explicit session `primary_side=short` from setup init (not preview-only).
- Preview/session explicit mismatch → `direction_conflict` + quarantine; no direction or unauthorized ledger apply for blocked entries.
- Hedge fills never write `primary_side` / `bias`; accounting numeric sync for SHORT only when session explicitly short.
- Mock `start_mock` persists authoritative SHORT session when preview explicitly short (does not overwrite explicit long).

## Recovery

Post-verification tag: see git `recovery-hlm-short-s4a-direction-immutability-mock-verified-*`.

## Deferred

S4 hedge lifecycle and S2 `planned_*` trigger helper corrections remain blocked until authorized.