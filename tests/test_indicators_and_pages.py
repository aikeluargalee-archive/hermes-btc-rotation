"""Unit tests for quantitative indicators, GitHub Pages builder, and quiet-by-default notifier."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hermes.config_loader import FIXTURES_DIR, load_json
from hermes.engine.synthesizer import HermesDeskSynthesizer
from hermes.indicators import (
    atr,
    compute_anchored_vwap,
    compute_cvd_from_klines,
    compute_volume_profile,
    detect_4h_structure,
    ema,
    extract_visible_orderbook_zones,
    sma,
    wilder_rsi,
)
from hermes.notifier import format_alert_message, notify_if_changed
from hermes.pages_builder import build_github_pages_site


class TestIndicatorsAndPagesPipeline(unittest.TestCase):
    def _synthetic_candles(self, n: int = 50) -> list[dict]:
        candles = []
        price = 62000.0
        for i in range(n):
            o = price
            # Gentle downtrend then bounce toward resistance
            step = -120.0 if i < n - 6 else 180.0
            c = o + step
            h = max(o, c) + 250.0
            l = min(o, c) - 220.0
            vol = 1000.0 + (i % 5) * 100.0
            # Negative taker delta on recent bounce
            taker_buy = vol * (0.38 if i >= n - 4 else 0.50)
            candles.append(
                {"open": o, "high": h, "low": l, "close": c, "volume_btc": vol, "taker_buy_btc": taker_buy}
            )
            price = c
        return candles

    def test_quantitative_indicators_and_cvd(self) -> None:
        candles = self._synthetic_candles(50)
        closes = [c["close"] for c in candles]
        self.assertIsNotNone(sma(closes, 20))
        self.assertIsNotNone(ema(closes, 21))
        rsi_val = wilder_rsi(closes, 14)
        self.assertIsNotNone(rsi_val)
        self.assertTrue(0.0 <= (rsi_val or 0.0) <= 100.0)
        atr_val = atr(candles, 14)
        self.assertGreater(atr_val or 0.0, 0.0)

        vp = compute_volume_profile(candles)
        self.assertIsNotNone(vp)
        self.assertLessEqual(vp["val"], vp["poc"])
        self.assertLessEqual(vp["poc"], vp["vah"])

        avwap = compute_anchored_vwap(candles)
        self.assertIsNotNone(avwap)

        cvd = compute_cvd_from_klines(candles)
        self.assertIsNotNone(cvd)
        self.assertEqual(cvd["current_state"], "DETERIORATING")
        self.assertTrue(cvd["sustained_breakdown_confirmed"])

        struct = detect_4h_structure(candles)
        self.assertIn("range_4h_support", struct)
        self.assertIn("range_4h_resistance", struct)
        self.assertGreater(struct["range_4h_resistance"], struct["range_4h_support"])

    def test_orderbook_wall_extraction(self) -> None:
        bids = [(59500.0, 12.0), (59400.0, 15.0), (58500.0, 80.0)]
        asks = [(60500.0, 10.0), (61500.0, 140.0), (61600.0, 10.0)]
        ob = extract_visible_orderbook_zones(bids, asks, mid_price=60000.0)
        self.assertGreaterEqual(len(ob["visible_orderbook_zones"]), 1)

    def test_build_github_pages_site_and_history_rollover(self) -> None:
        fixture = load_json(FIXTURES_DIR / "dec2_calibration_snapshot.json")
        bundle = HermesDeskSynthesizer().synthesize(fixture)

        with tempfile.TemporaryDirectory() as tmp:
            docs_dir = Path(tmp) / "docs"
            sc_path = Path(tmp) / "scorecard.json"
            res = build_github_pages_site(
                bundle,
                mode="calibration_fixture",
                docs_dir=docs_dir,
                scorecard_path=sc_path,
                raw_telemetry=fixture,
                workflow_url="https://github.com/aikeluargalee-tech/hermes-btc-rotation/actions/workflows/hermes-pages.yml",
            )

            self.assertTrue((docs_dir / ".nojekyll").exists())
            self.assertTrue((docs_dir / "index.html").exists())
            self.assertTrue((docs_dir / "data" / "latest_s6.json").exists())
            self.assertTrue((docs_dir / "data" / "latest_bundle.json").exists())
            self.assertTrue((docs_dir / "data" / "history.json").exists())
            self.assertTrue((docs_dir / "data" / "rotation_scorecard.json").exists())
            self.assertEqual(res["history_count"], 1)

            s6_saved = json.loads((docs_dir / "data" / "latest_s6.json").read_text(encoding="utf-8"))
            self.assertEqual(s6_saved["alert_level"], "L1_WATCHLIST_ALERT")
            self.assertEqual(s6_saved["dashboard_summary"]["execution_decision"], "WAIT. PREPARE. PRESERVE CAPITAL.")

            bundle_saved = json.loads((docs_dir / "data" / "latest_bundle.json").read_text(encoding="utf-8"))
            self.assertIn("s2_structure_regime", bundle_saved["raw_metrics"])
            self.assertIn("hermes-pages.yml", bundle_saved["workflow_url"])

            html_text = (docs_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("HERMES-BTC-ROTATION PROTOCOL (v1.0)", html_text)
            self.assertIn("WAIT. PREPARE. PRESERVE CAPITAL.", html_text)
            self.assertIn("Copy Gemini Packet", html_text)
            self.assertIn("Run Workflow", html_text)
            self.assertIn("setInterval(fetchFreshData", html_text)

    def test_notifier_is_quiet_when_alert_level_unchanged(self) -> None:
        fixture = load_json(FIXTURES_DIR / "dec2_calibration_snapshot.json")
        bundle = HermesDeskSynthesizer().synthesize(fixture)
        res = notify_if_changed(bundle, previous_alert_level="L1_WATCHLIST_ALERT", force=False)
        self.assertFalse(res["notified"])

        msg = format_alert_message(bundle, previous_alert_level="L0_STAND_DOWN", pages_url="https://example.github.io/hermes/")
        self.assertIn("L0_STAND_DOWN -> L1_WATCHLIST_ALERT", msg)
        self.assertIn("https://example.github.io/hermes/", msg)


if __name__ == "__main__":
    unittest.main()
