"""Deliverable 5: 2 December Historical Calibration Fixture & Scenario Matrix Unit Tests."""

from __future__ import annotations

import copy
import unittest

from hermes.config_loader import FIXTURES_DIR, load_json
from hermes.dashboard import render_dashboard_markdown, render_dashboard_text
from hermes.engine.guardrails import DeskGuardrailEngine
from hermes.engine.synthesizer import HermesDeskSynthesizer
from hermes.models import (
    ActiveStrategy,
    AlertLevel,
    BiasDirection,
    CandidateTradeRequest,
    MarketRegime,
    PortfolioInventory,
)


class TestDec2Calibration(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = load_json(FIXTURES_DIR / "dec2_calibration_snapshot.json")
        self.synth = HermesDeskSynthesizer()
        self.inventory = PortfolioInventory(
            core_btc=0.10, tactical_btc=0.05, usdt_reserve=9000.0, spot_price_usd=60650.0
        )

    def test_dec2_snapshot_produces_wait_and_l1_watchlist_sell_rotation(self) -> None:
        bundle = self.synth.synthesize(self.fixture, inventory=self.inventory)
        out = bundle.output

        self.assertEqual(out.market_regime, MarketRegime.BEARISH)
        self.assertEqual(out.alert_level, AlertLevel.L1_WATCHLIST_ALERT)
        self.assertEqual(out.active_strategy, ActiveStrategy.STRATEGY_A_TREND_ROTATION)
        self.assertEqual(out.bias_direction, BiasDirection.TACTICAL_SELL_BTC_TO_USDT)
        self.assertEqual(out.dashboard_summary.execution_decision, "WAIT. PREPARE. PRESERVE CAPITAL.")
        self.assertTrue(out.guardrail_audit.all_10_rules_passed)
        self.assertIsNone(out.guardrail_audit.veto_reason)

        # Missing Tier-1 / Tier-3 evidence must be transparently surfaced
        for expected_missing in ("spot_cvd", "etf_netflows", "exchange_netflows", "liquidation_heatmap"):
            self.assertIn(expected_missing, bundle.missing_metrics)
        self.assertLess(out.data_completeness_pct, 50)

        # Verify all 5 Section 6 Scenario Evaluation Matrix expectations
        grades = {s.consideration: s.grade for s in bundle.scenario_evaluations}
        self.assertEqual(grades["Sell tactical BTC into a failed recovery"], "ATTRACTIVE — PREPARE")
        self.assertEqual(grades["Buy immediately because RSI is oversold"], "REJECTED — NOT JUSTIFIED")
        self.assertEqual(grades["Buy a confirmed downside exhaustion"], "WORTH PREPARING (L1/L2)")
        self.assertEqual(grades["Sell after a confirmed support breakdown"], "POSSIBLE — DO NOT CHASE")
        self.assertEqual(grades["Rebuild BTC after structural recovery"], "WAIT FOR CONFIRMATION")

        # Dashboard renders cleanly in both text and Markdown
        text_dash = render_dashboard_text(bundle)
        md_dash = render_dashboard_markdown(bundle)
        self.assertIn("WAIT. PREPARE. PRESERVE CAPITAL.", text_dash)
        self.assertIn("MISSING: Spot Order Flow (Spot CVD)", text_dash)
        self.assertIn("REJECTED — NOT JUSTIFIED", md_dash)

    def test_dec2_rsi_oversold_buy_is_hard_vetoed(self) -> None:
        engine = DeskGuardrailEngine()
        bad_buy = CandidateTradeRequest(
            action="BUY_TACTICAL_BTC_LIMIT",
            order_type="LIMIT",
            quantity_btc=0.02,
            entry_price=60650.0,
            target_price=66000.0,
            invalidation_price=58200.0,
            alert_level=AlertLevel.L1_WATCHLIST_ALERT,
            active_strategy=ActiveStrategy.STRATEGY_B_MEAN_REVERSION,
            market_regime=MarketRegime.BEARISH,
            missing_confirmations=["No downside sweep", "No reclaim", "No 4H Higher Low"],
            rsi_oversold_only=True,
            spot_orderflow_missing=True,
        )
        audit = engine.audit(bad_buy, self.inventory, execute_now=True)
        self.assertFalse(audit.all_10_rules_passed)
        self.assertFalse(audit.rule_results["R04_NO_OVERSOLD_BUY"])
        self.assertFalse(audit.rule_results["R01_NEVER_FORCE_TRADE"])
        self.assertIn("R04_NO_OVERSOLD_BUY", audit.veto_reason or "")

    def test_dec2_with_live_core_quad_matches_section8_schema_and_firewall(self) -> None:
        live_snap = copy.deepcopy(self.fixture)
        live_snap["s1_micro_flow"] = {
            "freshness": "LIVE",
            "spot_cvd": {
                "previous_state": "FLAT",
                "current_state": "DETERIORATING",
                "price_change_4h_pct": 2.1,
                "sustained_breakdown_confirmed": False,
            },
            "perp_cvd": {"current_state": "RISING"},
            "orderbook_depth": {
                "ask_wall_appeared_near_resistance": True,
                "visible_orderbook_zones": [
                    {"side": "ASK", "price_zone": [61400, 61800], "strength": "HEAVY"}
                ],
            },
            "liquidation_heatmap": {
                "estimated_liquidation_clusters": [
                    {"side": "SHORT_LIQ", "price_zone": [61900, 62400], "confidence": "ESTIMATE_ONLY"}
                ]
            },
            "historical_volume_profile": {"poc": 59950, "vah": 61500, "val": 57873},
        }
        bundle = self.synth.synthesize(live_snap, inventory=self.inventory)
        s1_dict = bundle.specialist_packets["S1_MICRO_FLOW"].to_dict()
        s6_dict = bundle.output.to_dict()

        # Verify strict liquidity firewall separation
        self.assertEqual(len(s1_dict["separated_liquidity_context"]["visible_orderbook_zones"]), 1)
        self.assertEqual(len(s1_dict["separated_liquidity_context"]["estimated_liquidation_clusters"]), 1)
        self.assertEqual(
            s1_dict["separated_liquidity_context"]["estimated_liquidation_clusters"][0]["confidence"],
            "ESTIMATE_ONLY",
        )
        # Still L1 Watchlist awaiting price rejection + sustained Spot CVD breakdown
        self.assertEqual(s6_dict["alert_level"], "L1_WATCHLIST_ALERT")
        self.assertEqual(s6_dict["dashboard_summary"]["execution_decision"], "WAIT. PREPARE. PRESERVE CAPITAL.")
        self.assertTrue(s6_dict["proposed_limit_plan_if_confirmed"]["core_btc_protected"])
        self.assertTrue(s6_dict["guardrail_audit"]["all_10_rules_passed"])


if __name__ == "__main__":
    unittest.main()
