"""S2: Trend, Volatility & Market Structure Specialist."""

from __future__ import annotations

from typing import Any, Dict, List

from hermes.models import (
    ConfirmationStatus,
    DataFreshness,
    DirectionalBias,
    MarketRegime,
    ProfileId,
    SeparatedLiquidityContext,
    Significance,
    SpecialistPacket,
    StateChange,
)
from hermes.specialists.base import BaseSpecialist


class S2StructureRegimeSpecialist(BaseSpecialist):
    profile_id = ProfileId.S2_STRUCTURE_REGIME
    assigned_metrics = ("anchored_vwap",)

    def classify_regime(self, s2: Dict[str, Any]) -> MarketRegime:
        explicit = s2.get("regime_override")
        if explicit in ("BEARISH", "BULLISH", "SIDEWAYS"):
            return MarketRegime(explicit)
        price = float(s2.get("spot_price", 0.0))
        ema21 = float(s2.get("daily_ema21", price))
        sma50 = float(s2.get("daily_sma50", ema21))
        sma200 = float(s2.get("daily_sma200", sma50))
        structure = str(s2.get("structure_4h", "MIXED")).upper()

        if price < ema21 and price < sma200 and structure in ("LH_LL", "BEARISH", "RANGE_IN_DOWNTREND"):
            return MarketRegime.BEARISH
        if price > ema21 and price > sma50 and structure in ("HH_HL", "BULLISH"):
            return MarketRegime.BULLISH
        if price < ema21 and price < sma200:
            return MarketRegime.BEARISH
        return MarketRegime.SIDEWAYS

    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        s2 = telemetry.get("s2_structure_regime") or {}
        missing: List[str] = []
        if s2.get("anchored_vwap") is None:
            missing.append("anchored_vwap")

        regime = self.classify_regime(s2)
        price = float(s2.get("spot_price", 0.0))
        res_4h = float(s2.get("range_4h_resistance", 0.0))
        sup_4h = float(s2.get("range_4h_support", 0.0))
        ema21 = float(s2.get("daily_ema21", 0.0))
        atr_1d = float(s2.get("atr_1d_usd", 0.0))

        state_changes: List[StateChange] = []
        missing_confirmations: List[str] = []
        ready = False

        if regime == MarketRegime.BEARISH:
            bias = DirectionalBias.BEARISH
            strength = 74
        elif regime == MarketRegime.BULLISH:
            bias = DirectionalBias.BULLISH
            strength = 74
        else:
            bias = DirectionalBias.NEUTRAL
            strength = 45

        # Detect approaching 4H resistance / failed recovery setup
        if res_4h > 0 and price >= res_4h * 0.985 and price <= res_4h * 1.015:
            state_changes.append(
                StateChange(
                    metric="price_vs_4h_resistance",
                    previous_state="MID_RANGE",
                    current_state="APPROACHING_RESISTANCE",
                    significance=Significance.HIGH,
                    note=f"Spot ${price:,.0f} testing 4H resistance ${res_4h:,.0f} beneath Daily EMA21 (${ema21:,.0f}).",
                )
            )
            if s2.get("resistance_rejection_confirmed", False) or s2.get("lower_high_confirmed_4h", False):
                ready = True
                strength = 84
            else:
                missing_confirmations.append(f"4H candle rejection / Lower High at ${res_4h:,.0f} resistance")

        # Detect support sweep + reclaim + 4H Higher Low (Strategy B buyback structure)
        if s2.get("swept_4h_support", False):
            reclaimed = bool(s2.get("reclaimed_4h_support", False))
            hl_4h = bool(s2.get("higher_low_confirmed_4h", False))
            bias = DirectionalBias.EXHAUSTION_REVERSAL
            state_changes.append(
                StateChange(
                    metric="structure_4h_sweep_reclaim",
                    previous_state="TESTING_SUPPORT",
                    current_state="RECLAIMED_SUPPORT" if reclaimed else "SWEPT_SUPPORT",
                    significance=Significance.HIGH,
                    note=f"Price swept 4H support ${sup_4h:,.0f}; reclaimed={reclaimed}, 4H_HL={hl_4h}.",
                )
            )
            if reclaimed and hl_4h:
                ready = True
                strength = 80
            else:
                if not reclaimed:
                    missing_confirmations.append(f"Reclaim above swept 4H support ${sup_4h:,.0f}")
                if not hl_4h:
                    missing_confirmations.append("Confirmed 4H Higher Low above sweep low")

        # Guardrail #4 note: RSI oversold NEVER sets ready=True
        rsi = s2.get("rsi_daily")
        if rsi is not None and float(rsi) <= 30.0:
            state_changes.append(
                StateChange(
                    metric="rsi_daily_context_only",
                    previous_state="NEUTRAL",
                    current_state="OVERSOLD_CONTEXT_ONLY",
                    significance=Significance.LOW,
                    note=f"Daily RSI={float(rsi):.1f} is oversold — informational only; NEVER a buy trigger (Guardrail #4).",
                )
            )

        if atr_1d > 0 and price > 0:
            atr_pct = (atr_1d / price) * 100.0
            if atr_pct >= 4.0:
                state_changes.append(
                    StateChange(
                        metric="volatility_1d_atr",
                        previous_state="NORMAL",
                        current_state="ELEVATED_ATR",
                        significance=Significance.MEDIUM,
                        note=f"1D ATR is ${atr_1d:,.2f} ({atr_pct:.2f}% of spot); widen invalidation & limit ladder.",
                    )
                )

        freshness = DataFreshness.MISSING_FEEDS if missing else DataFreshness(s2.get("freshness", "LIVE"))
        if missing:
            strength = max(20, strength - 6)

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
                ready_for_execution=ready,
                missing_confirmations=missing_confirmations,
            ),
        )
