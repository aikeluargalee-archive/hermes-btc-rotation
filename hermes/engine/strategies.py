"""Non-competing Strategy A (Trend Rotation) & Strategy B (6-Gate Mean Reversion) validators."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from hermes.models import ActiveStrategy, AlertLevel, BiasDirection, MarketRegime


@dataclass(frozen=True)
class StrategyB6GateBuyback:
    """Mandatory 6-Gate Exhaustion Buyback Sequence (Section 4)."""

    gate_1_shock_move: bool
    gate_2_volume_climax: bool
    gate_3_liquidity_sweep: bool
    gate_4_spot_cvd_deceleration: bool
    gate_5_level_reclaim: bool
    gate_6_higher_low_4h: bool

    @property
    def passed_count(self) -> int:
        return sum(
            [
                self.gate_1_shock_move,
                self.gate_2_volume_climax,
                self.gate_3_liquidity_sweep,
                self.gate_4_spot_cvd_deceleration,
                self.gate_5_level_reclaim,
                self.gate_6_higher_low_4h,
            ]
        )

    @property
    def all_passed(self) -> bool:
        return self.passed_count == 6

    def missing_gates(self) -> List[str]:
        labels = [
            (self.gate_1_shock_move, "Gate 1: Sharp downside shock move"),
            (self.gate_2_volume_climax, "Gate 2: Selling volume climax above baseline"),
            (self.gate_3_liquidity_sweep, "Gate 3: Sweep of prior swing low / liquidation pocket"),
            (self.gate_4_spot_cvd_deceleration, "Gate 4: Spot CVD selling deceleration / passive bid absorption"),
            (self.gate_5_level_reclaim, "Gate 5: Price reclaim above swept support level"),
            (self.gate_6_higher_low_4h, "Gate 6: Confirmed 4-hour Higher Low above sweep low"),
        ]
        return [msg for ok, msg in labels if not ok]


@dataclass(frozen=True)
class StrategyB6GateSell:
    """Mandatory 6-Gate Exhaustion Trim/Sell Sequence (Section 4)."""

    gate_1_resistance_test: bool
    gate_2_liquidity_cluster_tap: bool
    gate_3_momentum_fade: bool
    gate_4_failed_breakout: bool
    gate_5_spot_cvd_deterioration: bool
    gate_6_lower_high_or_failed_retest_4h: bool

    @property
    def passed_count(self) -> int:
        return sum(
            [
                self.gate_1_resistance_test,
                self.gate_2_liquidity_cluster_tap,
                self.gate_3_momentum_fade,
                self.gate_4_failed_breakout,
                self.gate_5_spot_cvd_deterioration,
                self.gate_6_lower_high_or_failed_retest_4h,
            ]
        )

    @property
    def all_passed(self) -> bool:
        return self.passed_count == 6

    def missing_gates(self) -> List[str]:
        labels = [
            (self.gate_1_resistance_test, "Gate 1: Surge into major structural resistance / VAH / AVWAP"),
            (self.gate_2_liquidity_cluster_tap, "Gate 2: Tap of overhead estimated liquidation cluster"),
            (self.gate_3_momentum_fade, "Gate 3: Buying velocity & candle expansion fade"),
            (self.gate_4_failed_breakout, "Gate 4: Failed acceptance above resistance"),
            (self.gate_5_spot_cvd_deterioration, "Gate 5: Spot CVD rollover / divergence beneath Perp CVD"),
            (self.gate_6_lower_high_or_failed_retest_4h, "Gate 6: Confirmed 4H Lower High or failed retest"),
        ]
        return [msg for ok, msg in labels if not ok]


@dataclass(frozen=True)
class StrategyAssessment:
    active_strategy: ActiveStrategy
    bias_direction: BiasDirection
    suggested_alert_level: AlertLevel
    has_watchlist_context: bool
    trigger_event_initiated: bool
    all_confirmations_closed: bool
    required_confirmations: List[str] = field(default_factory=list)
    anti_collision_cap_applied: bool = False
    max_usdt_deployment_cap_pct: float = 1.0
    notes: str = ""


def _parse_strat_b_buyback(telemetry: Dict[str, Any]) -> StrategyB6GateBuyback:
    s1 = telemetry.get("s1_micro_flow") or {}
    s2 = telemetry.get("s2_structure_regime") or {}
    spot = s1.get("spot_cvd") or {}
    lm = s1.get("liquidation_heatmap") or {}
    spot_state = str(spot.get("current_state", "")).upper()

    return StrategyB6GateBuyback(
        gate_1_shock_move=bool(s2.get("downside_shock_move", False)),
        gate_2_volume_climax=bool(s2.get("selling_volume_climax", False)),
        gate_3_liquidity_sweep=bool(s2.get("swept_4h_support", False) or lm.get("downside_cascade_completed", False)),
        gate_4_spot_cvd_deceleration=spot_state in ("SELLING_DECELERATING", "ABSORBING", "IMPROVING"),
        gate_5_level_reclaim=bool(s2.get("reclaimed_4h_support", False)),
        gate_6_higher_low_4h=bool(s2.get("higher_low_confirmed_4h", False)),
    )


def _parse_strat_b_sell(telemetry: Dict[str, Any]) -> StrategyB6GateSell:
    s1 = telemetry.get("s1_micro_flow") or {}
    s2 = telemetry.get("s2_structure_regime") or {}
    spot = s1.get("spot_cvd") or {}
    lm = s1.get("liquidation_heatmap") or {}
    vp = s1.get("historical_volume_profile") or {}
    spot_state = str(spot.get("current_state", "")).upper()

    return StrategyB6GateSell(
        gate_1_resistance_test=bool(s2.get("approaching_or_testing_resistance", False)),
        gate_2_liquidity_cluster_tap=bool(lm.get("overhead_liq_cluster_tapped", False)),
        gate_3_momentum_fade=bool(s2.get("upside_momentum_fading", False)),
        gate_4_failed_breakout=bool(
            s2.get("resistance_rejection_confirmed", False) or vp.get("failed_acceptance_above_vah", False)
        ),
        gate_5_spot_cvd_deterioration=spot_state in ("DETERIORATING", "SELLING_DOMINANT"),
        gate_6_lower_high_or_failed_retest_4h=bool(s2.get("lower_high_confirmed_4h", False)),
    )


def evaluate_strategies(
    regime: MarketRegime,
    telemetry: Dict[str, Any],
    bearish_buyback_cap_pct: float = 0.30,
) -> StrategyAssessment:
    """
    Evaluate Strategy A (Trend-Following) and Strategy B (Mean-Reversion) non-competitively.
    Applies Anti-Collision Rules so both never emit conflicting simultaneous execution calls.
    """
    s1 = telemetry.get("s1_micro_flow") or {}
    s2 = telemetry.get("s2_structure_regime") or {}
    spot = s1.get("spot_cvd") or {}
    spot_state = str(spot.get("current_state", "MISSING")).upper()

    buy_b = _parse_strat_b_buyback(telemetry)
    sell_b = _parse_strat_b_sell(telemetry)

    # 1. Check Strategy B Exhaustion Buyback (requires sweep + at least 3 gates to enter L2 developing)
    if buy_b.gate_3_liquidity_sweep and buy_b.passed_count >= 3:
        missing = buy_b.missing_gates()
        anti_collision = regime == MarketRegime.BEARISH
        cap = bearish_buyback_cap_pct if anti_collision else 1.0
        note = (
            "Anti-Collision Rule active: Strategy B buyback inside Bearish Regime capped to tactical tranche."
            if anti_collision
            else "Strategy B exhaustion buyback sequence progressing."
        )
        return StrategyAssessment(
            active_strategy=ActiveStrategy.STRATEGY_B_MEAN_REVERSION,
            bias_direction=BiasDirection.TACTICAL_BUY_BTC_FROM_USDT,
            suggested_alert_level=(
                AlertLevel.L3_EXECUTION_READY if buy_b.all_passed else AlertLevel.L2_DEVELOPING_OPPORTUNITY
            ),
            has_watchlist_context=True,
            trigger_event_initiated=True,
            all_confirmations_closed=buy_b.all_passed,
            required_confirmations=missing,
            anti_collision_cap_applied=anti_collision,
            max_usdt_deployment_cap_pct=cap,
            notes=note,
        )

    # 2. Check Strategy B Exhaustion Sell (6-gate sequence)
    if sell_b.gate_1_resistance_test and sell_b.gate_2_liquidity_cluster_tap and sell_b.passed_count >= 4:
        missing = sell_b.missing_gates()
        return StrategyAssessment(
            active_strategy=ActiveStrategy.STRATEGY_B_MEAN_REVERSION,
            bias_direction=BiasDirection.TACTICAL_SELL_BTC_TO_USDT,
            suggested_alert_level=(
                AlertLevel.L3_EXECUTION_READY if sell_b.all_passed else AlertLevel.L2_DEVELOPING_OPPORTUNITY
            ),
            has_watchlist_context=True,
            trigger_event_initiated=True,
            all_confirmations_closed=sell_b.all_passed,
            required_confirmations=missing,
            notes="Strategy B exhaustion sell sequence into overhead resistance/liquidation pocket.",
        )

    # 3. Strategy A — Trend-Following Inventory Rotation (Primary Strategy)
    price = float(s2.get("spot_price", 0.0))
    res_4h = float(s2.get("range_4h_resistance", 0.0))
    sup_4h = float(s2.get("range_4h_support", 0.0))
    ema21 = float(s2.get("daily_ema21", 0.0))

    if regime == MarketRegime.BEARISH:
        approaching_res = bool(s2.get("approaching_or_testing_resistance", False)) or (
            res_4h > 0 and price >= res_4h * 0.965
        )
        failed_retest = bool(s2.get("failed_breakdown_retest", False))
        if approaching_res or failed_retest:
            price_rejected = bool(
                s2.get("resistance_rejection_confirmed", False) or s2.get("lower_high_confirmed_4h", False)
            )
            spot_weakening = spot_state in ("DETERIORATING", "SELLING_DOMINANT") and bool(
                spot.get("sustained_breakdown_confirmed", False)
            )
            missing_confs: List[str] = []
            if not price_rejected:
                missing_confs.append(f"Price rejection at ${res_4h:,.0f} 4H resistance (or 4H Lower High)")
            if not spot_weakening:
                missing_confs.append("Sustained Spot CVD deterioration")

            all_closed = price_rejected and spot_weakening
            initiated = price_rejected or bool(s2.get("active_resistance_test", False))
            level = (
                AlertLevel.L3_EXECUTION_READY
                if all_closed
                else (AlertLevel.L2_DEVELOPING_OPPORTUNITY if initiated else AlertLevel.L1_WATCHLIST_ALERT)
            )
            return StrategyAssessment(
                active_strategy=ActiveStrategy.STRATEGY_A_TREND_ROTATION,
                bias_direction=BiasDirection.TACTICAL_SELL_BTC_TO_USDT,
                suggested_alert_level=level,
                has_watchlist_context=True,
                trigger_event_initiated=initiated,
                all_confirmations_closed=all_closed,
                required_confirmations=missing_confs,
                notes="Strategy A Bearish Regime: prepare tactical BTC -> USDT rotation into failed recovery.",
            )

    elif regime == MarketRegime.BULLISH:
        pullback_to_support = bool(s2.get("orderly_pullback_to_ema21_or_val", False)) or (
            ema21 > 0 and abs(price - ema21) / ema21 <= 0.015
        )
        if pullback_to_support:
            spot_firm = spot_state in ("IMPROVING", "ABSORBING", "BUYING_DOMINANT") and bool(
                spot.get("sustained_demand_confirmed", False)
            )
            hl_ok = bool(s2.get("higher_low_confirmed_4h", False))
            missing_confs = []
            if not hl_ok:
                missing_confs.append("4H Higher Low confirmation at rising EMA21 / AVWAP / VAL")
            if not spot_firm:
                missing_confs.append("Confirmed Spot CVD buyer control on pullback")
            all_closed = spot_firm and hl_ok
            return StrategyAssessment(
                active_strategy=ActiveStrategy.STRATEGY_A_TREND_ROTATION,
                bias_direction=BiasDirection.TACTICAL_BUY_BTC_FROM_USDT,
                suggested_alert_level=(
                    AlertLevel.L3_EXECUTION_READY if all_closed else AlertLevel.L1_WATCHLIST_ALERT
                ),
                has_watchlist_context=True,
                trigger_event_initiated=hl_ok,
                all_confirmations_closed=all_closed,
                required_confirmations=missing_confs,
                notes="Strategy A Bullish Regime: accumulate BTC on orderly pullback; protect Core BTC.",
            )

    elif regime == MarketRegime.SIDEWAYS:
        # Throttle frequency to zero in choppy mid-range (POC)
        near_res = res_4h > 0 and price >= res_4h * 0.99
        near_sup = sup_4h > 0 and price <= sup_4h * 1.01
        if near_res:
            rej = bool(s2.get("resistance_rejection_confirmed", False))
            spot_weak = spot_state in ("DETERIORATING", "SELLING_DOMINANT") and bool(
                spot.get("sustained_breakdown_confirmed", False)
            )
            missing_confs = []
            if not rej:
                missing_confs.append("Confirmed rejection at range resistance (VAH)")
            if not spot_weak:
                missing_confs.append("Confirmed Spot CVD deterioration at VAH")
            return StrategyAssessment(
                active_strategy=ActiveStrategy.STRATEGY_A_TREND_ROTATION,
                bias_direction=BiasDirection.TACTICAL_SELL_BTC_TO_USDT,
                suggested_alert_level=(
                    AlertLevel.L3_EXECUTION_READY if (rej and spot_weak) else AlertLevel.L1_WATCHLIST_ALERT
                ),
                has_watchlist_context=True,
                trigger_event_initiated=rej,
                all_confirmations_closed=(rej and spot_weak),
                required_confirmations=missing_confs,
                notes="Sideways range extreme (VAH) tactical trim setup.",
            )
        if near_sup:
            rec = bool(s2.get("reclaimed_4h_support", False))
            spot_ok = spot_state in ("IMPROVING", "ABSORBING") and bool(
                spot.get("sustained_demand_confirmed", False)
            )
            missing_confs = []
            if not rec:
                missing_confs.append("Confirmed sweep/reclaim at range support (VAL)")
            if not spot_ok:
                missing_confs.append("Confirmed Spot CVD improvement at VAL")
            return StrategyAssessment(
                active_strategy=ActiveStrategy.STRATEGY_A_TREND_ROTATION,
                bias_direction=BiasDirection.TACTICAL_BUY_BTC_FROM_USDT,
                suggested_alert_level=(
                    AlertLevel.L3_EXECUTION_READY if (rec and spot_ok) else AlertLevel.L1_WATCHLIST_ALERT
                ),
                has_watchlist_context=True,
                trigger_event_initiated=rec,
                all_confirmations_closed=(rec and spot_ok),
                required_confirmations=missing_confs,
                notes="Sideways range extreme (VAL) tactical buyback setup.",
            )

    return StrategyAssessment(
        active_strategy=ActiveStrategy.NONE,
        bias_direction=BiasDirection.STAND_DOWN,
        suggested_alert_level=AlertLevel.L0_STAND_DOWN,
        has_watchlist_context=False,
        trigger_event_initiated=False,
        all_confirmations_closed=False,
        required_confirmations=["No clean structural zone or exhaustion trigger active."],
        notes="Mid-range / unconfirmed regime posture -> STAND_DOWN.",
    )
