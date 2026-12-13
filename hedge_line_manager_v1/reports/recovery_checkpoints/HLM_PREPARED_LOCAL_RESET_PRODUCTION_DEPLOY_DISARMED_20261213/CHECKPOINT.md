# HLM prepared-local RESET — DISARMED production deploy (2026-12-13)

**Acceptance:** `HLM_V1_PREPARED_LOCAL_RESET_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Pre-deploy recovery tag:** `recovery-pre-hlm-prepared-local-reset-production-deploy-disarmed-20261213T0852Z` → `b01f3144259cdeb9867f691337c560e12d786fb8`

**Deployed functional candidate:** `b01f3144259cdeb9867f691337c560e12d786fb8`

**Prior production baseline:** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`

| MainPID | Role |
|---------|------|
| Pre | 922865 |
| Post | **1059989** |

## Byte deploy

Single file: `dashboard/research_charts/hlm_safe_reset_setup_v1.py`

| | SHA-256 |
|--|---------|
| Pre (`a593dbb7…`) | backed up under `pre_deploy/runtime_backup/` |
| Post candidate | `1c211fb5d2f7fe2b15daccdd987216623d47ee6e4410d4abed15e1a1c0048c5b` |

Guard: `pre_deploy/evidence/byte_deploy_preflight_production.txt` → **PASS** (post-copy, pre-restart).

Restart: `systemctl --user restart dashboard.service` — health **200**.

## Post-deploy prepared-local gate (read-only)

See `post_deploy/evidence/post_deploy_gate.json`: `ok: true`, `gate_profile: prepared_local`, `historical_opening_writes_latch_non_blocking: true`, `opening_writes_blocked` on session **unchanged true**, tg **24**.

## Pool

`protected_pool_pre.sha256` == `protected_pool_post.sha256` (`73ae3161…`, `dd774fcb…`, `42b4b58a…`).

## Integrity

Ledger SHA unchanged (`ledger_integrity_diff.txt` empty). Latest safe-reset archive folder unchanged (`DOGEUSDT_2026-12-12T184842Z`).

**No agent RESET. No exchange writes.**