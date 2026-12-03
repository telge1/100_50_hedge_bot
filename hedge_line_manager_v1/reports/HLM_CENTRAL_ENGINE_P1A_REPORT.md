# HLM Central Engine P1A — Cancel/Replace Safety

**Status:** `HLM_CENTRAL_ENGINE_P1A_CANCEL_REPLACE_SAFETY_READY_BROWSER_PENDING`

## Changes (vs P1 `daadb8f6`)

| Risk (P1) | P1A fix |
|-----------|---------|
| Replace after cancel ACK only | `resolve_order_terminal` — open book **+** order history; timeout → **RECOVERY**, no replace |
| Mark as LastPrice fallback | `trigger_block_for_last_price` — **LastPrice only**; stale/missing blocks writes |
| Blind replace on fill | Filled / partial during cancel → **skip replace** |

**New modules:**
- `hlm_live_order_terminal_v1.py`
- `hlm_live_price_snapshot_v1.py`
- `hlm_live_cr_safety_v1.py`

**Wiring:** `HlmLiveRealSession.execute_hedge_line_cr` → `run_hedge_line_cancel_replace_safe`

## REAL arming (document — do not assume off)

| Env | Meaning |
|-----|---------|
| `HLM_LIVE_PREVIEW_ENABLED=1` | Live prepare UI |
| `HLM_PRIVATE_READ_ENABLED=1` | Private REST reads |
| `HLM_LIVE_USER_REAL_ARMED` | User consent |
| `HLM_LIVE_REAL_WRITES=1` | Exchange writes allowed |

Without **both** armed flags, REAL CR returns `real_execution_locked`.

## Runtime check (operator)

```bash
# Dashboard process — verify commit loaded (example)
pgrep -af "app.py" | head -3
cd spread_recovery_hedge_short_dev && git rev-parse HEAD

# Expected after deploy: commit containing P1A
```

No production restart performed by Cursor.

## Tests

```bash
PYTHONPATH=. .venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_central_engine_p1_v1.py -q
```

## Browser REAL (personal)

1. Preview only: drag line → `exchange_writes: 0`, CR plan present.
2. Armed: one CR → audit shows `terminal_confirmed` before replacement.
3. Stale chart: block with `stale_or_missing_last_price`.
4. Cancel OK + trigger crossed at replace → `no_active_hedge_order: true`.

**Exchange writes by Cursor:** 0