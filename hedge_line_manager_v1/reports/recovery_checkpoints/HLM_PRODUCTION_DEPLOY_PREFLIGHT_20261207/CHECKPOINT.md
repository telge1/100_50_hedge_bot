# HLM production deployment preflight — 2026-12-07

**Target:** `HLM_PRODUCTION_DEPLOYMENT_PREFLIGHT_READY`  
**Candidate:** `a5e2507f` (`stable-hlm-state-machine-full-trace-ready-20261207`)  
**Exchange writes:** **0**

## Tags

| Tag | Commit |
|-----|--------|
| `stable-hlm-state-machine-full-trace-ready-20261207` | `a5e2507f` (new) |
| `stable-hlm-state-machine-e2e-verified-20261207` | `6d9a3b0c` (preserved) |

## Preflight — PASS

- `files/exchange_readonly_snapshot.json` — flat 0/0, 0 orders, WS OK
- `files/hlm_session_audit.json` — no REAL active, no pending_intent
- `files/state_backup/` + `files/sha/backup_sha256.json`

## Production runtime note

MainPID **3285076** started **08:45 CET**; candidate commits landed **17:31+** — **restart required** to load trace/coordinator code.

## No deploy

No systemd change, no `restart dashboard.service`, no operator trading actions.

Full plan: `../../HLM_PRODUCTION_DEPLOYMENT_PREFLIGHT_READY.md`