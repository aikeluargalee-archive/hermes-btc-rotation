"""S1: Microstructure & Order-Flow Specialist (Core Quad: Spot CVD, Order Book, Liq Map, Vol Profile)."""

from __future__ import annotations

from typing import Any, Dict, List

from hermes.models import (
    ConfirmationStatus,
    DataFreshness,
    DirectionalBias,
    EstimatedLiquidationCluster,
    LiquidationSide,
    LiquidityStrength,
    OrderSide,
    ProfileId,
    SeparatedLiquidityContext,
    Significance,
    SpecialistPacket,
    StateChange,
    VisibleOrderBookZone,
)
from hermes.specialists.base import BaseSpecialist


class S1MicroFlowSpecialist(BaseSpecialist):
    profile_id = ProfileId.S1_MICRO_FLOW
    assigned_metrics = (
        "spot_cvd",
        "orderbook_depth",
        "liquidation_heatmap",
        "historical_volume_profile",
    )

    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        s1 = telemetry.get("s1_micro_flow") or {}
        missing: List[str] = []
        for metric in self.assigned_metrics:
            if s1.get(metric) is None:
                missing.append(metric)

        # Firewall: visible order-book zones and estimated liquidation clusters are parsed separately.
        visible_zones: List[VisibleOrderBookZone] = []
        ob = s1.get("orderbook_depth") or {}
        for z in ob.get("visible_orderbook_zones", []):
            visible_zones.append(
                VisibleOrderBookZone(
                    side=OrderSide(z["side"]),
                    price_zone=(float(z["price_zone"][0]), float(z["price_zone"][1])),
                    strength=LiquidityStrength(z["strength"]),
                )
            )

        liq_clusters: List[EstimatedLiquidationCluster] = []
        lm = s1.get("liquidation_heatmap") or {}
        for c in lm.get("estimated_liquidation_clusters", []):
            # Always force ESTIMATE_ONLY (Guardrail #2 firewall).
            liq_clusters.append(
                EstimatedLiquidationCluster(
                    side=LiquidationSide(c["side"]),
                    price_zone=(float(c["price_zone"][0]), float(c["price_zone"][1])),
                    confidence="ESTIMATE_ONLY",
                )
            )

        state_changes: List[StateChange] = []
        missing_confirmations: List[str] = []
        bias = DirectionalBias.NEUTRAL
        strength = 35
        ready = False

        spot_cvd = s1.get("spot_cvd") or {}
        perp_cvd = s1.get("perp_cvd") or {}
        vp = s1.get("historical_volume_profile") or {}

        spot_prev = str(spot_cvd.get("previous_state", "UNKNOWN"))
        spot_curr = str(spot_cvd.get("current_state", "UNKNOWN"))
        perp_curr = str(perp_cvd.get("current_state", "UNKNOWN"))
        price_change_pct = float(spot_cvd.get("price_change_4h_pct", 0.0))

        # 1. Spot vs Perp Divergence / Deteriorating Spot CVD into resistance
        if spot_curr in ("DETERIORATING", "SELLING_DOMINANT"):
            bias = DirectionalBias.BEARISH
            strength = 72
            if spot_prev != spot_curr:
                note = (
                    f"Spot CVD shifted {spot_prev} -> {spot_curr}"
                    + (
                        f" while price moved {price_change_pct:+.1f}% and Perp CVD is {perp_curr}."
                        if perp_curr != "UNKNOWN"
                        else "."
                    )
                )
                state_changes.append(
                    StateChange(
                        metric="spot_cvd_4h",
                        previous_state=spot_prev,
                        current_state=spot_curr,
                        significance=Significance.HIGH,
                        note=note,
                    )
                )
            if spot_cvd.get("sustained_breakdown_confirmed", False):
                ready = True
                strength = 84
            else:
                missing_confirmations.append("Sustained Spot CVD deterioration / breakdown")

        # 2. Absorption / Downside Exhaustion
        elif spot_curr in ("SELLING_DECELERATING", "ABSORBING", "IMPROVING"):
            cascade_done = bool(lm.get("downside_cascade_completed", False))
            if cascade_done or spot_curr == "ABSORBING":
                bias = DirectionalBias.EXHAUSTION_REVERSAL
                strength = 70 if spot_curr == "SELLING_DECELERATING" else 82
                state_changes.append(
                    StateChange(
                        metric="spot_cvd_absorption",
                        previous_state=spot_prev,
                        current_state=spot_curr,
                        significance=Significance.HIGH,
                        note="Downside selling intensity weakening after liquidation sweep; spot absorption emerging.",
                    )
                )
                if spot_cvd.get("sustained_demand_confirmed", False):
                    ready = True
                else:
                    missing_confirmations.append("Visibly improving Spot CVD demand on reclaim")
            else:
                bias = DirectionalBias.BULLISH
                strength = 68
                ready = bool(spot_cvd.get("sustained_demand_confirmed", False))
                if not ready:
                    missing_confirmations.append("Confirmed spot buyer control on pullback")

        # 3. Resting ask wall state change
        if ob.get("ask_wall_appeared_near_resistance", False):
            state_changes.append(
                StateChange(
                    metric="orderbook_ask_liquidity",
                    previous_state="NORMAL",
                    current_state="HEAVY_ASK_WALL_HOLDING",
                    significance=Significance.HIGH,
                    note="Heavy resting ask liquidity visible near resistance/VAH (separate from liquidation estimates).",
                )
            )
            strength = min(100, strength + 6)

        # 4. Volume Profile context
        if vp.get("failed_acceptance_above_vah", False):
            state_changes.append(
                StateChange(
                    metric="volume_profile_vah",
                    previous_state="TESTING_VAH",
                    current_state="REJECTED_AT_VAH",
                    significance=Significance.MEDIUM,
                    note="Price failed to build volume acceptance above historical VAH.",
                )
            )

        # Missing feed honesty & penalty
        if missing:
            freshness = DataFreshness.MISSING_FEEDS
            ready = False
            if "spot_cvd" in missing:
                missing_confirmations.append("Missing Tier-1 feed: Spot CVD offline")
                strength = min(strength, 35)
            else:
                strength = max(15, strength - 8 * len(missing))
        else:
            freshness = DataFreshness(s1.get("freshness", "LIVE"))

        return SpecialistPacket(
            profile_id=self.profile_id,
            timestamp_myt=self._ts(timestamp_myt),
            data_freshness_status=freshness,
            missing_metrics=missing,
            directional_bias=bias,
            signal_strength_0_to_100=int(max(0, min(100, strength))),
            state_changes_detected=state_changes,
            separated_liquidity_context=SeparatedLiquidityContext(
                visible_orderbook_zones=visible_zones,
                estimated_liquidation_clusters=liq_clusters,
            ),
            confirmation_status=ConfirmationStatus(
                ready_for_execution=ready,
                missing_confirmations=missing_confirmations,
            ),
        )
