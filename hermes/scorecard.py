"""Append-only BTC/USDT Rotation Scorecard ledger (JSON + CSV) benchmarked vs passive HODL BTC."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes.models import now_myt_iso

SCORECARD_COLUMNS = [
    "rotation_id",
    "strategy_tag",
    "regime_at_entry",
    "sell_timestamp_myt",
    "btc_sold",
    "avg_sell_price",
    "sell_fee_usdt",
    "sell_fee_type",
    "net_usdt_proceeds",
    "buy_timestamp_myt",
    "avg_buy_price",
    "buy_fee_btc",
    "buy_fee_type",
    "net_btc_repurchased",
    "net_btc_delta",
    "btc_accretion_pct",
    "vs_hodl_btc_benchmark",
    "fill_quality_note",
]


@dataclass
class RotationRecord:
    rotation_id: str
    strategy_tag: str  # "STRAT_A_TREND" | "STRAT_B_MEAN_REV"
    regime_at_entry: str  # "BEARISH" | "BULLISH" | "SIDEWAYS"
    sell_timestamp_myt: str
    btc_sold: float
    avg_sell_price: float
    sell_fee_usdt: float
    sell_fee_type: str  # "MAKER" | "TAKER"
    net_usdt_proceeds: float
    buy_timestamp_myt: Optional[str] = None
    avg_buy_price: Optional[float] = None
    buy_fee_btc: Optional[float] = None
    buy_fee_type: Optional[str] = None
    net_btc_repurchased: Optional[float] = None
    net_btc_delta: Optional[float] = None
    btc_accretion_pct: Optional[float] = None
    vs_hodl_btc_benchmark: Optional[float] = None
    fill_quality_note: str = ""

    @property
    def is_closed(self) -> bool:
        return self.net_btc_repurchased is not None


class RotationScorecard:
    """
    Tracks every BTC -> USDT -> BTC rotation cycle, fees (MAKER/TAKER), net BTC gained/lost,
    and cumulative portfolio BTC performance against static passive HODL BTC baseline.
    """

    def __init__(self, json_path: Path, initial_hodl_btc_baseline: float = 1.0) -> None:
        self.json_path = Path(json_path)
        self.initial_hodl_btc_baseline = float(initial_hodl_btc_baseline)
        self.records: List[RotationRecord] = []
        if self.json_path.exists():
            self.load()

    def load(self) -> None:
        payload = json.loads(self.json_path.read_text(encoding="utf-8"))
        self.initial_hodl_btc_baseline = float(
            payload.get("initial_hodl_btc_baseline", self.initial_hodl_btc_baseline)
        )
        self.records = [RotationRecord(**r) for r in payload.get("rotations", [])]

    def save(self, csv_path: Optional[Path] = None) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "protocol_version": "1.0",
            "initial_hodl_btc_baseline": self.initial_hodl_btc_baseline,
            "summary": self.summary(),
            "rotations": [asdict(r) for r in self.records],
        }
        self.json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        target_csv = csv_path or self.json_path.with_suffix(".csv")
        with target_csv.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=SCORECARD_COLUMNS)
            writer.writeheader()
            for r in self.records:
                writer.writerow({k: getattr(r, k) for k in SCORECARD_COLUMNS})

    def _next_rotation_id(self, year: int = 2026) -> str:
        return f"ROT-{year}-{len(self.records) + 1:03d}"

    def _recompute_benchmarks(self) -> None:
        cumulative_btc = self.initial_hodl_btc_baseline
        for r in self.records:
            if r.is_closed and r.net_btc_delta is not None:
                cumulative_btc += r.net_btc_delta
                r.vs_hodl_btc_benchmark = round(
                    cumulative_btc / self.initial_hodl_btc_baseline, 6
                )

    def record_sell_leg(
        self,
        btc_sold: float,
        avg_sell_price: float,
        strategy_tag: str = "STRAT_A_TREND",
        regime_at_entry: str = "BEARISH",
        sell_fee_rate: float = 0.001,
        sell_fee_type: str = "MAKER",
        sell_timestamp_myt: Optional[str] = None,
        fill_quality_note: str = "",
        rotation_id: Optional[str] = None,
    ) -> RotationRecord:
        if strategy_tag not in ("STRAT_A_TREND", "STRAT_B_MEAN_REV"):
            raise ValueError("strategy_tag must be STRAT_A_TREND or STRAT_B_MEAN_REV.")
        if sell_fee_type not in ("MAKER", "TAKER"):
            raise ValueError("sell_fee_type must be MAKER or TAKER.")
        gross_usdt = btc_sold * avg_sell_price
        sell_fee_usdt = round(gross_usdt * sell_fee_rate, 6)
        net_usdt = round(gross_usdt - sell_fee_usdt, 6)

        rec = RotationRecord(
            rotation_id=rotation_id or self._next_rotation_id(),
            strategy_tag=strategy_tag,
            regime_at_entry=regime_at_entry,
            sell_timestamp_myt=sell_timestamp_myt or now_myt_iso(),
            btc_sold=round(btc_sold, 8),
            avg_sell_price=round(avg_sell_price, 2),
            sell_fee_usdt=sell_fee_usdt,
            sell_fee_type=sell_fee_type,
            net_usdt_proceeds=net_usdt,
            fill_quality_note=fill_quality_note,
        )
        self.records.append(rec)
        return rec

    def close_buyback_leg(
        self,
        rotation_id: str,
        avg_buy_price: float,
        buy_fee_rate: float = 0.001,
        buy_fee_type: str = "MAKER",
        buy_timestamp_myt: Optional[str] = None,
        fill_quality_note: Optional[str] = None,
    ) -> RotationRecord:
        if buy_fee_type not in ("MAKER", "TAKER"):
            raise ValueError("buy_fee_type must be MAKER or TAKER.")
        target = next((r for r in self.records if r.rotation_id == rotation_id), None)
        if target is None:
            raise KeyError(f"Rotation ID not found: {rotation_id}")
        if target.is_closed:
            raise ValueError(f"Rotation {rotation_id} is already closed.")

        gross_btc_bought = target.net_usdt_proceeds / avg_buy_price
        buy_fee_btc = gross_btc_bought * buy_fee_rate
        net_btc_repurchased = gross_btc_bought - buy_fee_btc
        net_btc_delta = net_btc_repurchased - target.btc_sold
        btc_accretion_pct = (net_btc_delta / target.btc_sold) * 100.0

        target.buy_timestamp_myt = buy_timestamp_myt or now_myt_iso()
        target.avg_buy_price = round(avg_buy_price, 2)
        target.buy_fee_btc = round(buy_fee_btc, 8)
        target.buy_fee_type = buy_fee_type
        target.net_btc_repurchased = round(net_btc_repurchased, 6)
        target.net_btc_delta = round(net_btc_delta, 6)
        target.btc_accretion_pct = round(btc_accretion_pct, 2)
        if fill_quality_note:
            target.fill_quality_note = (
                f"{target.fill_quality_note}; {fill_quality_note}".strip("; ")
            )

        self._recompute_benchmarks()
        return target

    def record_completed_rotation(
        self,
        btc_sold: float,
        avg_sell_price: float,
        avg_buy_price: float,
        strategy_tag: str = "STRAT_A_TREND",
        regime_at_entry: str = "BEARISH",
        sell_fee_rate: float = 0.001,
        buy_fee_rate: float = 0.001,
        sell_fee_type: str = "MAKER",
        buy_fee_type: str = "MAKER",
        sell_timestamp_myt: Optional[str] = None,
        buy_timestamp_myt: Optional[str] = None,
        fill_quality_note: str = "",
    ) -> RotationRecord:
        rec = self.record_sell_leg(
            btc_sold=btc_sold,
            avg_sell_price=avg_sell_price,
            strategy_tag=strategy_tag,
            regime_at_entry=regime_at_entry,
            sell_fee_rate=sell_fee_rate,
            sell_fee_type=sell_fee_type,
            sell_timestamp_myt=sell_timestamp_myt,
            fill_quality_note=fill_quality_note,
        )
        return self.close_buyback_leg(
            rotation_id=rec.rotation_id,
            avg_buy_price=avg_buy_price,
            buy_fee_rate=buy_fee_rate,
            buy_fee_type=buy_fee_type,
            buy_timestamp_myt=buy_timestamp_myt,
        )

    def summary(self) -> Dict[str, Any]:
        closed = [r for r in self.records if r.is_closed]
        open_legs = [r for r in self.records if not r.is_closed]
        total_btc_delta = sum(r.net_btc_delta or 0.0 for r in closed)
        wins = sum(1 for r in closed if (r.net_btc_delta or 0.0) > 0)
        current_btc = self.initial_hodl_btc_baseline + total_btc_delta
        vs_hodl_ratio = current_btc / self.initial_hodl_btc_baseline if self.initial_hodl_btc_baseline > 0 else 1.0
        vs_hodl_pct = (vs_hodl_ratio - 1.0) * 100.0
        return {
            "initial_hodl_btc_baseline": round(self.initial_hodl_btc_baseline, 6),
            "current_portfolio_btc": round(current_btc, 6),
            "closed_rotations": len(closed),
            "open_rotations": len(open_legs),
            "accretive_rotations": wins,
            "win_rate_pct": round((wins / len(closed)) * 100.0, 2) if closed else 0.0,
            "cumulative_net_btc_delta": round(total_btc_delta, 6),
            "vs_hodl_btc_benchmark": round(vs_hodl_ratio, 6),
            "vs_hodl_outperformance_pct": round(vs_hodl_pct, 2),
        }

    def render_table(self) -> str:
        s = self.summary()
        lines = [
            "=" * 92,
            " HERMES BTC/USDT ROTATION SCORECARD (Benchmark: Net BTC vs Passive HODL)",
            "=" * 92,
            f" HODL Baseline: {s['initial_hodl_btc_baseline']:.6f} BTC | "
            f"Current BTC: {s['current_portfolio_btc']:.6f} BTC | "
            f"Net Delta: {s['cumulative_net_btc_delta']:+.6f} BTC ({s['vs_hodl_outperformance_pct']:+.2f}% vs HODL)",
            f" Closed Cycles: {s['closed_rotations']} (Accretive: {s['accretive_rotations']}, Win Rate: {s['win_rate_pct']:.1f}%) | "
            f"Open Legs: {s['open_rotations']}",
            "-" * 92,
            f" {'ID':<12} {'Strategy':<17} {'Sold BTC':>9} {'Sell $':>9} {'Buy $':>9} {'Net Δ BTC':>11} {'Accret%':>8} {'vs HODL':>8}",
            "-" * 92,
        ]
        for r in self.records:
            buy_p = f"{r.avg_buy_price:,.0f}" if r.avg_buy_price is not None else "OPEN"
            delta = f"{r.net_btc_delta:+.6f}" if r.net_btc_delta is not None else "OPEN"
            acc = f"{r.btc_accretion_pct:+.2f}%" if r.btc_accretion_pct is not None else "OPEN"
            hodl = f"{r.vs_hodl_btc_benchmark:.4f}x" if r.vs_hodl_btc_benchmark is not None else "OPEN"
            lines.append(
                f" {r.rotation_id:<12} {r.strategy_tag:<17} {r.btc_sold:>9.4f} {r.avg_sell_price:>9,.0f} "
                f"{buy_p:>9} {delta:>11} {acc:>8} {hodl:>8}"
            )
        lines.append("=" * 92)
        return "\n".join(lines)
