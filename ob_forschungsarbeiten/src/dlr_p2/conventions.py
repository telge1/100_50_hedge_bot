"""Fixed P2 conventions. Diagnostic only."""

from fractions import Fraction

# DOGEUSDT linear perpetual, instruments-info read 2026-11-28.
TICK_SIZE = "0.00001"
PRICE_SCALE = 5
PRICE_SCALE_INT = 100_000
QTY_STEP = 1
MIN_ORDER_QTY = 1
CONTRACT_MULTIPLIER = 1
QUOTE = "USDT"

# num/den so that d = num/den exactly.
DISTANCES = (
    ("010", Fraction(1, 1000)),
    ("025", Fraction(1, 400)),
    ("050", Fraction(1, 200)),
    ("075", Fraction(3, 400)),
    ("100", Fraction(1, 100)),
    ("150", Fraction(3, 200)),
    ("200", Fraction(1, 50)),
)

# Book event clock is matching-engine cts, which Bybit says can be
# correlated with public-trade T. ts is only the system generate time.
STALE_BOOK_MS = 60_000
UNSYNCED_TS_CTS_MS = 2_000
# Forward-fill only a short tail after the last archive event.
TAIL_FILL_MS = 10_000
EXPECTED_SECONDS = 86_400
