"""CoinGlass API v4 adapter with strict BTC-coin OI normalization & graceful fallback."""

from __future__ import annotations

from typing import Dict, List, Optional

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.models import DataFreshness


class CoinGlassAdapter(BaseAdapter):
    """CoinGlass API v4 adapter for liquidation heatmaps, BTC-denominated OI, funding, ETFs, and options OI."""

    provider_name = "coinglass_v4"

    ENDPOINTS = {
        "liquidation_heatmap": "/api/futures/liquidation/heatmap/model2?symbol=BTC&range=3d",
        "aggregate_oi_btc": "/api/futures/openInterest/aggregated-history?symbol=BTC&interval=4h&unit=coin",
        "oi_weighted_funding": "/api/futures/fundingRate/oi-weight-ohlc-history?symbol=BTC&interval=4h",
        "etf_netflows": "/api/bitcoin/etf/flow-history",
        "options_oi": "/api/option/exchange-oi-history?symbol=BTC&unit=coin",
        "spot_cvd_agg": "/api/spot/taker-buysell-volume/history?symbol=BTC&interval=4h",
    }

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        super().__init__(env=env)
        self.api_key = self.env.get("COINGLASS_API_KEY", "").strip()
        self.base_url = self.env.get("COINGLASS_BASE_URL", "https://open-api-v4.coinglass.com").rstrip("/")

    def _headers(self) -> Dict[str, str]:
        return {"CG-API-KEY": self.api_key, "accept": "application/json"}

    def fetch_metric(self, metric_id: str, live: bool = False) -> FeedResult:
        if not self.api_key:
            return self._missing(
                metric_id,
                "COINGLASS_API_KEY not configured; graceful fallback to MISSING_FEEDS.",
            )
        if not live:
            return self._missing(metric_id, "Dry-run mode (live=False); CoinGlass API not polled.")
        endpoint = self.ENDPOINTS.get(metric_id)
        if not endpoint:
            return self._missing(metric_id, f"Unknown CoinGlass metric_id: {metric_id}")
        payload = self._http_get_json(f"{self.base_url}{endpoint}", headers=self._headers())
        if not isinstance(payload, dict) or str(payload.get("code")) != "0":
            return self._missing(metric_id, f"CoinGlass API v4 returned error or unreachable for {metric_id}.")
        data = {"raw": payload.get("data")}
        if metric_id == "aggregate_oi_btc":
            data["unit"] = "BTC_COINS"
        if metric_id == "liquidation_heatmap":
            data["confidence"] = "ESTIMATE_ONLY"
        return FeedResult(
            provider=self.provider_name,
            metric_id=metric_id,
            freshness=DataFreshness.LIVE,
            data=data,
        )

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        return [
            self.fetch_metric("liquidation_heatmap", live=live),
            self.fetch_metric("aggregate_oi_btc", live=live),
            self.fetch_metric("etf_netflows", live=live),
        ]
