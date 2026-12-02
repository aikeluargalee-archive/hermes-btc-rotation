"""Typed domain models & Section 8 JSON contract definitions for Hermes v1.0."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

MYT = timezone(timedelta(hours=8))


def now_myt_iso() -> str:
    """Return current timestamp formatted in MYT (+08:00) ISO-8601."""
    return datetime.now(MYT).replace(microsecond=0).isoformat()


class ProfileId(str, Enum):
    S1_MICRO_FLOW = "S1_MICRO_FLOW"
    S2_STRUCTURE_REGIME = "S2_STRUCTURE_REGIME"
    S3_DERIVATIVES = "S3_DERIVATIVES"
    S4_ONCHAIN_FLOW = "S4_ONCHAIN_FLOW"
    S5_MACRO_CATALYST = "S5_MACRO_CATALYST"
    S6_HERMES_DESK = "S6_HERMES_DESK"


class DataFreshness(str, Enum):
    LIVE = "LIVE"
    DELAYED = "DELAYED"
    MISSING_FEEDS = "MISSING_FEEDS"


class DirectionalBias(str, Enum):
    BEARISH = "BEARISH"
    BULLISH = "BULLISH"
    NEUTRAL = "NEUTRAL"
    EXHAUSTION_REVERSAL = "EXHAUSTION_REVERSAL"


class MarketRegime(str, Enum):
    BEARISH = "BEARISH"
    BULLISH = "BULLISH"
    SIDEWAYS = "SIDEWAYS"


class AlertLevel(str, Enum):
    L0_STAND_DOWN = "L0_STAND_DOWN"
    L1_WATCHLIST_ALERT = "L1_WATCHLIST_ALERT"
    L2_DEVELOPING_OPPORTUNITY = "L2_DEVELOPING_OPPORTUNITY"
    L3_EXECUTION_READY = "L3_EXECUTION_READY"


class ActiveStrategy(str, Enum):
    NONE = "NONE"
    STRATEGY_A_TREND_ROTATION = "STRATEGY_A_TREND_ROTATION"
    STRATEGY_B_MEAN_REVERSION = "STRATEGY_B_MEAN_REVERSION"


class BiasDirection(str, Enum):
    STAND_DOWN = "STAND_DOWN"
    TACTICAL_SELL_BTC_TO_USDT = "TACTICAL_SELL_BTC_TO_USDT"
    TACTICAL_BUY_BTC_FROM_USDT = "TACTICAL_BUY_BTC_FROM_USDT"


class Significance(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class OrderSide(str, Enum):
    BID = "BID"
    ASK = "ASK"


class LiquidityStrength(str, Enum):
    LIGHT = "LIGHT"
    MODERATE = "MODERATE"
    HEAVY = "HEAVY"


class LiquidationSide(str, Enum):
    LONG_LIQ = "LONG_LIQ"
    SHORT_LIQ = "SHORT_LIQ"


@dataclass(frozen=True)
class StateChange:
    metric: str
    previous_state: str
    current_state: str
    significance: Significance
    note: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metric": self.metric,
            "previous_state": self.previous_state,
            "current_state": self.current_state,
            "significance": self.significance.value,
            "note": self.note,
        }


@dataclass(frozen=True)
class VisibleOrderBookZone:
    """Actual resting order-book liquidity (strictly separated from liquidation estimates)."""

    side: OrderSide
    price_zone: Tuple[float, float]
    strength: LiquidityStrength

    def __post_init__(self) -> None:
        if len(self.price_zone) != 2 or self.price_zone[0] > self.price_zone[1]:
            raise ValueError(f"Invalid price_zone: {self.price_zone}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "side": self.side.value,
            "price_zone": [self.price_zone[0], self.price_zone[1]],
            "strength": self.strength.value,
        }


@dataclass(frozen=True)
class EstimatedLiquidationCluster:
    """Probabilistic leverage liquidation estimate — NEVER guaranteed S/R (Guardrail #2)."""

    side: LiquidationSide
    price_zone: Tuple[float, float]
    confidence: str = "ESTIMATE_ONLY"

    def __post_init__(self) -> None:
        if self.confidence != "ESTIMATE_ONLY":
            raise ValueError(
                "Guardrail #2 Firewall Violation: EstimatedLiquidationCluster.confidence "
                "must always be 'ESTIMATE_ONLY'."
            )
        if len(self.price_zone) != 2 or self.price_zone[0] > self.price_zone[1]:
            raise ValueError(f"Invalid price_zone: {self.price_zone}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "side": self.side.value,
            "price_zone": [self.price_zone[0], self.price_zone[1]],
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class SeparatedLiquidityContext:
    """Architectural firewall between visible resting L2 liquidity and estimated liquidations."""

    visible_orderbook_zones: List[VisibleOrderBookZone] = field(default_factory=list)
    estimated_liquidation_clusters: List[EstimatedLiquidationCluster] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "visible_orderbook_zones": [z.to_dict() for z in self.visible_orderbook_zones],
            "estimated_liquidation_clusters": [c.to_dict() for c in self.estimated_liquidation_clusters],
        }


@dataclass(frozen=True)
class ConfirmationStatus:
    ready_for_execution: bool
    missing_confirmations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ready_for_execution": self.ready_for_execution,
            "missing_confirmations": list(self.missing_confirmations),
        }


@dataclass(frozen=True)
class SpecialistPacket:
    """Exact Section 8 JSON contract for Specialist Profiles S1-S5."""

    profile_id: ProfileId
    timestamp_myt: str
    data_freshness_status: DataFreshness
    missing_metrics: List[str]
    directional_bias: DirectionalBias
    signal_strength_0_to_100: int
    state_changes_detected: List[StateChange]
    separated_liquidity_context: SeparatedLiquidityContext
    confirmation_status: ConfirmationStatus

    def __post_init__(self) -> None:
        if not (0 <= self.signal_strength_0_to_100 <= 100):
            raise ValueError("signal_strength_0_to_100 must be between 0 and 100.")
        if self.profile_id == ProfileId.S6_HERMES_DESK:
            raise ValueError("SpecialistPacket is for S1-S5 only.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": self.profile_id.value,
            "timestamp_myt": self.timestamp_myt,
            "data_freshness_status": self.data_freshness_status.value,
            "missing_metrics": list(self.missing_metrics),
            "directional_bias": self.directional_bias.value,
            "signal_strength_0_to_100": int(self.signal_strength_0_to_100),
            "state_changes_detected": [sc.to_dict() for sc in self.state_changes_detected],
            "separated_liquidity_context": self.separated_liquidity_context.to_dict(),
            "confirmation_status": self.confirmation_status.to_dict(),
        }


@dataclass(frozen=True)
class DashboardSummary:
    short_rotation_status: str
    buyback_status: str
    execution_decision: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "short_rotation_status": self.short_rotation_status,
            "buyback_status": self.buyback_status,
            "execution_decision": self.execution_decision,
        }


@dataclass(frozen=True)
class ProposedLimitPlan:
    action: str  # "SELL_TACTICAL_BTC_LIMIT" | "BUY_TACTICAL_BTC_LIMIT"
    core_btc_protected: bool
    zone_usd: Tuple[float, float]
    invalidation_usd: float
    min_rr_check_passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "core_btc_protected": self.core_btc_protected,
            "zone_usd": [self.zone_usd[0], self.zone_usd[1]],
            "invalidation_usd": self.invalidation_usd,
            "min_rr_check_passed": self.min_rr_check_passed,
        }


@dataclass(frozen=True)
class GuardrailAudit:
    all_10_rules_passed: bool
    veto_reason: Optional[str] = None
    rule_results: Dict[str, bool] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_protocol_dict(self) -> Dict[str, Any]:
        """Exact Section 8 JSON block for guardrail_audit."""
        return {
            "all_10_rules_passed": self.all_10_rules_passed,
            "veto_reason": self.veto_reason,
        }


@dataclass(frozen=True)
class SynthesizerOutput:
    """Exact Section 8 JSON contract for Chief Synthesizer (S6_HERMES_DESK)."""

    timestamp_myt: str
    market_regime: MarketRegime
    alert_level: AlertLevel
    active_strategy: ActiveStrategy
    bias_direction: BiasDirection
    confidence_score: int
    data_completeness_pct: int
    dashboard_summary: DashboardSummary
    required_confirmations_for_L3: List[str]
    proposed_limit_plan_if_confirmed: Optional[ProposedLimitPlan]
    guardrail_audit: GuardrailAudit

    def to_dict(self) -> Dict[str, Any]:
        """Emit exact Section 8 JSON payload."""
        return {
            "timestamp_myt": self.timestamp_myt,
            "market_regime": self.market_regime.value,
            "alert_level": self.alert_level.value,
            "active_strategy": self.active_strategy.value,
            "bias_direction": self.bias_direction.value,
            "confidence_score": int(self.confidence_score),
            "data_completeness_pct": int(self.data_completeness_pct),
            "dashboard_summary": self.dashboard_summary.to_dict(),
            "required_confirmations_for_L3": list(self.required_confirmations_for_L3),
            "proposed_limit_plan_if_confirmed": (
                self.proposed_limit_plan_if_confirmed.to_dict()
                if self.proposed_limit_plan_if_confirmed is not None
                else None
            ),
            "guardrail_audit": self.guardrail_audit.to_protocol_dict(),
        }


@dataclass
class PortfolioInventory:
    """Three-bucket spot inventory model (Core BTC, Tactical BTC, USDT Reserve)."""

    core_btc: float
    tactical_btc: float
    usdt_reserve: float
    spot_price_usd: float

    @property
    def total_btc(self) -> float:
        return self.core_btc + self.tactical_btc

    @property
    def btc_value_usd(self) -> float:
        return self.total_btc * self.spot_price_usd

    @property
    def total_equity_usd(self) -> float:
        return self.btc_value_usd + self.usdt_reserve

    @property
    def btc_allocation_pct(self) -> float:
        if self.total_equity_usd <= 0:
            return 0.0
        return self.btc_value_usd / self.total_equity_usd

    @property
    def usdt_allocation_pct(self) -> float:
        if self.total_equity_usd <= 0:
            return 0.0
        return self.usdt_reserve / self.total_equity_usd


@dataclass(frozen=True)
class CandidateTradeRequest:
    """Candidate action evaluated by the 10-Guardrail engine before execution."""

    action: str  # "SELL_TACTICAL_BTC_LIMIT" | "BUY_TACTICAL_BTC_LIMIT" | "STAND_DOWN"
    order_type: str  # "LIMIT" | "MARKET"
    quantity_btc: float
    entry_price: float
    target_price: float
    invalidation_price: float
    alert_level: AlertLevel
    active_strategy: ActiveStrategy
    market_regime: MarketRegime
    missing_confirmations: List[str] = field(default_factory=list)
    touches_core_btc: bool = False
    rsi_oversold_only: bool = False
    relies_solely_on_liq_cluster: bool = False
    is_chasing_breakdown_or_breakout: bool = False
    crosses_spread_taker: bool = False
    unbudgeted_average_down: bool = False
    spot_cvd_supports_direction: bool = True
    spot_orderflow_missing: bool = False
    news_audit_window_active: bool = False
    fee_rate_per_leg: float = 0.001
    atr_1d_usd: Optional[float] = None
    explicit_regime_override: bool = False
