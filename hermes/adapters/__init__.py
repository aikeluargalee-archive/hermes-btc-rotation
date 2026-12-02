"""Data-fetcher adapters for Hermes-BTC-Rotation Protocol."""

from hermes.adapters.base import BaseAdapter, FeedResult
from hermes.adapters.binance_spot import BinanceSpotAdapter
from hermes.adapters.coinglass import CoinGlassAdapter
from hermes.adapters.derivatives_options import DerivativesOptionsAdapter
from hermes.adapters.macro_catalyst import MacroCatalystAdapter
from hermes.adapters.onchain_flows import OnChainFlowsAdapter
from hermes.adapters.registry import AdapterRegistry

__all__ = [
    "BaseAdapter",
    "FeedResult",
    "BinanceSpotAdapter",
    "CoinGlassAdapter",
    "OnChainFlowsAdapter",
    "DerivativesOptionsAdapter",
    "MacroCatalystAdapter",
    "AdapterRegistry",
]
