"""Materialize ``599d08ef`` ``research_charts`` modules into an isolated tree."""

from __future__ import annotations

import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

BASELINE_SHA = "599d08ef8f1f3ced73caf3e1bbf532481d50c840"
_REPO = Path(__file__).resolve().parents[3]

_CHARTS_FILES: dict[str, str] = {
    "hlm_hedge_targets_v1.py": "dashboard/research_charts/hlm_hedge_targets_v1.py",
    "hlm_combined_be_v1.py": "dashboard/research_charts/hlm_combined_be_v1.py",
    "hlm_live_rehedge_qty_v1.py": "dashboard/research_charts/hlm_live_rehedge_qty_v1.py",
    "hlm_live_close_rest_offset_v1.py": "dashboard/research_charts/hlm_live_close_rest_offset_v1.py",
    "hlm_live_qty_state_v1.py": "dashboard/research_charts/hlm_live_qty_state_v1.py",
}


def git_show(repo: Path, sha: str, git_path: str) -> str:
    proc = subprocess.run(
        ["git", "show", f"{sha}:{git_path}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def baseline_byte_identical(git_path: str, repo: Path | None = None) -> bool:
    """True when ``git_path`` at HEAD matches ``599d08ef`` (provenance check)."""
    root = repo or _REPO
    proc = subprocess.run(
        ["git", "diff", BASELINE_SHA, "--", git_path],
        cwd=root,
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and proc.stdout.strip() == ""


def _write_stub_instrument_precision(charts: Path) -> None:
    charts.joinpath("hlm_instrument_precision_v1.py").write_text(
        '''"""Test stub — 599d08ef-compatible instrument API (no network)."""
from decimal import Decimal, ROUND_HALF_UP

_DOGE = {"tick_size": "0.00001", "price_decimal_places": 5}


def get_instrument_meta(symbol: str) -> dict:
    if str(symbol or "").upper() == "DOGEUSDT":
        return dict(_DOGE)
    raise ValueError("instrument_meta_missing")


def round_trade_price(symbol: str, price: Decimal | float | str) -> Decimal:
    meta = get_instrument_meta(symbol)
    tick = Decimal(str(meta["tick_size"]))
    px = Decimal(str(price))
    steps = (px / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return (steps * tick).quantize(tick)


def format_trade_price(symbol: str, price: Decimal | float | str | None) -> str | None:
    if price is None or price == "":
        return None
    meta = get_instrument_meta(symbol)
    dec = int(meta["price_decimal_places"])
    return format(Decimal(str(price)), f".{dec}f")
''',
        encoding="utf-8",
    )


def _write_stub_position_ledger(charts: Path) -> None:
    charts.joinpath("hlm_position_model_v1.py").write_text(
        "class HlmPositionSnapshot:\n    pass\n",
        encoding="utf-8",
    )
    charts.joinpath("hlm_setup_ledger_v1.py").write_text(
        "class HlmAccountingState:\n    pass\n",
        encoding="utf-8",
    )


def _write_stub_exchange(charts: Path, qty_step: str) -> None:
    charts.joinpath("hlm_live_exchange_snapshot_v1.py").write_text(
        f'''from decimal import Decimal
def qty_step(symbol: str) -> Decimal:
    return Decimal({qty_step!r})
''',
        encoding="utf-8",
    )


@contextmanager
def isolated_charts_root(
    *,
    include: frozenset[str] | None = None,
    qty_step: str = "1",
    repo: Path | None = None,
):
    """Yield ``(tmpdir, charts_dir)`` with baseline modules and stubs; no ``src/hlm``."""
    root = repo or _REPO
    keys = include or frozenset(_CHARTS_FILES)
    with tempfile.TemporaryDirectory(prefix="hlm-baseline-oracle-") as tmp:
        base = Path(tmp)
        charts = base / "research_charts"
        charts.mkdir(parents=True)
        charts.joinpath("__init__.py").write_text("", encoding="utf-8")
        for name, git_path in _CHARTS_FILES.items():
            if name not in keys:
                continue
            charts.joinpath(name).write_text(
                git_show(root, BASELINE_SHA, git_path), encoding="utf-8"
            )
        if "hlm_combined_be_v1.py" in keys:
            _write_stub_position_ledger(charts)
        if "hlm_live_close_rest_offset_v1.py" in keys:
            _write_stub_instrument_precision(charts)
        if "hlm_live_rehedge_qty_v1.py" in keys:
            if "hlm_hedge_targets_v1.py" not in keys:
                charts.joinpath("hlm_hedge_targets_v1.py").write_text(
                    git_show(root, BASELINE_SHA, _CHARTS_FILES["hlm_hedge_targets_v1.py"]),
                    encoding="utf-8",
                )
            _write_stub_exchange(charts, qty_step)
        if "hlm_live_qty_state_v1.py" in keys:
            if "hlm_hedge_targets_v1.py" not in keys:
                charts.joinpath("hlm_hedge_targets_v1.py").write_text(
                    git_show(root, BASELINE_SHA, _CHARTS_FILES["hlm_hedge_targets_v1.py"]),
                    encoding="utf-8",
                )
        yield base, charts