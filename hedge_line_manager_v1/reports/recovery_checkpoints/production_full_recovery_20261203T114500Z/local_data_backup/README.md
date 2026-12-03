# Local data backup (not in Git remote)

**Created:** 2026-12-03 · **MainPID:** 2183445 (unchanged)

Full file copies live **only on this machine** under this directory.  
Git commits **`SHA256SUMS.txt`** (hashes only) — **not** `drawings.json` or other payload files.

## Restore

```bash
BK="hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/local_data_backup"
UD="/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
# Stop writes / backup current $UD first, then:
cp -a "$BK/drawings.json" "$UD/"
cp -a "$BK/indicator_settings.json" "$UD/"
cp -a "$BK/research_overlay_flags.json" "$UD/" 2>/dev/null || true
cp -a "$BK/hlm_symbol_setups.json" "$UD/" 2>/dev/null || true
cp -a "$BK/hlm_sim_prod_v1/." "$UD/hlm_sim_prod_v1/"
```

Verify: `shasum -a 256 -c SHA256SUMS.txt` from this directory.

## Scope

- Workspace drawings + indicator settings
- HLM sim prod JSON state (`hlm_sim_prod_v1/`)
- Snapshot of `orders_hlm_dev` `manual_long_box_live_sync_v1/order_settings/` (code mirror @ f911d2ce)

No `.env` / API keys included.