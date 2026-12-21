# TG34 minimal corrections (A/B/D)

**Baseline:** `50ff9757893fffca81df03dce4028ae6b971b75b`  
**Pre-change tag:** `recovery-pre-hlm-tg34-minimal-corrections-20261221T1005Z`

- **A:** Worker tick persists `SESSION_PATCH_UNSET` for manual override keys after confirmed fill (single `persist_real_session_patch`).
- **B:** `partial_tp_order_display_active` — terminal `order_display` before `TP_ACTIVE` lifecycle branch.
- **D:** Monitor `opening_writes_blocked` strict JSON boolean match.
- **C:** READ_ONLY RCA only — `TG34_C_NATIVE_EXIT_DRAG_DISPATCH_RCA.md` (no dispatch fix).

Rollback: revert commit; checkout pre-change tag.