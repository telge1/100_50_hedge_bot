# HLM Combined Break-Even — Corrected Math Spec (P3B)

**Status:** specification only (no BE engine in P3B).  
**Replaces:** P3A §F resolved formula (sign error on \(R\) and opening-fee term).

## 1. Closed P&L at mark price \(P\)

Net mark-to-market P&L of the open hedge (amounts in quote currency, e.g. USDT):

\[
\pi(P) = Q_L\,(P - P_L) + Q_S\,(P_S - P) + R - F_o - f_c\,(Q_L + Q_S)\,P
\]

| Symbol | Meaning |
|--------|---------|
| \(Q_L\) | Open long size (contracts / coins) |
| \(Q_S\) | Open short size |
| \(P_L\) | Long average entry |
| \(P_S\) | Short average entry |
| \(R\) | Realized net P&L of the setup so far (already booked) |
| \(F_o\) | Opening fees **not** yet included in \(R\) |
| \(f_c\) | Closing fee rate per leg (Bybit taker/side; default **0.00055** = 0.055 %) |

Round-trip fee model: **0.11 %** per position = 0.055 % open + 0.055 % close on actual notional.

\[
F_o = f_o\,(Q_L P_L + Q_S P_S),\quad f_o = 0.00055
\]

Closing cost at exit price \(P\): \(f_c\,(Q_L + Q_S)\,P\).

**Sign convention for \(R\):** positive realized hedge profit **lowers** combined BE when net-long; negative realized loss **raises** BE.

## 2. Combined break-even price

Set \(\pi(P_{BE}) = 0\) and solve (when denominator \(\neq 0\)):

\[
P_{BE} = \frac{Q_L P_L - Q_S P_S - R + F_o}
            {Q_L - Q_S - f_c\,(Q_L + Q_S)}
\]

**P3A error:** numerator used \(+R\) and/or omitted \(+F_o\); both invert the effect of realized P&L and double-count fees.

## 3. Reference examples (substitution checked)

Fee rates: \(f_o = f_c = 0.00055\).

### Example 1 — Long only (short flat)

| | |
|--|--|
| \(Q_L=1000\), \(Q_S=0\) | \(P_L=0.10000\), \(P_S\)=n/a |
| \(R=0\) | \(F_o = 0.055\) |

\(P_{BE} = 100.055 / 999.45 = 0.10011006\)

Check: \(1000(0.10011006-0.10) - 0.055 - 0.00055\cdot1000\cdot0.10011006 \approx 0\).

### Example 2 — Partial hedge, flat realized P&L

| | |
|--|--|
| \(Q_L=10000\), \(Q_S=5000\) | \(P_L=0.20000\), \(P_S=0.20100\) |
| \(R=0\) | \(F_o=1.65275\) |

\(P_{BE} = 996.65275 / 4991.75 = 0.19966045\)

### Example 3 — Positive realized \(R\) (profit)

Same as Example 2, \(R = +10\) USDT:

\(P_{BE} = 986.65275 / 4991.75 = 0.19765642\) (BE **below** Example 2 — correct for net-long bias).

### Example 4 — Negative realized \(R\) (loss)

Same as Example 2, \(R = -10\) USDT:

\(P_{BE} = 1006.65275 / 4991.75 = 0.20166448\) (BE **above** Example 2).

### Example 5 — Opening fees already inside \(R\)

If \(R\) already includes opening fees, set \(F_o = 0\) to avoid double count.

## 4. Edge cases (documentation)

| Case | Handling |
|------|----------|
| Short fully closed (\(Q_S=0\)) | Formula reduces to one-leg BE; no short SL in exit spec |
| Partial fills | Use **actual** \(Q_L, Q_S, P_L, P_S\); recompute after each fill |
| Re-hedge | Reset \(F_o\) for fees not in \(R\); refresh averages |
| Fully neutral (\(Q_L \approx Q_S\)) | Denominator \(\approx -2 f_c Q\); BE still defined if \(\lvert Q\rvert > 0\) |
| Denominator \(\to 0\) | No finite BE; UI must not place exits |
| No economic positive BE | e.g. extreme fees/loss; mark invalid / hide line |
| Tick size | Round **display** and **order price** to exchange tick; verify \(\lvert\pi\rvert\) within one tick notional |

## 5. Future product rules (P4+, not implemented in P3B)

- Long TP and short SL at common \(P_{BE}\) when valid.
- Non-draggable blue dashed BE line; TP/SL draggable separately.
- After confirmed hedge fills: recompute BE, reset both exits to new BE (discard manual offsets).
- Reuse canonical amend/cancel-replace from `manual_long_box_live_sync_v1`.

Automated verification: `research_charts/tests/test_hlm_p3b_combined_be_spec_v1.py`.