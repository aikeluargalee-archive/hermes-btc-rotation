"""Binance Spot API v3 adapter: L2 depth, Spot CVD (aggTrades), and 1H/4H/1D klines."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.models import DataFreshness


class BinanceSpotAdapter(BaseAdapter):
    """Public Binance Spot API v3 adapter with global mirror fallback (geo-safe for GitHub Actions)."""

    provider_name = "binance_spot_v3"
    DEFAULT_MIRRORS = (
        "https://data-api.binance.vision",
        "https://api.binance.com",
    )

    def __init__(self, env: Optional[Dict[str, str]] = None, symbol: str = "BTCUSDT") -> None:
        super().__init__(env=env)
        self.symbol = symbol
        custom = self.env.get("BINANCE_SPOT_BASE_URL", "").strip().rstrip("/")
        self.base_urls = [custom] if custom else list(self.DEFAULT_MIRRORS)
        if custom and "https://data-api.binance.vision" not in self.base_urls:
            self.base_urls.append("https://data-api.binance.vision")
        self.base_url = self.base_urls[0]

    def _get_with_mirror_fallback(self, path_and_query: str) -> Optional[Any]:
        for base in self.base_urls:
            res = self._http_get_json(f"{base}{path_and_query}")
            if res is not None:
                return res
        return None

    def fetch_orderbook_depth(self, limit: int = 500, live: bool = False) -> FeedResult:
        if not live:
            return self._missing("orderbook_depth", "Dry-run mode (live=False); Binance depth not polled.")
        payload = self._get_with_mirror_fallback(f"/api/v3/depth?symbol={self.symbol}&limit={limit}")
        if not payload or "bids" not in payload or "asks" not in payload:
            return self._missing("orderbook_depth", "Binance /api/v3/depth request failed or unavailable.")
        bids = [(float(p), float(q)) for p, q in payload["bids"]]
        asks = [(float(p), float(q)) for p, q in payload["asks"]]
        mid = (bids[0][0] + asks[0][0]) / 2.0 if bids and asks else 0.0
        bands = {}
        for pct in (0.01, 0.02, 0.05):
            bid_vol = sum(q for p, q in bids if p >= mid * (1 - pct))
            ask_vol = sum(q for p, q in asks if p <= mid * (1 + pct))
            bands[f"band_{int(pct * 100)}pct"] = {
                "bid_btc": round(bid_vol, 4),
                "ask_btc": round(ask_vol, 4),
                "imbalance_ratio": round(bid_vol / ask_vol, 4) if ask_vol > 0 else None,
            }
        return FeedResult(
            provider=self.provider_name,
            metric_id="orderbook_depth",
            freshness=DataFreshness.LIVE,
            data={"mid_price": mid, "bands": bands, "bids": bids, "asks": asks, "top_bids": bids[:10], "top_asks": asks[:10]},
        )

    def fetch_spot_cvd(self, limit: int = 1000, live: bool = False) -> FeedResult:
        if not live:
            return self._missing("spot_cvd", "Dry-run mode (live=False); Binance aggTrades not polled.")
        trades = self._get_with_mirror_fallback(f"/api/v3/aggTrades?symbol={self.symbol}&limit={limit}")
        if not isinstance(trades, list) or not trades:
            return self._missing("spot_cvd", "Binance /api/v3/aggTrades request failed or empty.")
        # In Binance aggTrades, 'm' == True means buyer is maker -> trade was seller-initiated (market sell).
        buy_vol = sum(float(t["q"]) for t in trades if not t.get("m", False))
        sell_vol = sum(float(t["q"]) for t in trades if t.get("m", False))
        delta_btc = buy_vol - sell_vol
        return FeedResult(
            provider=self.provider_name,
            metric_id="spot_cvd",
            freshness=DataFreshness.LIVE,
            data={
                "sample_trades": len(trades),
                "taker_buy_btc": round(buy_vol, 4),
                "taker_sell_btc": round(sell_vol, 4),
                "spot_cvd_delta_btc": round(delta_btc, 4),
            },
        )

    def fetch_klines(self, interval: str = "4h", limit: int = 220, live: bool = False) -> FeedResult:
        metric_id = "anchored_vwap" if interval == "4h" else "historical_volume_profile"
        if not live:
            return self._missing(metric_id, f"Dry-run mode (live=False); Binance {interval} klines not polled.")
        raw = self._get_with_mirror_fallback(f"/api/v3/klines?symbol={self.symbol}&interval={interval}&limit={limit}")
        if not isinstance(raw, list) or not raw:
            return self._missing(metric_id, f"Binance /api/v3/klines ({interval}) failed.")
        candles = [
            {
                "open_time": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume_btc": float(k[5]),
                "taker_buy_btc": float(k[9]),
            }
            for k in raw
        ]
        return FeedResult(
            provider=self.provider_name,
            metric_id=metric_id,
            freshness=DataFreshness.LIVE,
            data={"interval": interval, "candles": candles},
        )

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        return [
            self.fetch_spot_cvd(live=live),
            self.fetch_orderbook_depth(live=live),
            self.fetch_klines(interval="4h", live=live),
            self.fetch_klines(interval="1d", live=live),
        ]
