"""Read-only batch loader for published ACTIVE SSOT at historical decision closes (PD1)."""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence

import clickhouse_connect

from research_charts.clickhouse_config import load_clickhouse_config
from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.historical_pool_state_v1 import (
    HistoricalPoolStateError,
    _active_members_from_catalog,
    _iso_z,
    _utc,
    get_published_decision_closes,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.fingerprint import (
    active_state_fingerprint,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.pool_catalog_schema import (
    TABLE_ACTIVE_POOL,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.publish_schema import (
    TABLE_PUBLISH,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (
    PublishedActiveReader,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.reader import (
    IncompleteSnapshotError,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.schema import (
    TABLE_SNAPSHOT_MEMBER,
    TABLE_SNAPSHOT_META,
)
from research_charts.live_micro_lld_v2_ch_test.historical_json_import.catalog_integrity import (
    assert_member_catalog_id_sets,
)

from .chart_live_micro_lld_v2 import _parse_close


@dataclass
class BatchSsotMetrics:
    ch_clients_created: int = 0
    ch_queries: int = 0
    decision_closes_requested: int = 0
    decision_closes_loaded: int = 0
    unique_snapshot_ids: int = 0
    catalog_rows_loaded: int = 0
    wall_ms: float = 0.0


@dataclass
class BatchCloseActiveState:
    decision_close: str
    publish_id: str
    snapshot_id: str
    active_state_fingerprint: str
    prefix_candle_fingerprint: str
    pipeline_line_id: str
    active_members: list[dict[str, Any]]


@dataclass
class BatchHistoricalActiveSsotV1:
    """Single CH client; batched publish/meta/member/catalog reads."""

    client: Any | None = None
    database: str | None = None
    metrics: BatchSsotMetrics = field(default_factory=BatchSsotMetrics)
    _own_client: bool = False

    def _ensure_client(self) -> tuple[Any, str]:
        if self.client is None:
            cfg = load_clickhouse_config()
            self.client = clickhouse_connect.get_client(**cfg.connect_kwargs())
            self.database = cfg.database
            self._own_client = True
            self.metrics.ch_clients_created += 1
        return self.client, self.database or load_clickhouse_config().database

    def close(self) -> None:
        if self._own_client and self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

    def _query(self, client: Any, sql: str, parameters: dict[str, Any] | None = None):
        self.metrics.ch_queries += 1
        return client.query(sql, parameters=parameters or {})

    def load_for_decision_closes(
        self,
        decision_closes: Sequence[datetime | str],
        *,
        pool_detail: int = 1,
        reader: PublishedActiveReader | None = None,
    ) -> dict[str, BatchCloseActiveState]:
        import time

        t0 = time.perf_counter()
        reader = reader or PublishedActiveReader()
        hcfg = resolve_historical_pd_config(pool_detail)
        line_id = hcfg.pipeline_line_id
        cfg_hash = hcfg.config_hash

        dcs = [_parse_close(dc) for dc in decision_closes]
        self.metrics.decision_closes_requested = len(dcs)
        if not dcs:
            self.metrics.wall_ms = (time.perf_counter() - t0) * 1000
            return {}

        published = get_published_decision_closes(
            reader, cfg_hash, pipeline_line_id=line_id
        )
        for dc in dcs:
            i = bisect.bisect_left(published, dc)
            if i >= len(published) or published[i] != dc:
                raise HistoricalPoolStateError(
                    "MISSING_PUBLICATION",
                    "no published snapshot at decision_close",
                    {"decision_close": _iso_z(dc)},
                )

        client, db = self._ensure_client()
        dc_params = dcs
        pub_rows = self._query(
            client,
            f"""
            SELECT decision_close, publish_id, snapshot_id, active_state_fingerprint,
                   prefix_candle_fingerprint, engine_input_hash, engine_version
            FROM {db}.{TABLE_PUBLISH} FINAL
            WHERE pipeline_line_id = {{lid:String}}
              AND config_hash = {{ch:String}}
              AND publish_complete = 1
              AND decision_close IN {{dcs:Array(DateTime64(3, 'UTC'))}}
            ORDER BY decision_close ASC
            """,
            {"lid": line_id, "ch": cfg_hash, "dcs": dc_params},
        ).result_rows

        pub_by_dc: dict[datetime, tuple] = {}
        for r in pub_rows:
            dc = r[0]
            if dc.tzinfo is None:
                dc = dc.replace(tzinfo=timezone.utc)
            pub_by_dc[dc] = r

        for dc in dcs:
            if dc not in pub_by_dc:
                raise HistoricalPoolStateError(
                    "MISSING_PUBLICATION",
                    "no published snapshot at decision_close",
                    {"decision_close": _iso_z(dc)},
                )

        snapshot_ids = sorted({str(r[2]) for r in pub_by_dc.values()})
        self.metrics.unique_snapshot_ids = len(snapshot_ids)

        meta_by_sid: dict[str, dict[str, Any]] = {}
        if snapshot_ids:
            meta_rows = self._query(
                client,
                f"""
                SELECT
                    snapshot_id, test_run_id, symbol, timeframe, pool_detail, config_hash,
                    engine_version, engine_input_hash, candle_load_start, history_from_close,
                    decision_close, prefix_candle_count, prefix_candle_fingerprint,
                    known_pool_count, active_pool_count, active_upper_count, active_lower_count,
                    active_state_fingerprint, write_complete
                FROM {db}.{TABLE_SNAPSHOT_META} FINAL
                WHERE snapshot_id IN {{sids:Array(String)}}
                """,
                {"sids": snapshot_ids},
            ).result_rows
            for r in meta_rows:
                if int(r[18]) != 1:
                    raise IncompleteSnapshotError(f"snapshot {r[0]} write_complete != 1")
                meta_by_sid[str(r[0])] = {
                    "snapshot_id": r[0],
                    "prefix_candle_fingerprint": r[12],
                    "active_state_fingerprint": r[17],
                    "active_pool_count": int(r[14]),
                }

        members_by_sid: dict[str, list[tuple[str, str]]] = {sid: [] for sid in snapshot_ids}
        if snapshot_ids:
            mem_rows = self._query(
                client,
                f"""
                SELECT snapshot_id, pool_id, side
                FROM {db}.{TABLE_SNAPSHOT_MEMBER}
                WHERE snapshot_id IN {{sids:Array(String)}}
                ORDER BY snapshot_id ASC, sort_index ASC, pool_id ASC
                """,
                {"sids": snapshot_ids},
            ).result_rows
            for sid, pid, side in mem_rows:
                members_by_sid.setdefault(str(sid), []).append((str(pid), str(side)))

        catalog_by_sid: dict[str, list[tuple]] = {sid: [] for sid in snapshot_ids}
        if snapshot_ids:
            cat_rows = self._query(
                client,
                f"""
                SELECT snapshot_id, pool_id, side, pool_type, top_price, bottom_price,
                       strength, strength_class, known_at, break_at, confirmed_at, invalidated_at
                FROM {db}.{TABLE_ACTIVE_POOL}
                WHERE snapshot_id IN {{sids:Array(String)}}
                """,
                {"sids": snapshot_ids},
            ).result_rows
            self.metrics.catalog_rows_loaded = len(cat_rows)
            for r in cat_rows:
                catalog_by_sid.setdefault(str(r[0]), []).append(r)

        out: dict[str, BatchCloseActiveState] = {}
        for dc in dcs:
            r = pub_by_dc[dc]
            pub_id, sid, pub_fp, prefix_fp = str(r[1]), str(r[2]), str(r[3]), str(r[4])
            meta = meta_by_sid.get(sid)
            if meta is None:
                raise IncompleteSnapshotError(f"missing meta for {sid}")

            mem_pairs = members_by_sid.get(sid, [])
            pool_ids = [p for p, _ in mem_pairs]
            sides = [s for _, s in mem_pairs]
            if len(pool_ids) != meta["active_pool_count"]:
                raise IncompleteSnapshotError(
                    f"member count {len(pool_ids)} != meta active_pool_count {meta['active_pool_count']}"
                )
            derived = active_state_fingerprint(pool_ids, sides)
            if derived != pub_fp or derived != meta["active_state_fingerprint"]:
                raise IncompleteSnapshotError(
                    "published fingerprint does not match stored members/meta"
                )
            if meta["prefix_candle_fingerprint"] != prefix_fp:
                raise IncompleteSnapshotError("prefix_candle_fingerprint mismatch vs publish")

            raw_cat = catalog_by_sid.get(sid, [])
            cat_ids = {str(row[1]) for row in raw_cat}
            if pool_ids:
                if len(cat_ids) != len(pool_ids):
                    raise IncompleteSnapshotError(
                        f"catalog incomplete for {sid}: {len(cat_ids)} rows vs {len(pool_ids)} members"
                    )
                try:
                    assert_member_catalog_id_sets(pool_ids, cat_ids)
                except Exception as exc:
                    raise IncompleteSnapshotError(str(exc)) from exc

            dc_iso = _iso_z(dc)
            catalog: list[dict[str, Any]] = []
            for row in raw_cat:
                known = row[8]
                if known is not None and _utc(known) > dc:
                    raise HistoricalPoolStateError(
                        "CAUSALITY_VIOLATION",
                        f"known_at after decision_close for {row[1]}",
                        {"pool_id": str(row[1]), "decision_close": dc_iso},
                    )
                catalog.append(
                    {
                        "pool_id": str(row[1]),
                        "side": str(row[2]).lower(),
                        "pool_type": str(row[3]),
                        "top": float(row[4]),
                        "bottom": float(row[5]),
                        "strength": float(row[6]),
                        "strength_class": str(row[7]),
                        "known_at": _iso_z(row[8]) if row[8] is not None else None,
                        "break_at": _iso_z(row[9]) if row[9] is not None else None,
                        "confirmed_at": _iso_z(row[10]) if row[10] is not None else None,
                        "invalidated_at": _iso_z(row[11]) if row[11] is not None else None,
                        "decision_close": dc_iso,
                        "active_membership": True,
                    }
                )

            member_ids = set(pool_ids)
            if member_ids != {c["pool_id"] for c in catalog}:
                raise HistoricalPoolStateError(
                    "MEMBER_CATALOG_MISMATCH", "active membership vs catalog"
                )
            active_members = _active_members_from_catalog(
                catalog, sid, pipeline_line_id=line_id
            )
            out[dc_iso] = BatchCloseActiveState(
                decision_close=dc_iso,
                publish_id=pub_id,
                snapshot_id=sid,
                active_state_fingerprint=pub_fp,
                prefix_candle_fingerprint=prefix_fp,
                pipeline_line_id=line_id,
                active_members=active_members,
            )

        self.metrics.decision_closes_loaded = len(out)
        self.metrics.wall_ms = round((time.perf_counter() - t0) * 1000, 2)
        return out


def members_signature(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stable comparison view for parity tests."""
    sig = []
    for m in sorted(members, key=lambda x: x["pool_id"]):
        sig.append(
            {
                "pool_id": m["pool_id"],
                "side": m.get("side"),
                "lower_bound": float(m["lower_bound"]),
                "upper_bound": float(m["upper_bound"]),
                "strength": float(m["strength"]) if m.get("strength") is not None else None,
                "strength_class": m.get("strength_class"),
                "known_at": m.get("known_at"),
            }
        )
    return sig
