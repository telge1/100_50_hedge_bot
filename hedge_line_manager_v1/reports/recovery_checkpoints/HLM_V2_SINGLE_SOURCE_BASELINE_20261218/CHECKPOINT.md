# HLM V2 single-source baseline checkpoint

**Tag (final):** `HLM_V2_SINGLE_SOURCE_BASELINE_20261218`  
**Pre-migration Git tag:** `recovery-pre-hlm-v2-single-source-baseline-20261218T153531Z` → `3e6021cae3a94b3dd4604ad49aa51334f80ed7a8`  
**Note:** Pre-migration tag is **HEAD-only**; it is **not** a complete 1038-path functional snapshot.

## Authority

| Item | Value |
|------|--------|
| Branch | `hlm-v2` |
| Root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Functional recovery (immutable) | `b6240277` / `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |

## Commits (this baseline)

1. **Organizational** — preflight, hooks, hygiene, Cursor rules, `AGENTS.md`, `Master_Prompt.md`  
2. **Normalization** — exact **453** paths staged; **1038** index blobs match `manifests/source_post.sha256`  
3. **Documentation** — M0–M3.1 preserved docs, `HLM_README.md`, this runbook  

## Verify functional bytes

```bash
ROOT=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev
MAN="$ROOT/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256"
cd "$ROOT"
sha256sum -c "$MAN"
```

## Verify Git index (after checkout)

```bash
python3 - <<'PY'
import hashlib, subprocess
from pathlib import Path
root=Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
man=root/"hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256"
for line in man.read_text().splitlines():
    exp, rel = line.split(None, 1); rel=rel.strip()
    blob=subprocess.check_output(["git","-C",root,"show",f":{rel}"])
    assert hashlib.sha256(blob).hexdigest()==exp.strip()
print("1038 index OK")
PY
```

## Deferred (not gates for this baseline)

- Authenticated exchange verification **not passed**  
- Historical REAL session JSON inconsistencies **deferred** — no session mutation in this assignment  

## Superseded organization

Active development on `hlm-modular-v2-dev` / `feature/hlm-modular-v2-v1` is **superseded** by this single-root / `hlm-v2` policy (operator 2026-12-18).