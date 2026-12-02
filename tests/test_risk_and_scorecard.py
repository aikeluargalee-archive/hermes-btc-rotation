"""Unit tests for Fee-Adjusted Rotation Math, ATR Position Sizing, and Rotation Scorecard."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from hermes.engine.risk_sizing import (
    calculate_atr_position_size,
    calculate_fee_breakeven_buy_price,
    simulate_rotation_accretion,
)
from hermes.scorecard import SCORECARD_COLUMNS, RotationScorecard


class TestRiskSizingAndScorecard(unittest.TestCase):
    def test_exact_part_a_rotation_fee_math(self) -> None:
        sim = simulate_rotation_accretion(
            btc_sold=0.10,
            sell_price=65000.0,
            buy_price=60000.0,
            sell_fee_rate=0.001,
            buy_fee_rate=0.001,
        )
        self.assertAlmostEqual(sim.usdt_gross, 6500.00, places=2)
        self.assertAlmostEqual(sim.btc_bought_gross, 0.108333, places=6)
        self.assertAlmostEqual(sim.btc_gain_gross, 0.008333, places=6)
        self.assertAlmostEqual(sim.pct_gain_gross, 8.33, places=2)

        self.assertAlmostEqual(sim.usdt_net, 6493.50, places=2)
        self.assertAlmostEqual(sim.btc_bought_net, 0.108117, places=6)
        self.assertAlmostEqual(sim.btc_gain_net, 0.008117, places=6)
        self.assertAlmostEqual(sim.pct_gain_net, 8.12, places=2)
        self.assertTrue(sim.beats_hodl)

        # Breakeven drop check: (1 - 0.001)^2 = 0.998001 -> 0.1999% drop
        be = calculate_fee_breakeven_buy_price(65000.0, 0.001, 0.001)
        drop_pct = (1.0 - (be / 65000.0)) * 100.0
        self.assertAlmostEqual(drop_pct, 0.1999, places=4)

    def test_atr_position_sizing_and_rr(self) -> None:
        # Reference $10k account @ 0.5% risk = $50 max planned loss
        plan = calculate_atr_position_size(
            account_equity_usd=10000.0,
            entry_price=61500.0,
            structural_invalidation_price=63500.0,
            risk_pct=0.005,
            atr_1d_usd=2825.75,
            atr_buffer_fraction=0.25,
            target_price=55000.0,
        )
        self.assertAlmostEqual(plan.max_planned_loss_usd, 50.00, places=2)
        # Buffered invalidation = 63500 + 0.25 * 2825.75 = 64206.44
        self.assertAlmostEqual(plan.atr_buffered_invalidation_price, 64206.44, places=2)
        self.assertTrue(plan.min_rr_passed)
        self.assertGreaterEqual(plan.reward_to_risk or 0.0, 2.0)

    def test_rotation_scorecard_persistence_and_hodl_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "rotation_scorecard.json"
            sc = RotationScorecard(ledger, initial_hodl_btc_baseline=1.0)
            r1 = sc.record_completed_rotation(
                btc_sold=0.10,
                avg_sell_price=65000.0,
                avg_buy_price=60000.0,
                strategy_tag="STRAT_A_TREND",
                regime_at_entry="BEARISH",
                sell_fee_rate=0.001,
                buy_fee_rate=0.001,
                sell_fee_type="MAKER",
                buy_fee_type="MAKER",
                fill_quality_note="Clean limit fill at resistance and support sweep",
            )
            sc.save()

            self.assertEqual(r1.rotation_id, "ROT-2026-001")
            self.assertAlmostEqual(r1.net_btc_delta or 0.0, 0.008117, places=6)
            self.assertAlmostEqual(r1.btc_accretion_pct or 0.0, 8.12, places=2)
            self.assertAlmostEqual(r1.vs_hodl_btc_benchmark or 0.0, 1.008117, places=6)

            # Verify JSON reload & CSV schema columns
            sc2 = RotationScorecard(ledger)
            self.assertEqual(len(sc2.records), 1)
            self.assertAlmostEqual(sc2.summary()["current_portfolio_btc"], 1.008117, places=6)

            csv_path = ledger.with_suffix(".csv")
            self.assertTrue(csv_path.exists())
            with csv_path.open("r", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(reader.fieldnames, SCORECARD_COLUMNS)
                rows = list(reader)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["rotation_id"], "ROT-2026-001")


if __name__ == "__main__":
    unittest.main()
