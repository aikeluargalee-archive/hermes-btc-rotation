"""Deterministic S6 Engine: Guardrails, State Machine, Strategies, Risk Sizing, and Synthesizer."""

from hermes.engine.guardrails import DeskGuardrailEngine
from hermes.engine.news_filter import NewsReactionAssessment, NewsReactionFilter
from hermes.engine.risk_sizing import (
    PositionSizePlan,
    RotationSimulation,
    calculate_atr_position_size,
    calculate_fee_breakeven_buy_price,
    simulate_rotation_accretion,
)
from hermes.engine.state_machine import AlertStateMachine
from hermes.engine.strategies import (
    StrategyAssessment,
    StrategyB6GateBuyback,
    StrategyB6GateSell,
    evaluate_strategies,
)
from hermes.engine.synthesizer import HermesDeskSynthesizer, SynthesisBundle

__all__ = [
    "DeskGuardrailEngine",
    "NewsReactionAssessment",
    "NewsReactionFilter",
    "PositionSizePlan",
    "RotationSimulation",
    "calculate_atr_position_size",
    "calculate_fee_breakeven_buy_price",
    "simulate_rotation_accretion",
    "AlertStateMachine",
    "StrategyAssessment",
    "StrategyB6GateBuyback",
    "StrategyB6GateSell",
    "evaluate_strategies",
    "HermesDeskSynthesizer",
    "SynthesisBundle",
]
