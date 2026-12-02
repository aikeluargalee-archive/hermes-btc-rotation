"""S6: Chief Synthesizer & Execution Gatekeeper (HERMES_DESK_SYNTHESIZER)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from hermes.adapters.registry import AdapterRegistry
from hermes.config_loader import load_protocol_config
from hermes.engine.guardrails import DeskGuardrailEngine
from hermes.engine.news_filter import NewsReactionAssessment, NewsReactionFilter
from hermes.engine.risk_sizing import calculate_atr_position_size
from hermes.engine.state_machine import AlertStateMachine
from hermes.engine.strategies import StrategyAssessment, evaluate_strategies
from hermes.models import (
    ActiveStrategy,
    AlertLevel,
    BiasDirection,
    CandidateTradeRequest,
    DashboardSummary,
    DirectionalBias,
    GuardrailAudit,
    MarketRegime,
    PortfolioInventory,
    ProfileId,
    ProposedLimitPlan,
    SpecialistPacket,
    SynthesizerOutput,
    now_myt_iso,
)
from hermes.specialists import (
    S1MicroFlowSpecialist,
    S2StructureRegimeSpecialist,
    S3DerivativesSpecialist,
    S4OnChainFlowSpecialist,
    S5MacroCatalystSpecialist,
)


@dataclass(frozen=True)
class ScenarioGrade:
    consideration: str
    grade: str
    reasoning: str


@dataclass(frozen=True)
class SynthesisBundle:
    """Full synthesis result containing exact Section 8 S6 JSON plus dashboard context."""

    output: SynthesizerOutput
    specialist_packets: Dict[str, SpecialistPacket]
    missing_metrics: List[str]
    missing_evidence_labels: List[str]
    critical_reference_levels: Dict[str, Any]
    scenario_evaluations: List[ScenarioGrade]
    news_assessment: NewsReactionAssessment
    strategy_assessment: StrategyAssessment


class HermesDeskSynthesizer:
    """
    Orchestrates S1-S5 specialists, resolves conflicts via hierarchy weighting,
    applies Strategy A/B rules + News-Reaction Filter + 10 Permanent Desk Guardrails,
    and outputs the exact Section 8 S6_HERMES_DESK contract.
    """

    METRIC_LABELS = {
        "spot_cvd": "Spot Order Flow (Spot CVD)",
        "orderbook_depth": "Spot Order-Book Depth",
        "liquidation_heatmap": "Liquidation Map",
        "etf_netflows": "ETF Flows",
        "exchange_netflows": "Exchange Flows",
        "aggregate_oi_btc": "Aggregate OI (BTC)",
        "sopr_sth_sopr": "SOPR / STH-SOPR",
        "anchored_vwap": "Anchored VWAP",
        "historical_volume_profile": "Historical Volume Profile",
        "options_skew_iv_term": "Options Skew & IV Term",
        "global_liquidity": "Global Liquidity",
        "stablecoin_exchange_balances": "Stablecoin Exchange Balances",
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_protocol_config()
        self.registry = AdapterRegistry(env={})
        self.guardrails = DeskGuardrailEngine(config=self.config)
        self.news_filter = NewsReactionFilter(
            min_audit_minutes=int(self.config["news_reaction_filter"]["min_audit_window_minutes"]),
            max_audit_minutes=int(self.config["news_reaction_filter"]["max_audit_window_minutes"]),
        )
        self.s1 = S1MicroFlowSpecialist()
        self.s2 = S2StructureRegimeSpecialist()
        self.s3 = S3DerivativesSpecialist()
        self.s4 = S4OnChainFlowSpecialist()
        self.s5 = S5MacroCatalystSpecialist()

    def run_specialists(
        self, telemetry: Dict[str, Any], timestamp_myt: Optional[str] = None
    ) -> Dict[str, SpecialistPacket]:
        ts = timestamp_myt or telemetry.get("timestamp_myt") or now_myt_iso()
        packets = [
            self.s1.evaluate(telemetry, timestamp_myt=ts),
            self.s2.evaluate(telemetry, timestamp_myt=ts),
            self.s3.evaluate(telemetry, timestamp_myt=ts),
            self.s4.evaluate(telemetry, timestamp_myt=ts),
            self.s5.evaluate(telemetry, timestamp_myt=ts),
        ]
        return {p.profile_id.value: p for p in packets}

    def _compute_confidence(
        self,
        packets: Dict[str, SpecialistPacket],
        data_completeness_pct: int,
        bias_direction: BiasDirection,
    ) -> int:
        weights = self.config["synthesizer_weights"]
        weighted_sum = 0.0
        for pid, w in weights.items():
            pkt = packets[pid]
            alignment = 1.0
            if bias_direction == BiasDirection.TACTICAL_SELL_BTC_TO_USDT:
                if pkt.directional_bias == DirectionalBias.BULLISH:
                    alignment = 0.45
                elif pkt.directional_bias == DirectionalBias.NEUTRAL:
                    alignment = 0.75
            elif bias_direction == BiasDirection.TACTICAL_BUY_BTC_FROM_USDT:
                if pkt.directional_bias == DirectionalBias.BEARISH:
                    alignment = 0.50
                elif pkt.directional_bias == DirectionalBias.NEUTRAL:
                    alignment = 0.75
            weighted_sum += pkt.signal_strength_0_to_100 * float(w) * alignment

        # Penalize conviction proportionally when Tier-1/Tier-3 feeds are missing.
        completeness_factor = 0.65 + 0.35 * (data_completeness_pct / 100.0)
        return int(max(0, min(100, round(weighted_sum * completeness_factor))))

    def _evaluate_scenarios(
        self, regime: MarketRegime, telemetry: Dict[str, Any], strat: StrategyAssessment
    ) -> List[ScenarioGrade]:
        """Grade the 5 Section 6 Scenario Evaluation Matrix considerations."""
        s2 = telemetry.get("s2_structure_regime") or {}
        rsi = s2.get("rsi_daily")
        rsi_note = f" (Daily RSI={rsi})" if rsi is not None else ""

        if regime == MarketRegime.BEARISH:
            return [
                ScenarioGrade(
                    consideration="Sell tactical BTC into a failed recovery",
                    grade="ATTRACTIVE — PREPARE",
                    reasoning="Aligned with Bearish regime; highest-probability BTC accretion rotation into resistance.",
                ),
                ScenarioGrade(
                    consideration="Buy immediately because RSI is oversold",
                    grade="REJECTED — NOT JUSTIFIED",
                    reasoning=f"Violates Guardrail #4{rsi_note}; oversold oscillators routinely stay oversold in downtrends.",
                ),
                ScenarioGrade(
                    consideration="Buy a confirmed downside exhaustion",
                    grade="WORTH PREPARING (L1/L2)",
                    reasoning="Valid Strategy B setup ONLY after sweep + liquidation cascade + Spot CVD deceleration + reclaim + 4H HL.",
                ),
                ScenarioGrade(
                    consideration="Sell after a confirmed support breakdown",
                    grade="POSSIBLE — DO NOT CHASE",
                    reasoning="Guardrail #5 prohibits chasing vertical breakdowns; require failed retest of broken support.",
                ),
                ScenarioGrade(
                    consideration="Rebuild BTC after structural recovery",
                    grade="WAIT FOR CONFIRMATION",
                    reasoning="Requires reclaiming Daily EMA21 and establishing a confirmed 4H/1D Higher-High sequence with spot volume.",
                ),
            ]

        if regime == MarketRegime.BULLISH:
            return [
                ScenarioGrade(
                    consideration="Accumulate tactical BTC on orderly pullback",
                    grade="ATTRACTIVE — PREPARE",
                    reasoning="Aligned with Bullish regime; stage limit buys near rising EMA21/AVWAP/VAL with firm Spot CVD.",
                ),
                ScenarioGrade(
                    consideration="Sell Core BTC on minor pullback",
                    grade="REJECTED — NOT JUSTIFIED",
                    reasoning="Violates Guardrail #3; Core BTC remains protected during bullish trend.",
                ),
                ScenarioGrade(
                    consideration="Trim tactical BTC into overextended resistance",
                    grade="WORTH PREPARING (L1/L2)",
                    reasoning="Valid Strategy A/B trim only if Spot CVD fades into heavy HTF ask walls.",
                ),
                ScenarioGrade(
                    consideration="Chase vertical breakout with market buy",
                    grade="REJECTED — DO NOT CHASE",
                    reasoning="Violates Guardrail #5; wait for predefined pullback limit zone.",
                ),
                ScenarioGrade(
                    consideration="Hold passive Core BTC allocation",
                    grade="ACTIVE — MAINTAIN",
                    reasoning="Preserve higher BTC weight in Bullish regime (Guardrail #9).",
                ),
            ]

        return [
            ScenarioGrade(
                consideration="Trade mid-range chop near POC",
                grade="REJECTED — STAND DOWN",
                reasoning="Sideways regime throttles trade frequency to zero inside mid-range chop.",
            ),
            ScenarioGrade(
                consideration="Sell tactical BTC at VAH rejection",
                grade="WORTH PREPARING (L1/L2)",
                reasoning="Only after confirmed rejection + Spot CVD deterioration at established range high.",
            ),
            ScenarioGrade(
                consideration="Buy tactical BTC at VAL sweep/reclaim",
                grade="WORTH PREPARING (L1/L2)",
                reasoning="Only after confirmed sweep/reclaim + Spot CVD improvement at established range low.",
            ),
            ScenarioGrade(
                consideration="Buy immediately because RSI is oversold",
                grade="REJECTED — NOT JUSTIFIED",
                reasoning="Violates Guardrail #4; require structural reclaim and spot confirmation.",
            ),
            ScenarioGrade(
                consideration="Preserve dual BTC/USDT balance",
                grade="ACTIVE — MAINTAIN",
                reasoning="Keep balanced BTC/USDT inventory until clean range break occurs.",
            ),
        ]

    def _build_proposed_plan(
        self,
        strat: StrategyAssessment,
        telemetry: Dict[str, Any],
        inventory: PortfolioInventory,
    ) -> tuple[Optional[ProposedLimitPlan], Optional[CandidateTradeRequest]]:
        if strat.bias_direction == BiasDirection.STAND_DOWN:
            return None, None

        s1 = telemetry.get("s1_micro_flow") or {}
        s2 = telemetry.get("s2_structure_regime") or {}
        res_4h = float(s2.get("range_4h_resistance", 61500.0))
        sup_4h = float(s2.get("range_4h_support", 57873.0))
        ema21 = float(s2.get("daily_ema21", 63477.0))
        atr_1d = float(s2.get("atr_1d_usd", 2825.75))
        spot_missing = s1.get("spot_cvd") is None
        spot_state = str((s1.get("spot_cvd") or {}).get("current_state", "MISSING")).upper()

        if strat.bias_direction == BiasDirection.TACTICAL_SELL_BTC_TO_USDT:
            zone = (round(res_4h - 200.0, 2), round(res_4h + 150.0, 2))
            entry = round(res_4h, 2)
            invalidation = round(max(ema21 + 323.0, res_4h + 0.80 * atr_1d), 2)
            # Target buyback comfortably below support / >= 2:1 R:R and beats fees
            stop_dist = invalidation - entry
            target = round(min(sup_4h - 1500.0, entry - 2.1 * stop_dist), 2)

            plan_size = calculate_atr_position_size(
                account_equity_usd=inventory.total_equity_usd,
                entry_price=entry,
                structural_invalidation_price=invalidation,
                risk_pct=float(self.config["risk_management"]["default_risk_per_trade_pct"]),
                target_price=target,
                min_rr_ratio=float(self.config["risk_management"]["min_reward_to_risk_ratio"]),
            )
            qty = min(plan_size.position_size_btc, inventory.tactical_btc * 0.50)
            req = CandidateTradeRequest(
                action="SELL_TACTICAL_BTC_LIMIT",
                order_type="LIMIT",
                quantity_btc=max(0.0, round(qty, 6)),
                entry_price=entry,
                target_price=target,
                invalidation_price=invalidation,
                alert_level=strat.suggested_alert_level,
                active_strategy=strat.active_strategy,
                market_regime=self.s2.classify_regime(s2),
                missing_confirmations=list(strat.required_confirmations),
                touches_core_btc=False,
                spot_cvd_supports_direction=spot_state in ("DETERIORATING", "SELLING_DOMINANT"),
                spot_orderflow_missing=spot_missing,
                atr_1d_usd=atr_1d,
            )
            plan = ProposedLimitPlan(
                action="SELL_TACTICAL_BTC_LIMIT",
                core_btc_protected=True,
                zone_usd=zone,
                invalidation_usd=invalidation,
                min_rr_check_passed=plan_size.min_rr_passed,
            )
            return plan, req

        # TACTICAL_BUY_BTC_FROM_USDT
        zone = (round(sup_4h - 150.0, 2), round(sup_4h + 250.0, 2))
        entry = round(sup_4h, 2)
        invalidation = round(sup_4h - 0.60 * atr_1d, 2)
        stop_dist = entry - invalidation
        target = round(max(res_4h, entry + 2.1 * stop_dist), 2)

        plan_size = calculate_atr_position_size(
            account_equity_usd=inventory.total_equity_usd,
            entry_price=entry,
            structural_invalidation_price=invalidation,
            risk_pct=float(self.config["risk_management"]["default_risk_per_trade_pct"]),
            target_price=target,
            min_rr_ratio=float(self.config["risk_management"]["min_reward_to_risk_ratio"]),
        )
        max_usdt_cap = inventory.usdt_reserve * strat.max_usdt_deployment_cap_pct
        max_btc_by_cap = (max_usdt_cap / entry) if entry > 0 else 0.0
        qty = min(plan_size.position_size_btc, max_btc_by_cap)
        req = CandidateTradeRequest(
            action="BUY_TACTICAL_BTC_LIMIT",
            order_type="LIMIT",
            quantity_btc=max(0.0, round(qty, 6)),
            entry_price=entry,
            target_price=target,
            invalidation_price=invalidation,
            alert_level=strat.suggested_alert_level,
            active_strategy=strat.active_strategy,
            market_regime=self.s2.classify_regime(s2),
            missing_confirmations=list(strat.required_confirmations),
            touches_core_btc=False,
            spot_cvd_supports_direction=spot_state in ("SELLING_DECELERATING", "ABSORBING", "IMPROVING", "BUYING_DOMINANT"),
            spot_orderflow_missing=spot_missing,
            atr_1d_usd=atr_1d,
        )
        plan = ProposedLimitPlan(
            action="BUY_TACTICAL_BTC_LIMIT",
            core_btc_protected=True,
            zone_usd=zone,
            invalidation_usd=invalidation,
            min_rr_check_passed=plan_size.min_rr_passed,
        )
        return plan, req

    def synthesize(
        self,
        telemetry: Dict[str, Any],
        inventory: Optional[PortfolioInventory] = None,
        timestamp_myt: Optional[str] = None,
    ) -> SynthesisBundle:
        ts = timestamp_myt or telemetry.get("timestamp_myt") or now_myt_iso()
        s2_raw = telemetry.get("s2_structure_regime") or {}
        spot_price = float(s2_raw.get("spot_price", 60500.0))

        inv = inventory or PortfolioInventory(
            core_btc=0.10,
            tactical_btc=0.05,
            usdt_reserve=9000.0,
            spot_price_usd=spot_price,
        )

        # 1. Run all 5 specialist profiles independently
        packets = self.run_specialists(telemetry, timestamp_myt=ts)

        # 2. Compute priority-weighted data completeness across the 12 Master Priority feeds
        all_missing: Set[str] = set()
        for pkt in packets.values():
            all_missing.update(pkt.missing_metrics)
        all_12_ids = {f["metric_id"] for f in self.registry.priority_matrix["feeds"]}
        available_metrics = all_12_ids - all_missing
        data_completeness_pct, ordered_missing = self.registry.compute_completeness(available_metrics)
        missing_labels = [self.METRIC_LABELS.get(m, m) for m in ordered_missing]

        # 3. Classify Regime (S2 authority) & evaluate News-Reaction Filter (S5)
        regime = self.s2.classify_regime(s2_raw)
        news_assessment = self.news_filter.evaluate(telemetry)

        # 4. Evaluate Strategy A vs Strategy B non-competitively
        bearish_cap = float(
            self.config["inventory_policy"]["regime_targets"]["BEARISH"]["strategy_b_buyback_cap_pct_of_usdt"]
        )
        strat = evaluate_strategies(regime=regime, telemetry=telemetry, bearish_buyback_cap_pct=bearish_cap)

        # 5. Build conditional limit plan & audit all 10 Permanent Desk Guardrails
        proposed_plan, candidate_req = self._build_proposed_plan(strat, telemetry, inv)
        spot_orderflow_available = "spot_cvd" not in all_missing

        # Check whether an execution could be permitted right now
        if candidate_req is not None:
            # First audit the conditional plan itself (execute_now=False)
            plan_audit = self.guardrails.audit(candidate_req, inv, execute_now=False)
            # Determine if L3 execution is genuinely allowed right now
            exec_req = CandidateTradeRequest(
                **{
                    **candidate_req.__dict__,
                    "news_audit_window_active": news_assessment.execution_blocked,
                    "spot_orderflow_missing": not spot_orderflow_available,
                }
            )
            exec_audit = self.guardrails.audit(exec_req, inv, execute_now=True)
        else:
            plan_audit = GuardrailAudit(all_10_rules_passed=True, veto_reason=None, rule_results={})
            exec_audit = plan_audit

        # 6. Resolve strict L0 -> L1 -> L2 -> L3 Alert Level
        final_alert = AlertStateMachine.resolve_level(
            has_watchlist_context=strat.has_watchlist_context,
            trigger_event_initiated=strat.trigger_event_initiated,
            all_confirmations_closed=strat.all_confirmations_closed,
            guardrails_passed=exec_audit.all_10_rules_passed,
            news_blocked=news_assessment.execution_blocked,
            spot_orderflow_available=spot_orderflow_available,
        )

        # Consolidate required confirmations for L3
        req_confs: List[str] = list(strat.required_confirmations)
        if news_assessment.execution_blocked:
            req_confs.append(f"News-Reaction Audit: {news_assessment.reason}")
        if not spot_orderflow_available and final_alert != AlertLevel.L0_STAND_DOWN:
            req_confs.append("Restore Tier-1 Spot CVD / Spot Order Flow telemetry before L3 execution")

        # Audit shown in S6 output reflects plan compliance when waiting (L0/L1/L2) or execution compliance at L3
        active_audit = exec_audit if final_alert == AlertLevel.L3_EXECUTION_READY else plan_audit

        # 7. Confidence score & Dashboard summaries
        confidence = self._compute_confidence(packets, data_completeness_pct, strat.bias_direction)

        res_4h = float(s2_raw.get("range_4h_resistance", 0.0))
        if final_alert == AlertLevel.L3_EXECUTION_READY and strat.bias_direction == BiasDirection.TACTICAL_SELL_BTC_TO_USDT:
            short_status = f"EXECUTION READY — Stage tactical BTC -> USDT limit sells near ${res_4h:,.0f}"
            buyback_status = "AWAITING CONFIRMATION — Monitor post-sale discount & exhaustion"
            decision = "EXECUTE STAGED TACTICAL BTC LIMIT SELLS. PROTECT CORE BTC."
        elif final_alert == AlertLevel.L3_EXECUTION_READY and strat.bias_direction == BiasDirection.TACTICAL_BUY_BTC_FROM_USDT:
            short_status = "STANDBY — Downside exhaustion buyback active"
            buyback_status = "EXECUTION READY — Stage tactical BTC/USDT limit buyback ladder"
            decision = "EXECUTE STAGED TACTICAL BTC LIMIT BUYS. RESPECT REGIME CAP."
        elif strat.bias_direction == BiasDirection.TACTICAL_SELL_BTC_TO_USDT:
            short_status = (
                f"WATCHLIST ({final_alert.value}) — Approaching ${res_4h:,.0f} resistance; awaiting rejection & Spot CVD confirmation"
            )
            buyback_status = "AWAITING CONFIRMATION — Requires downside sweep, reclaim, 4H HL & Spot CVD accumulation"
            decision = self.config["default_posture"]
        elif strat.bias_direction == BiasDirection.TACTICAL_BUY_BTC_FROM_USDT:
            short_status = "AWAITING CONFIRMATION — Watching overhead resistance on bounce"
            buyback_status = f"DEVELOPING ({final_alert.value}) — Downside exhaustion building; awaiting remaining gates"
            decision = self.config["default_posture"]
        else:
            short_status = "AWAITING CONFIRMATION — No failed-recovery trigger at resistance yet"
            buyback_status = "AWAITING CONFIRMATION — No downside exhaustion / reclaim yet"
            decision = self.config["default_posture"]

        output = SynthesizerOutput(
            timestamp_myt=ts,
            market_regime=regime,
            alert_level=final_alert,
            active_strategy=strat.active_strategy,
            bias_direction=strat.bias_direction,
            confidence_score=confidence,
            data_completeness_pct=data_completeness_pct,
            dashboard_summary=DashboardSummary(
                short_rotation_status=short_status,
                buyback_status=buyback_status,
                execution_decision=decision,
            ),
            required_confirmations_for_L3=req_confs,
            proposed_limit_plan_if_confirmed=proposed_plan,
            guardrail_audit=active_audit,
        )

        ref_levels = {
            "range_4h_support": s2_raw.get("range_4h_support"),
            "range_4h_resistance": s2_raw.get("range_4h_resistance"),
            "daily_ema21": s2_raw.get("daily_ema21"),
            "major_daily_ma_zone": s2_raw.get("major_daily_ma_zone"),
            "atr_1d_usd": s2_raw.get("atr_1d_usd"),
            "spot_price": s2_raw.get("spot_price"),
        }

        return SynthesisBundle(
            output=output,
            specialist_packets=packets,
            missing_metrics=ordered_missing,
            missing_evidence_labels=missing_labels,
            critical_reference_levels=ref_levels,
            scenario_evaluations=self._evaluate_scenarios(regime, telemetry, strat),
            news_assessment=news_assessment,
            strategy_assessment=strat,
        )
