"""Strict L0 -> L1 -> L2 -> L3 Alert State Machine (Watchlist vs. Execution Separation)."""

from __future__ import annotations

from typing import Dict, Set

from hermes.models import AlertLevel


class AlertStateMachine:
    """
    Enforces strict separation between Watchlist Alerts (L1/L2) and Execution Signals (L3).
    Prevents jumping directly from L0_STAND_DOWN to L3_EXECUTION_READY in stateful mode
    unless all L3 confirmation gates are simultaneously verified by the deterministic engine.
    """

    ALLOWED_TRANSITIONS: Dict[AlertLevel, Set[AlertLevel]] = {
        AlertLevel.L0_STAND_DOWN: {
            AlertLevel.L0_STAND_DOWN,
            AlertLevel.L1_WATCHLIST_ALERT,
            AlertLevel.L2_DEVELOPING_OPPORTUNITY,
        },
        AlertLevel.L1_WATCHLIST_ALERT: {
            AlertLevel.L0_STAND_DOWN,
            AlertLevel.L1_WATCHLIST_ALERT,
            AlertLevel.L2_DEVELOPING_OPPORTUNITY,
            AlertLevel.L3_EXECUTION_READY,
        },
        AlertLevel.L2_DEVELOPING_OPPORTUNITY: {
            AlertLevel.L0_STAND_DOWN,
            AlertLevel.L1_WATCHLIST_ALERT,
            AlertLevel.L2_DEVELOPING_OPPORTUNITY,
            AlertLevel.L3_EXECUTION_READY,
        },
        AlertLevel.L3_EXECUTION_READY: {
            AlertLevel.L0_STAND_DOWN,
            AlertLevel.L1_WATCHLIST_ALERT,
            AlertLevel.L2_DEVELOPING_OPPORTUNITY,
            AlertLevel.L3_EXECUTION_READY,
        },
    }

    def __init__(self, initial_state: AlertLevel = AlertLevel.L0_STAND_DOWN) -> None:
        self.state = initial_state

    def can_transition(self, target: AlertLevel) -> bool:
        return target in self.ALLOWED_TRANSITIONS[self.state]

    def transition(self, target: AlertLevel) -> AlertLevel:
        if not self.can_transition(target):
            raise ValueError(
                f"Illegal state transition: {self.state.value} -> {target.value}. "
                "Cannot jump directly from L0_STAND_DOWN to L3_EXECUTION_READY without L1/L2 staging."
            )
        self.state = target
        return self.state

    @staticmethod
    def resolve_level(
        has_watchlist_context: bool,
        trigger_event_initiated: bool,
        all_confirmations_closed: bool,
        guardrails_passed: bool,
        news_blocked: bool,
        spot_orderflow_available: bool,
    ) -> AlertLevel:
        """Deterministically map current market gates to L0/L1/L2/L3."""
        if not has_watchlist_context:
            return AlertLevel.L0_STAND_DOWN
        if (
            trigger_event_initiated
            and all_confirmations_closed
            and guardrails_passed
            and not news_blocked
            and spot_orderflow_available
        ):
            return AlertLevel.L3_EXECUTION_READY
        if trigger_event_initiated:
            return AlertLevel.L2_DEVELOPING_OPPORTUNITY
        return AlertLevel.L1_WATCHLIST_ALERT
