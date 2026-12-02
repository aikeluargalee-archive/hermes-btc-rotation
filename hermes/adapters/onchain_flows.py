"""On-chain & institutional flow adapter (CryptoQuant / Glassnode + manual daily JSON/CSV fallback)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.models import MYT, DataFreshness


class OnChainFlowsAdapter(BaseAdapter):
    """Fetches Exchange Netflows, SOPR/STH-SOPR, ETF Netflows, and Stablecoin Exchange Balances."""

    provider_name = "onchain_flows"
    METRICS = (
        "etf_netflows",
        "exchange_netflows",
        "sopr_sth_sopr",
        "stablecoin_exchange_balances",
    )

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        super().__init__(env=env)
        self.cryptoquant_key = self.env.get("CRYPTOQUANT_API_KEY", "").strip()
        self.glassnode_key = self.env.get("GLASSNODE_API_KEY", "").strip()
        self.manual_feed_path = self.env.get("ONCHAIN_MANUAL_FEED_PATH", "").strip()

    def _load_manual_fallback(self) -> Optional[Dict]:
        if not self.manual_feed_path:
            return None
        path = Path(self.manual_feed_path)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _classify_manual_freshness(self, updated_iso: Optional[str]) -> DataFreshness:
        if not updated_iso:
            return DataFreshness.DELAYED
        try:
            ts = datetime.fromisoformat(updated_iso)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=MYT)
            age = datetime.now(MYT) - ts.astimezone(MYT)
            return DataFreshness.LIVE if age <= timedelta(hours=24) else DataFreshness.DELAYED
        except ValueError:
            return DataFreshness.DELAYED

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        manual = self._load_manual_fallback()
        results: List[FeedResult] = []
        has_paid_key = bool(self.cryptoquant_key or self.glassnode_key)

        for metric_id in self.METRICS:
            if manual and metric_id in manual and manual[metric_id] is not None:
                freshness = self._classify_manual_freshness(manual.get("timestamp_myt"))
                results.append(
                    FeedResult(
                        provider="onchain_manual_injection",
                        metric_id=metric_id,
                        freshness=freshness,
                        data=manual[metric_id] if isinstance(manual[metric_id], dict) else {"value": manual[metric_id]},
                    )
                )
            elif not has_paid_key:
                results.append(
                    self._missing(
                        metric_id,
                        "CRYPTOQUANT_API_KEY / GLASSNODE_API_KEY absent and no manual snapshot injected.",
                    )
                )
            elif not live:
                results.append(self._missing(metric_id, "Dry-run mode (live=False); paid on-chain APIs not polled."))
            else:
                # Stubbed endpoint hook ready for customer-specific paid CryptoQuant/Glassnode plan endpoints.
                results.append(
                    self._missing(
                        metric_id,
                        "Paid on-chain endpoint mapping requires plan-specific endpoint activation.",
                    )
                )
        return results
