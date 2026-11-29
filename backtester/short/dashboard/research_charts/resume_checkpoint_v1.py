"""MC3C — fail-closed resume checkpoints for historical 5m PD1 replays."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CHECKPOINT_VERSION = "mc3c_resume_checkpoint_v1"


@dataclass
class ResumeCheckpoint:
    version: str
    symbol: str
    pipeline_line_id: str
    config_hash: str
    timeframe: str
    pool_detail: int
    history_policy: str
    rolling_months: int
    window_start_utc: str
    window_end_exclusive_utc: str
    test_run_id: str
    last_confirmed_close_utc: str | None
    closes_completed: int
    updated_at_utc: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_run_against_checkpoint(
    cp: ResumeCheckpoint,
    *,
    symbol: str,
    pipeline_line_id: str,
    config_hash: str,
    timeframe: str,
    pool_detail: int,
    history_policy: str,
    rolling_months: int,
    window_start: datetime,
    window_end_exclusive: datetime,
) -> None:
    if cp.version != CHECKPOINT_VERSION:
        raise ValueError(f"checkpoint version mismatch: {cp.version!r}")
    pairs = {
        "symbol": (cp.symbol, symbol.upper()),
        "pipeline_line_id": (cp.pipeline_line_id, pipeline_line_id),
        "config_hash": (cp.config_hash, config_hash),
        "timeframe": (cp.timeframe, timeframe),
        "pool_detail": (str(cp.pool_detail), str(pool_detail)),
        "history_policy": (cp.history_policy, history_policy),
        "rolling_months": (str(cp.rolling_months), str(rolling_months)),
        "window_start_utc": (cp.window_start_utc, window_start.astimezone(timezone.utc).isoformat()),
        "window_end_exclusive_utc": (
            cp.window_end_exclusive_utc,
            window_end_exclusive.astimezone(timezone.utc).isoformat(),
        ),
    }
    for key, (got, exp) in pairs.items():
        if got != exp:
            raise ValueError(f"checkpoint incompatible field {key}: {got!r} != {exp!r}")


def load_checkpoint(path: Path) -> ResumeCheckpoint | None:
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return ResumeCheckpoint(**raw)


def save_checkpoint(path: Path, cp: ResumeCheckpoint) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cp.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def new_checkpoint(
    *,
    symbol: str,
    pipeline_line_id: str,
    config_hash: str,
    timeframe: str,
    pool_detail: int,
    history_policy: str,
    rolling_months: int,
    window_start: datetime,
    window_end_exclusive: datetime,
    test_run_id: str,
) -> ResumeCheckpoint:
    return ResumeCheckpoint(
        version=CHECKPOINT_VERSION,
        symbol=symbol.upper(),
        pipeline_line_id=pipeline_line_id,
        config_hash=config_hash,
        timeframe=timeframe,
        pool_detail=int(pool_detail),
        history_policy=history_policy,
        rolling_months=int(rolling_months),
        window_start_utc=window_start.astimezone(timezone.utc).isoformat(),
        window_end_exclusive_utc=window_end_exclusive.astimezone(timezone.utc).isoformat(),
        test_run_id=test_run_id,
        last_confirmed_close_utc=None,
        closes_completed=0,
        updated_at_utc=_utc_now(),
    )


def sync_from_ch_publish(
    client,
    database: str,
    *,
    pipeline_line_id: str,
    config_hash: str,
) -> tuple[str | None, int]:
    """Last publish_complete decision_close on this line (FINAL)."""
    row = client.query(
        f"""
        SELECT count() n, max(decision_close) mx
        FROM {database}.research_lmv2_active_snapshot_publish_v1 FINAL
        WHERE pipeline_line_id = {{l:String}} AND config_hash = {{c:String}} AND publish_complete = 1
        """,
        parameters={"l": pipeline_line_id, "c": config_hash},
    ).first_item
    n = int(row["n"])
    mx = row["mx"]
    if mx is None:
        return None, 0
    if mx.tzinfo is None:
        mx = mx.replace(tzinfo=timezone.utc)
    return mx.astimezone(timezone.utc).isoformat(), n
