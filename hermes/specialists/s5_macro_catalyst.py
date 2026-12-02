"""S5: Macro, Liquidity & Event-Reaction Specialist (Enforces No-Knee-Jerk News Filter)."""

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


class S5MacroCatalystSpecialist(BaseSpecialist):
    profile_id = ProfileId.S5_MACRO_CATALYST
    assigned_metrics = ("global_liquidity",)

    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        s5 = telemetry.get("s5_macro_catalyst") or {}
        missing: List[str] = []
        if s5.get("global_liquidity") is None:
            missing.append("global_liquidity")

        state_changes: List[StateChange] = []
        missing_confirmations: List[str] = []
        bias = DirectionalBias.NEUTRAL
        strength = 40

        liq = s5.get("global_liquidity") or {}
        liq_trend = str(liq.get("trend", "FLAT")).upper()
        if liq_trend == "CONTRACTING":
            bias = DirectionalBias.BEARISH
            strength = 58
            state_changes.append(
                StateChange(
                    metric="global_liquidity",
                    previous_state="FLAT",
                    current_state="CONTRACTING",
                    significance=Significance.MEDIUM,
                    note="Global liquidity / real yields backdrop represents a macro headwind.",
                )
            )
        elif liq_trend == "EXPANDING":
            bias = DirectionalBias.BULLISH
            strength = 58
            state_changes.append(
                StateChange(
                    metric="global_liquidity",
                    previous_state="FLAT",
                    current_state="EXPANDING",
                    significance=Significance.MEDIUM,
                    note="Global liquidity backdrop expanding; supportive for spot accumulation.",
                )
            )

        # Mandatory News-Reaction Rule: never emit knee-jerk execution triggers on shock headlines.
        catalyst = s5.get("catalyst_event") or {}
        if catalyst.get("tier1_shock_active", False):
            minutes_elapsed = int(catalyst.get("minutes_since_headline", 0))
            headline = str(catalyst.get("headline", "Tier-1 macro/geopolitical shock"))
            if minutes_elapsed < 60:
                state_changes.append(
                    StateChange(
                        metric="catalyst_reaction_audit",
                        previous_state="QUIET",
                        current_state="CATALYST_ACTIVE",
                        significance=Significance.CRITICAL,
                        note=(
                            f"Tier-1 headline '{headline}' ({minutes_elapsed}m ago). "
                            "News-Reaction Rule: NO knee-jerk sell/buy; audit S1 Spot CVD & S2 price over 1H-4H window."
                        ),
                    )
                )
                missing_confirmations.append(
                    f"Complete 1H-4H News-Reaction audit window ({60 - minutes_elapsed}m remaining before minimum window)"
                )
            else:
                reaction = str(catalyst.get("post_window_reaction", "UNRESOLVED")).upper()
                state_changes.append(
                    StateChange(
                        metric="catalyst_reaction_audit",
                        previous_state="CATALYST_ACTIVE",
                        current_state=reaction,
                        significance=Significance.HIGH,
                        note=f"Post-window ({minutes_elapsed}m) market reaction classified as {reaction}.",
                    )
                )

        freshness = DataFreshness.MISSING_FEEDS if missing else DataFreshness(s5.get("freshness", "LIVE"))
        if missing:
            strength = max(15, strength - 10)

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
                ready_for_execution=False,  # S5 never directly authorizes execution
                missing_confirmations=missing_confirmations,
            ),
        )
