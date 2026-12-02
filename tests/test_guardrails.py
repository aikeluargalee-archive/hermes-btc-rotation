"""Unit tests covering all 10 Permanent Desk Guardrails (R01-R10)."""

from __future__ import annotations

import unittest

from hermes.engine.guardrails import DeskGuardrailEngine
from hermes.models import (
    ActiveStrategy,
    AlertLevel,
    CandidateTradeRequest,
    MarketRegime,
    PortfolioInventory,
)


class TestTenPermanentGuardrails(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = DeskGuardrailEngine()
        # Total equity = 0.15 BTC * 60,000 ($9,000) + $11,000 USDT = $20,000
        self.inventory = PortfolioInventory(
            core_btc=0.10,
            tactical_btc=0.05,
            usdt_reserve=11000.0,
            spot_price_usd=60000.0,
        )

    def _valid_l3_sell(self, **overrides) -> CandidateTradeRequest:
        base = dict(
            action="SELL_TACTICAL_BTC_LIMIT",
            order_type="LIMIT",
            quantity_btc=0.03,  # Within tactical_btc=0.05; risk = 0.03 * 2300 = $69 (0.345% of $20k)
            entry_price=61500.0,
            target_price=56000.0,  # Reward = 5500, Risk = 2300 -> R:R = 2.39:1
            invalidation_price=63800.0,
            alert_level=AlertLevel.L3_EXECUTION_READY,
            active_strategy=ActiveStrategy.STRATEGY_A_TREND_ROTATION,
            market_regime=MarketRegime.BEARISH,
            missing_confirmations=[],
            touches_core_btc=False,
            rsi_oversold_only=False,
            relies_solely_on_liq_cluster=False,
            is_chasing_breakdown_or_breakout=False,
            spot_cvd_supports_direction=True,
            spot_orderflow_missing=False,
            news_audit_window_active=False,
        )
        base.update(overrides)
        return CandidateTradeRequest(**base)

    def test_valid_l3_sell_passes_all_10_rules(self) -> None:
        audit = self.engine.audit(self._valid_l3_sell(), self.inventory, execute_now=True)
        self.assertTrue(audit.all_10_rules_passed, msg=audit.veto_reason)
        self.assertEqual(len(audit.rule_results), 10)
        self.assertIsNone(audit.veto_reason)

    def test_r01_never_force_trade(self) -> None:
        audit = self.engine.audit(
            self._valid_l3_sell(alert_level=AlertLevel.L1_WATCHLIST_ALERT), self.inventory, execute_now=True
        )
        self.assertFalse(audit.rule_results["R01_NEVER_FORCE_TRADE"])

    def test_r02_liq_not_guaranteed_sr(self) -> None:
        audit = self.engine.audit(
            self._valid_l3_sell(relies_solely_on_liq_cluster=True), self.inventory, execute_now=True
        )
        self.assertFalse(audit.rule_results["R02_LIQ_NOT_GUARANTEED_SR"])

    def test_r03_protect_core_btc(self) -> None:
        # Attempting to sell 0.15 BTC (100% of inventory, touching Core BTC)
        audit = self.engine.audit(self._valid_l3_sell(quantity_btc=0.15), self.inventory, execute_now=True)
        self.assertFalse(audit.rule_results["R03_PROTECT_CORE_BTC"])

    def test_r04_no_oversold_buy(self) -> None:
        req = self._valid_l3_sell(
            action="BUY_TACTICAL_BTC_LIMIT",
            entry_price=58000.0,
            target_price=63500.0,
            invalidation_price=56000.0,
            rsi_oversold_only=True,
        )
        audit = self.engine.audit(req, self.inventory, execute_now=True)
        self.assertFalse(audit.rule_results["R04_NO_OVERSOLD_BUY"])

    def test_r05_limit_order_preference_blocks_market_and_chasing(self) -> None:
        audit_mkt = self.engine.audit(self._valid_l3_sell(order_type="MARKET"), self.inventory, execute_now=True)
        self.assertFalse(audit_mkt.rule_results["R05_LIMIT_ORDER_PREFERENCE"])

        audit_chase = self.engine.audit(
            self._valid_l3_sell(is_chasing_breakdown_or_breakout=True), self.inventory, execute_now=True
        )
        self.assertFalse(audit_chase.rule_results["R05_LIMIT_ORDER_PREFERENCE"])

        # Crossing spread warns about taker fee without vetoing limit order itself
        audit_cross = self.engine.audit(
            self._valid_l3_sell(crosses_spread_taker=True), self.inventory, execute_now=True
        )
        self.assertTrue(audit_cross.rule_results["R05_LIMIT_ORDER_PREFERENCE"])
        self.assertTrue(any("taker fees" in w for w in audit_cross.warnings))

    def test_r06_require_confirmation_and_news_window(self) -> None:
        audit = self.engine.audit(
            self._valid_l3_sell(missing_confirmations=["4H rejection"], news_audit_window_active=True),
            self.inventory,
            execute_now=True,
        )
        self.assertFalse(audit.rule_results["R06_REQUIRE_CONFIRMATION"])

    def test_r07_dual_inventory_mandate(self) -> None:
        low_usdt_inv = PortfolioInventory(core_btc=0.20, tactical_btc=0.05, usdt_reserve=1000.0, spot_price_usd=60000.0)
        buy_all_usdt = self._valid_l3_sell(
            action="BUY_TACTICAL_BTC_LIMIT",
            quantity_btc=0.015,  # $900 of $1000 USDT -> leaves <5% USDT
            entry_price=60000.0,
            target_price=65000.0,
            invalidation_price=58000.0,
            market_regime=MarketRegime.BULLISH,
        )
        audit = self.engine.audit(buy_all_usdt, low_usdt_inv, execute_now=True)
        self.assertFalse(audit.rule_results["R07_DUAL_INVENTORY_MANDATE"])

    def test_r08_btc_accretion_benchmark_fee_breakeven(self) -> None:
        # Selling at $61,500 and targeting $61,450 fails 0.1% x 2 fee breakeven ($61,377.06)
        audit = self.engine.audit(self._valid_l3_sell(target_price=61450.0), self.inventory, execute_now=True)
        self.assertFalse(audit.rule_results["R08_BTC_ACCRETION_BENCHMARK"])

    def test_r09_regime_adaptive_anti_collision_cap(self) -> None:
        # Strategy B buyback in BEARISH regime deploying >30% of $11,000 USDT ($3,300 cap)
        oversized_buy = self._valid_l3_sell(
            action="BUY_TACTICAL_BTC_LIMIT",
            active_strategy=ActiveStrategy.STRATEGY_B_MEAN_REVERSION,
            market_regime=MarketRegime.BEARISH,
            quantity_btc=0.07,  # $4,060 > 30% of $11,000
            entry_price=58000.0,
            target_price=63000.0,
            invalidation_price=56800.0,
        )
        audit = self.engine.audit(oversized_buy, self.inventory, execute_now=True)
        self.assertFalse(audit.rule_results["R09_REGIME_ADAPTIVE_ALLOCATION"])

    def test_r10_preserve_capital_rr_and_risk_limit(self) -> None:
        # R:R below 2:1
        audit_rr = self.engine.audit(self._valid_l3_sell(target_price=59000.0), self.inventory, execute_now=True)
        self.assertFalse(audit_rr.rule_results["R10_PRESERVE_CAPITAL_AND_RR"])

        # Unbudgeted averaging down
        audit_avg = self.engine.audit(
            self._valid_l3_sell(unbudgeted_average_down=True), self.inventory, execute_now=True
        )
        self.assertFalse(audit_avg.rule_results["R10_PRESERVE_CAPITAL_AND_RR"])


if __name__ == "__main__":
    unittest.main()
