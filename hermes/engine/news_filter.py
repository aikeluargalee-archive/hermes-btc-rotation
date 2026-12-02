"""Mandatory News-Reaction 1H-4H delay filter (prohibits knee-jerk news trading)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class NewsReactionAssessment:
    shock_active: bool
    execution_blocked: bool
    classification: str  # "CLEAR" | "AUDIT_WINDOW_ACTIVE" | "PRICED_IN_TRAP" | "GENUINE_DISTRIBUTION" | "UNRESOLVED"
    minutes_elapsed: int
    reason: str


class NewsReactionFilter:
    """
    Enforces the Protocol Section 2 (S5) & Section 6 News-Reaction Rule:
    - Never sell merely because bad news prints, or buy merely because good news prints.
    - Enforce a 1H-4H reaction audit window (min 60m) observing Spot CVD + price response.
    """

    def __init__(self, min_audit_minutes: int = 60, max_audit_minutes: int = 240) -> None:
        self.min_audit_minutes = min_audit_minutes
        self.max_audit_minutes = max_audit_minutes

    def evaluate(self, telemetry: Dict[str, Any]) -> NewsReactionAssessment:
        s5 = telemetry.get("s5_macro_catalyst") or {}
        catalyst = s5.get("catalyst_event") or {}
        if not catalyst.get("tier1_shock_active", False):
            return NewsReactionAssessment(
                shock_active=False,
                execution_blocked=False,
                classification="CLEAR",
                minutes_elapsed=0,
                reason="No Tier-1 news/catalyst shock active.",
            )

        elapsed = int(catalyst.get("minutes_since_headline", 0))
        sentiment = str(catalyst.get("headline_sentiment", "NEGATIVE")).upper()
        if elapsed < self.min_audit_minutes:
            return NewsReactionAssessment(
                shock_active=True,
                execution_blocked=True,
                classification="AUDIT_WINDOW_ACTIVE",
                minutes_elapsed=elapsed,
                reason=(
                    f"Tier-1 {sentiment} shock occurred {elapsed}m ago (< {self.min_audit_minutes}m min audit window). "
                    "Knee-jerk execution blocked; observe S1 Spot CVD and S2 price reaction first."
                ),
            )

        # Post-window audit using S1 Spot CVD and S2 reclaim/rejection
        s1 = telemetry.get("s1_micro_flow") or {}
        s2 = telemetry.get("s2_structure_regime") or {}
        spot_state = str((s1.get("spot_cvd") or {}).get("current_state", "UNKNOWN")).upper()
        reclaimed = bool(s2.get("reclaimed_4h_support", False))

        if sentiment == "NEGATIVE" and (spot_state in ("ABSORBING", "IMPROVING") or reclaimed):
            return NewsReactionAssessment(
                shock_active=True,
                execution_blocked=False,
                classification="PRICED_IN_TRAP",
                minutes_elapsed=elapsed,
                reason="Negative headline absorbed post-window (Spot CVD improving / support reclaimed) -> priced-in trap.",
            )
        if sentiment == "NEGATIVE" and spot_state in ("DETERIORATING", "SELLING_DOMINANT"):
            return NewsReactionAssessment(
                shock_active=True,
                execution_blocked=False,
                classification="GENUINE_DISTRIBUTION",
                minutes_elapsed=elapsed,
                reason="Post-window Spot CVD confirms genuine spot distribution following shock.",
            )
        return NewsReactionAssessment(
            shock_active=True,
            execution_blocked=elapsed <= self.max_audit_minutes,
            classification="UNRESOLVED",
            minutes_elapsed=elapsed,
            reason="Post-headline Spot CVD/price reaction remains inconclusive; continue observation.",
        )
