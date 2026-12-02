"""S3: Derivatives & Options Positioning Specialist (Strict BTC-coin OI enforcement)."""

from __future__ import annotations

from typing import Any, Dict, List

from hermes.models import (
    ConfirmationStatus,
    DataFreshness,
    DirectionalBias,
    ProfileId,
    SeparatedLiquidityContext,
    Significance,
    SpecialistPacket,
    StateChange,
)
from hermes.specialists.base import BaseSpecialist


class S3DerivativesSpecialist(BaseSpecialist):
    profile_id = ProfileId.S3_DERIVATIVES
    assigned_metrics = ("aggregate_oi_btc", "options_skew_iv_term")

    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        s3 = telemetry.get("s3_derivatives") or {}
        missing: List[str] = []

        # Enforce OI tracked strictly in BTC coins (never accept USD-only OI as complete).
        oi_data = s3.get("aggregate_oi_btc")
        if not isinstance(oi_data, dict) or oi_data.get("oi_btc") is None or oi_data.get("unit") != "BTC_COINS":
            missing.append("aggregate_oi_btc")

        opts = s3.get("options_skew_iv_term")
        if not isinstance(opts, dict) or opts.get("skew_25d_7d") is None:
            missing.append("options_skew_iv_term")

        state_changes: List[StateChange] = []
        missing_confirmations: List[str] = []
        bias = DirectionalBias.NEUTRAL
        strength = 40

        # OI-Price Matrix Diagnosis (BTC coin terms)
        if "aggregate_oi_btc" not in missing:
            price_dir = str(oi_data.get("price_direction", "FLAT")).upper()
            oi_dir = str(oi_data.get("oi_btc_direction", "FLAT")).upper()
            if price_dir == "UP" and oi_dir == "DOWN":
                bias = DirectionalBias.BEARISH
                strength = 66
                state_changes.append(
                    StateChange(
                        metric="oi_price_matrix_btc",
                        previous_state="BALANCED",
                        current_state="SHORT_COVERING_BOUNCE",
                        significance=Significance.HIGH,
                        note="Price up while BTC-denominated OI fell -> short covering bounce; suspect durability without Spot CVD.",
                    )
                )
            elif price_dir == "DOWN" and oi_dir == "DOWN":
                bias = DirectionalBias.EXHAUSTION_REVERSAL
                strength = 65
                state_changes.append(
                    StateChange(
                        metric="oi_price_matrix_btc",
                        previous_state="LEVERAGED_LONGS",
                        current_state="LONG_CAPITULATION_FLUSH",
                        significance=Significance.HIGH,
                        note="Price down with BTC-denominated OI unwinding -> long deleveraging flush (potential exhaustion base).",
                    )
                )
            elif price_dir == "UP" and oi_dir == "UP":
                bias = DirectionalBias.BULLISH
                strength = 62
                state_changes.append(
                    StateChange(
                        metric="oi_price_matrix_btc",
                        previous_state="BALANCED",
                        current_state="NEW_LONGS_ENTERING",
                        significance=Significance.MEDIUM,
                        note="Price up with rising BTC-denominated OI -> new leveraged longs entering; watch funding.",
                    )
                )
            elif price_dir == "DOWN" and oi_dir == "UP":
                bias = DirectionalBias.BEARISH
                strength = 64
                state_changes.append(
                    StateChange(
                        metric="oi_price_matrix_btc",
                        previous_state="BALANCED",
                        current_state="AGGRESSIVE_NEW_SHORTS",
                        significance=Significance.MEDIUM,
                        note="Price down with rising BTC-denominated OI -> aggressive new shorts (squeeze fuel if spot absorbs).",
                    )
                )

        # Options Downside Skew & IV Term Structure
        if "options_skew_iv_term" not in missing:
            skew_7d = float(opts["skew_25d_7d"])
            iv_inverted = bool(opts.get("iv_term_inverted", False))
            if skew_7d <= -5.0 or opts.get("downside_skew_elevated", False):
                if bias == DirectionalBias.NEUTRAL:
                    bias = DirectionalBias.BEARISH
                strength = min(100, strength + 14)
                state_changes.append(
                    StateChange(
                        metric="options_25d_skew",
                        previous_state="NEUTRAL",
                        current_state="DOWNSIDE_SKEW_ELEVATED",
                        significance=Significance.HIGH if iv_inverted else Significance.MEDIUM,
                        note=f"25D 7D skew at {skew_7d:.1f}%; IV term structure inverted={iv_inverted}.",
                    )
                )

        freshness = DataFreshness.MISSING_FEEDS if missing else DataFreshness(s3.get("freshness", "LIVE"))
        if missing:
            strength = max(15, strength - 10 * len(missing))
            missing_confirmations.append(f"Missing S3 derivatives feeds: {', '.join(missing)}")

        return SpecialistPacket(
            profile_id=self.profile_id,
            timestamp_myt=self._ts(timestamp_myt),
            data_freshness_status=freshness,
            missing_metrics=missing,
            directional_bias=bias,
            signal_strength_0_to_100=int(max(0, min(100, strength))),
            state_changes_detected=state_changes,
            separated_liquidity_context=SeparatedLiquidityContext(),
            confirmation_status=ConfirmationStatus(
                ready_for_execution=False,  # S3 is confirming leverage context, never sole trigger
                missing_confirmations=missing_confirmations,
            ),
        )
