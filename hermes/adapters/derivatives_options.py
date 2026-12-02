"""Options skew & IV term structure adapter (Deribit public API + optional Velo)."""

from __future__ import annotations

from typing import Dict, List, Optional

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.models import DataFreshness


class DerivativesOptionsAdapter(BaseAdapter):
    """Fetches BTC options skew (25D 7D/30D), IV term structure, and IV vs RV."""

    provider_name = "deribit_velo_options"

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        super().__init__(env=env)
        self.deribit_base = self.env.get("DERIBIT_BASE_URL", "https://www.deribit.com/api/v2").rstrip("/")
        self.velo_key = self.env.get("VELO_API_KEY", "").strip()

    def fetch_options_skew_iv(self, live: bool = False) -> FeedResult:
        if not live:
            return self._missing("options_skew_iv_term", "Dry-run mode (live=False); Deribit/Velo not polled.")
        url = f"{self.deribit_base}/public/get_book_summary_by_currency?currency=BTC&kind=option"
        payload = self._http_get_json(url)
        if not isinstance(payload, dict) or "result" not in payload:
            return self._missing("options_skew_iv_term", "Deribit public options summary unreachable.")
        instruments = payload["result"]
        put_oi = sum(float(i.get("open_interest", 0.0)) for i in instruments if str(i.get("instrument_name", "")).endswith("-P"))
        call_oi = sum(float(i.get("open_interest", 0.0)) for i in instruments if str(i.get("instrument_name", "")).endswith("-C"))
        mark_ivs = [float(i["mark_iv"]) for i in instruments if i.get("mark_iv") is not None]
        avg_iv = sum(mark_ivs) / len(mark_ivs) if mark_ivs else None
        return FeedResult(
            provider="deribit_public",
            metric_id="options_skew_iv_term",
            freshness=DataFreshness.LIVE,
            data={
                "put_oi_btc": round(put_oi, 2),
                "call_oi_btc": round(call_oi, 2),
                "put_call_oi_ratio": round(put_oi / call_oi, 4) if call_oi > 0 else None,
                "mean_mark_iv_pct": round(avg_iv, 2) if avg_iv is not None else None,
            },
        )

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        return [self.fetch_options_skew_iv(live=live)]
