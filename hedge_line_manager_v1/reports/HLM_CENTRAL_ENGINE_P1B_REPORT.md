# HLM Central Engine P1B — Deploy Preflight & Browser Prep

**Status:** `HLM_CENTRAL_ENGINE_P1B_DEPLOY_PREFLIGHT_PASS`

## 1. Recovery verified

| Tag | Commit |
|-----|--------|
| `HLM_CENTRAL_ENGINE_P1A_POST` | `49032cba` |
| `HLM_P1A_RECOVERY_BASE_20261203` | `daadb8f6` |
| `HLM_CENTRAL_ENGINE_P1_POST` | `daadb8f6` |
| Candidate HEAD (pre-P1B commit) | `245c4a5f` |

## 2. P1B code change

- **`REAL_CR_LAST_PRICE_MAX_AGE_SEC = 2`** — fresh fetch before cancel **and** before replace (`fetch_live_price_for_real_cr`)
- Preview/drag prepare (no REAL armed): **30s** unchanged
- No MarkPrice substitution for `LastPrice` triggerBy

## 3. Runtime audit summary

See `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1B_DEPLOY_PREFLIGHT_20261203T170500Z/CHECKPOINT.md`.

**Critical:** `:3000` MainPID **2183445** matches systemd; **REAL armed**; disk has P1A/P1B but process must be **restarted** to load new Python modules.

## 4. Deployment (operator — not executed by Cursor)

Per `DASHBOARD_RESTART.md` and `.cursor/rules/dashboard-production-restart.mdc`:

```bash
systemctl --user restart dashboard.service
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value)
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health
# pgrep -af ':3000' — single listener
```

Do **not** touch :3002, :3003, Order Lab, or REAL drop-ins without explicit approval.

## 5. Browser test checklist (personal REAL)

1. After restart: confirm `live_status` / HLM panel shows **`HLM_CENTRAL_ENGINE_P1B_DEPLOY_PREFLIGHT_PASS`**
2. **Initial hedge prepare** — `central_order_engine`, `timeInForce: IOC`, `triggerDirection: 2`
3. **Drag (preview)** — `exchange_writes: 0`, CR plan present
4. **Drag (REAL armed)** — audit: `terminal_confirmed` before `replacement`; LastPrice age ≤ 2s in `price_snapshot`
5. Panel: **old/new order id**, **exchange trigger**, `RECOVERY REQUIRED` / `no_active_hedge_order` on failed replace
6. Pools + chart regression spot-check (operator)

## 6. Tests

```bash
PYTHONPATH=. .venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_p1b_lastprice_freshness_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_central_engine_p1_v1.py -q
```

## 7. Safety

- Cursor exchange writes: **0**
- No auto initial hedge, no partial-TP OCO follow-up
- Pool recovery checkpoint untouched