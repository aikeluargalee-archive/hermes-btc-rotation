"""Macro, Global Liquidity & Event-Catalyst adapter (FRED, DeFiLlama, manual feed)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.models import DataFreshness


class MacroCatalystAdapter(BaseAdapter):
    """Fetches US 10Y Real Yields (DFII10), Global Liquidity, Stablecoin MCap, and Catalyst Events."""

    provider_name = "macro_catalyst"

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        super().__init__(env=env)
        self.fred_key = self.env.get("FRED_API_KEY", "").strip()
        self.defillama_url = self.env.get("DEFILLAMA_STABLECOINS_URL", "https://stablecoins.llama.fi/stablecoins")
        self.manual_path = self.env.get("MACRO_MANUAL_FEED_PATH", "").strip()

    def fetch_global_liquidity(self, live: bool = False) -> FeedResult:
        if self.manual_path and Path(self.manual_path).exists():
            try:
                raw = json.loads(Path(self.manual_path).read_text(encoding="utf-8"))
                return FeedResult(
                    provider="macro_manual_injection",
                    metric_id="global_liquidity",
                    freshness=DataFreshness.DELAYED,
                    data=raw,
                )
            except (OSError, json.JSONDecodeError):
                pass
        if not self.fred_key:
            return self._missing("global_liquidity", "FRED_API_KEY absent and no manual macro feed configured.")
        if not live:
            return self._missing("global_liquidity", "Dry-run mode (live=False); FRED API not polled.")
        url = (
            "https://api.stlouisfed.org/fred/series/observations"
            f"?series_id=DFII10&api_key={self.fred_key}&file_type=json&sort_order=desc&limit=5"
        )
        payload = self._http_get_json(url)
        if not isinstance(payload, dict) or "observations" not in payload:
            return self._missing("global_liquidity", "FRED DFII10 endpoint unreachable.")
        return FeedResult(
            provider="fred_api",
            metric_id="global_liquidity",
            freshness=DataFreshness.LIVE,
            data={"dfii10_observations": payload["observations"]},
        )

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        return [self.fetch_global_liquidity(live=live)]
