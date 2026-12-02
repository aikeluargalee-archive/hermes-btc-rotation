"""S4: On-Chain & Institutional Flow Specialist."""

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


class S4OnChainFlowSpecialist(BaseSpecialist):
    profile_id = ProfileId.S4_ONCHAIN_FLOW
    assigned_metrics = (
        "etf_netflows",
        "exchange_netflows",
        "sopr_sth_sopr",
        "stablecoin_exchange_balances",
    )

    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        s4 = telemetry.get("s4_onchain_flow") or {}
        missing: List[str] = [m for m in self.assigned_metrics if s4.get(m) is None]

        state_changes: List[StateChange] = []
        missing_confirmations: List[str] = []
        bias = DirectionalBias.NEUTRAL
        strength = 40

        etf = s4.get("etf_netflows") or {}
        exch = s4.get("exchange_netflows") or {}
        sopr = s4.get("sopr_sth_sopr") or {}

        # Distribution Warning: ETF outflows + Exchange inflows
        etf_usd_m = etf.get("daily_netflow_usd_m")
        exch_btc = exch.get("netflow_btc")
        if etf_usd_m is not None and float(etf_usd_m) < -50.0:
            bias = DirectionalBias.BEARISH
            strength += 18
            state_changes.append(
                StateChange(
                    metric="etf_netflows",
                    previous_state="FLAT",
                    current_state="NET_OUTFLOWS",
                    significance=Significance.HIGH,
                    note=f"Spot BTC ETF netflows at {float(etf_usd_m):+.1f}M USD indicating institutional distribution.",
                )
            )
        elif etf_usd_m is not None and float(etf_usd_m) > 100.0:
            bias = DirectionalBias.BULLISH
            strength += 18
            state_changes.append(
                StateChange(
                    metric="etf_netflows",
                    previous_state="FLAT",
                    current_state="NET_INFLOWS",
                    significance=Significance.HIGH,
                    note=f"Spot BTC ETF netflows at {float(etf_usd_m):+.1f}M USD absorbing spot supply.",
                )
            )

        if exch_btc is not None and float(exch_btc) > 2500.0:
            bias = DirectionalBias.BEARISH
            strength += 14
            state_changes.append(
                StateChange(
                    metric="exchange_netflows",
                    previous_state="BALANCED",
                    current_state="EXCHANGE_INFLOW_SPIKE",
                    significance=Significance.HIGH,
                    note=f"Net {float(exch_btc):+.0f} BTC moved onto exchanges (elevated sell overhang).",
                )
            )

        # True Capitulation Filter: STH-SOPR sharply < 1.0 + exchange outflows/stabilization
        sth_sopr = sopr.get("sth_sopr")
        if sth_sopr is not None and float(sth_sopr) < 0.97:
            exch_stabilized = exch_btc is not None and float(exch_btc) <= 500.0
            if exch_stabilized:
                bias = DirectionalBias.EXHAUSTION_REVERSAL
                strength = max(strength, 74)
                state_changes.append(
                    StateChange(
                        metric="sth_sopr_capitulation",
                        previous_state="BELOW_1",
                        current_state="CAPITULATION_WITH_OUTFLOW_STABILIZATION",
                        significance=Significance.HIGH,
                        note=f"STH-SOPR={float(sth_sopr):.3f} with stabilized exchange flows -> true capitulation signal.",
                    )
                )

        if missing:
            freshness = DataFreshness.MISSING_FEEDS
            missing_confirmations.append(f"Missing S4 on-chain/flow feeds: {', '.join(missing)}")
            strength = min(strength, max(10, 45 - 8 * len(missing)))
        else:
            freshness = DataFreshness(s4.get("freshness", "LIVE"))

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
                ready_for_execution=False,
                missing_confirmations=missing_confirmations,
            ),
        )
