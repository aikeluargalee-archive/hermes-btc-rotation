"""Unit tests for Adapters graceful fallback, OI-in-BTC rule, Firewall, and Section 8 JSON schemas."""

from __future__ import annotations

import unittest

from hermes.adapters import AdapterRegistry
from hermes.config_loader import FIXTURES_DIR, SCHEMAS_DIR, load_json
from hermes.engine.synthesizer import HermesDeskSynthesizer
from hermes.models import (
    DataFreshness,
    EstimatedLiquidationCluster,
    LiquidationSide,
)
from hermes.specialists import S3DerivativesSpecialist


class TestAdaptersAndSchemas(unittest.TestCase):
    def test_adapters_gracefully_degrade_when_paid_keys_absent(self) -> None:
        reg = AdapterRegistry(env={})
        results = reg.poll_all(live=False)
        self.assertGreater(len(results), 0)
        for mid, res in results.items():
            self.assertEqual(res.freshness, DataFreshness.MISSING_FEEDS, msg=f"{mid} should degrade gracefully")
            self.assertFalse(res.is_available)
        pct, missing = reg.compute_completeness(set())
        self.assertEqual(pct, 0)
        self.assertEqual(len(missing), 12)

    def test_s3_enforces_oi_in_btc_coin_terms(self) -> None:
        s3 = S3DerivativesSpecialist()
        # USD-only OI without unit == "BTC_COINS" must be flagged as missing!
        pkt = s3.evaluate(
            {
                "s3_derivatives": {
                    "aggregate_oi_btc": {"oi_usd": 32_000_000_000, "unit": "USD"},
                    "options_skew_iv_term": {"skew_25d_7d": -4.0},
                }
            }
        )
        self.assertIn("aggregate_oi_btc", pkt.missing_metrics)
        self.assertEqual(pkt.data_freshness_status, DataFreshness.MISSING_FEEDS)

    def test_liquidation_cluster_firewall_enforces_estimate_only(self) -> None:
        with self.assertRaises(ValueError):
            EstimatedLiquidationCluster(
                side=LiquidationSide.SHORT_LIQ,
                price_zone=(61900.0, 62400.0),
                confidence="GUARANTEED_RESISTANCE",
            )

    def test_section8_json_key_parity_with_schemas(self) -> None:
        spec_schema = load_json(SCHEMAS_DIR / "specialist_packet.schema.json")
        synth_schema = load_json(SCHEMAS_DIR / "synthesizer_output.schema.json")

        fixture = load_json(FIXTURES_DIR / "dec2_calibration_snapshot.json")
        bundle = HermesDeskSynthesizer().synthesize(fixture)

        for pid, pkt in bundle.specialist_packets.items():
            d = pkt.to_dict()
            self.assertEqual(set(d.keys()), set(spec_schema["required"]), msg=f"Key mismatch in {pid}")

        s6_dict = bundle.output.to_dict()
        self.assertEqual(set(s6_dict.keys()), set(synth_schema["required"]))
        self.assertEqual(
            set(s6_dict["dashboard_summary"].keys()),
            set(synth_schema["properties"]["dashboard_summary"]["required"]),
        )
        self.assertEqual(
            set(s6_dict["guardrail_audit"].keys()),
            set(synth_schema["properties"]["guardrail_audit"]["required"]),
        )


if __name__ == "__main__":
    unittest.main()
