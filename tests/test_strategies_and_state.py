"""Unit tests for L0-L3 State Machine, Strategy A/B rules, Anti-Collision, and News-Reaction Filter."""

from __future__ import annotations

import unittest

from hermes.engine.news_filter import NewsReactionFilter
from hermes.engine.state_machine import AlertStateMachine
from hermes.engine.strategies import evaluate_strategies
from hermes.engine.synthesizer import HermesDeskSynthesizer
from hermes.models import ActiveStrategy, AlertLevel, BiasDirection, MarketRegime


class TestStrategiesStateAndNews(unittest.TestCase):
    def test_state_machine_blocks_l0_to_l3_jump(self) -> None:
        sm = AlertStateMachine(AlertLevel.L0_STAND_DOWN)
        with self.assertRaises(ValueError):
            sm.transition(AlertLevel.L3_EXECUTION_READY)
        sm.transition(AlertLevel.L1_WATCHLIST_ALERT)
        sm.transition(AlertLevel.L2_DEVELOPING_OPPORTUNITY)
        self.assertEqual(sm.transition(AlertLevel.L3_EXECUTION_READY), AlertLevel.L3_EXECUTION_READY)

    def test_strategy_b_6_gate_buyback_anti_collision_in_bearish_regime(self) -> None:
        # Only 4 of 6 gates closed -> L2_DEVELOPING_OPPORTUNITY + anti-collision cap
        telemetry = {
            "s1_micro_flow": {
                "spot_cvd": {"current_state": "SELLING_DECELERATING"},
                "liquidation_heatmap": {"downside_cascade_completed": True},
            },
            "s2_structure_regime": {
                "spot_price": 58100.0,
                "range_4h_support": 57873.0,
                "range_4h_resistance": 61500.0,
                "downside_shock_move": True,
                "selling_volume_climax": True,
                "swept_4h_support": True,
                "reclaimed_4h_support": False,
                "higher_low_confirmed_4h": False,
            },
        }
        res = evaluate_strategies(MarketRegime.BEARISH, telemetry, bearish_buyback_cap_pct=0.30)
        self.assertEqual(res.active_strategy, ActiveStrategy.STRATEGY_B_MEAN_REVERSION)
        self.assertEqual(res.bias_direction, BiasDirection.TACTICAL_BUY_BTC_FROM_USDT)
        self.assertEqual(res.suggested_alert_level, AlertLevel.L2_DEVELOPING_OPPORTUNITY)
        self.assertTrue(res.anti_collision_cap_applied)
        self.assertAlmostEqual(res.max_usdt_deployment_cap_pct, 0.30)
        self.assertEqual(len(res.required_confirmations), 2)

        # Close remaining 2 gates (reclaim + 4H Higher Low) -> L3 ready
        telemetry["s2_structure_regime"]["reclaimed_4h_support"] = True
        telemetry["s2_structure_regime"]["higher_low_confirmed_4h"] = True
        res_l3 = evaluate_strategies(MarketRegime.BEARISH, telemetry, bearish_buyback_cap_pct=0.30)
        self.assertEqual(res_l3.suggested_alert_level, AlertLevel.L3_EXECUTION_READY)
        self.assertTrue(res_l3.all_confirmations_closed)

    def test_sideways_mid_range_chop_forces_stand_down(self) -> None:
        telemetry = {
            "s1_micro_flow": {"spot_cvd": {"current_state": "FLAT"}},
            "s2_structure_regime": {
                "spot_price": 59700.0,
                "range_4h_support": 57873.0,
                "range_4h_resistance": 61500.0,
            },
        }
        res = evaluate_strategies(MarketRegime.SIDEWAYS, telemetry)
        self.assertEqual(res.suggested_alert_level, AlertLevel.L0_STAND_DOWN)
        self.assertEqual(res.bias_direction, BiasDirection.STAND_DOWN)

    def test_news_reaction_filter_blocks_knee_jerk_then_detects_priced_in_trap(self) -> None:
        nf = NewsReactionFilter(min_audit_minutes=60, max_audit_minutes=240)

        # 20 minutes after negative geopolitical headline -> MUST block execution
        shock_early = {
            "s5_macro_catalyst": {
                "catalyst_event": {
                    "tier1_shock_active": True,
                    "minutes_since_headline": 20,
                    "headline_sentiment": "NEGATIVE",
                    "headline": "Unexpected macro shock",
                }
            }
        }
        early = nf.evaluate(shock_early)
        self.assertTrue(early.execution_blocked)
        self.assertEqual(early.classification, "AUDIT_WINDOW_ACTIVE")

        # 90 minutes later with Spot CVD absorbing & support reclaimed -> PRICED_IN_TRAP
        shock_absorbed = {
            "s1_micro_flow": {"spot_cvd": {"current_state": "ABSORBING"}},
            "s2_structure_regime": {"reclaimed_4h_support": True},
            "s5_macro_catalyst": {
                "catalyst_event": {
                    "tier1_shock_active": True,
                    "minutes_since_headline": 90,
                    "headline_sentiment": "NEGATIVE",
                    "headline": "Unexpected macro shock",
                }
            },
        }
        post = nf.evaluate(shock_absorbed)
        self.assertFalse(post.execution_blocked)
        self.assertEqual(post.classification, "PRICED_IN_TRAP")

    def test_synthesizer_blocks_l3_during_active_news_window(self) -> None:
        telemetry = {
            "timestamp_myt": "2026-12-02T16:15:00+08:00",
            "s1_micro_flow": {
                "spot_cvd": {
                    "previous_state": "FLAT",
                    "current_state": "DETERIORATING",
                    "sustained_breakdown_confirmed": True,
                },
                "orderbook_depth": {"visible_orderbook_zones": []},
                "liquidation_heatmap": {"estimated_liquidation_clusters": []},
                "historical_volume_profile": {"vah": 61500},
            },
            "s2_structure_regime": {
                "spot_price": 61450.0,
                "range_4h_support": 57873.0,
                "range_4h_resistance": 61500.0,
                "daily_ema21": 63477.0,
                "daily_sma200": 71950.0,
                "atr_1d_usd": 2825.75,
                "structure_4h": "LH_LL",
                "anchored_vwap": 62000.0,
                "approaching_or_testing_resistance": True,
                "active_resistance_test": True,
                "resistance_rejection_confirmed": True,
                "lower_high_confirmed_4h": True,
            },
            "s3_derivatives": {
                "aggregate_oi_btc": {"oi_btc": 540000, "unit": "BTC_COINS", "price_direction": "UP", "oi_btc_direction": "DOWN"},
                "options_skew_iv_term": {"skew_25d_7d": -6.0, "iv_term_inverted": False},
            },
            "s4_onchain_flow": {
                "etf_netflows": {"daily_netflow_usd_m": -120.0},
                "exchange_netflows": {"netflow_btc": 3500.0},
                "sopr_sth_sopr": {"sth_sopr": 0.99},
                "stablecoin_exchange_balances": {"usd_b": 18.2},
            },
            "s5_macro_catalyst": {
                "global_liquidity": {"trend": "CONTRACTING"},
                "catalyst_event": {
                    "tier1_shock_active": True,
                    "minutes_since_headline": 15,
                    "headline_sentiment": "NEGATIVE",
                    "headline": "Breaking exchange FUD",
                },
            },
        }
        bundle = HermesDeskSynthesizer().synthesize(telemetry)
        # Blocked from L3 because 15m < 60m News-Reaction audit window!
        self.assertEqual(bundle.output.alert_level, AlertLevel.L2_DEVELOPING_OPPORTUNITY)
        self.assertEqual(bundle.output.dashboard_summary.execution_decision, "WAIT. PREPARE. PRESERVE CAPITAL.")


if __name__ == "__main__":
    unittest.main()
