"""Adapter Registry: orchestrates data providers and computes weighted data_completeness_pct."""

from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from hermes.adapters.base import FeedResult
from hermes.adapters.binance_spot import BinanceSpotAdapter
from hermes.adapters.coinglass import CoinGlassAdapter
from hermes.adapters.derivatives_options import DerivativesOptionsAdapter
from hermes.adapters.macro_catalyst import MacroCatalystAdapter
from hermes.adapters.onchain_flows import OnChainFlowsAdapter
from hermes.config_loader import load_env_config, load_priority_matrix


class AdapterRegistry:
    """Aggregates all protocol feeds and computes priority-weighted data completeness."""

    def __init__(self, env: Optional[Dict[str, str]] = None) -> None:
        self.env = env if env is not None else load_env_config()
        self.priority_matrix = load_priority_matrix()
        self.binance = BinanceSpotAdapter(env=self.env)
        self.coinglass = CoinGlassAdapter(env=self.env)
        self.onchain = OnChainFlowsAdapter(env=self.env)
        self.options = DerivativesOptionsAdapter(env=self.env)
        self.macro = MacroCatalystAdapter(env=self.env)

    def poll_all(self, live: bool = False) -> Dict[str, FeedResult]:
        """Poll all adapters and prefer available feeds when multiple providers cover a metric."""
        by_metric: Dict[str, FeedResult] = {}
        all_results: List[FeedResult] = []
        for adapter in (self.binance, self.coinglass, self.onchain, self.options, self.macro):
            all_results.extend(adapter.fetch_all(live=live))
        for res in all_results:
            existing = by_metric.get(res.metric_id)
            if existing is None or (not existing.is_available and res.is_available):
                by_metric[res.metric_id] = res
        return by_metric

    def compute_completeness(self, available_metrics: Set[str]) -> Tuple[int, List[str]]:
        """Compute weighted data_completeness_pct (0-100) and ordered missing metric list."""
        feeds = self.priority_matrix["feeds"]
        total_weight = sum(f["weight"] for f in feeds)
        present_weight = 0
        missing: List[str] = []
        for feed in feeds:
            mid = feed["metric_id"]
            if mid in available_metrics:
                present_weight += feed["weight"]
            else:
                missing.append(mid)
        pct = round((present_weight / total_weight) * 100) if total_weight > 0 else 0
        return int(pct), missing
