"""Volatility-adjusted ATR position sizing, R:R checks, and fee-adjusted rotation math."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class PositionSizePlan:
    account_equity_usd: float
    risk_pct: float
    max_planned_loss_usd: float
    entry_price: float
    structural_invalidation_price: float
    atr_buffered_invalidation_price: float
    stop_distance_usd: float
    position_size_btc: float
    notional_usd: float
    target_price: Optional[float]
    reward_to_risk: Optional[float]
    min_rr_passed: bool


@dataclass(frozen=True)
class RotationSimulation:
    btc_sold: float
    sell_price: float
    buy_price: float
    sell_fee_rate: float
    buy_fee_rate: float
    usdt_gross: float
    sell_fee_usdt: float
    usdt_net: float
    btc_bought_gross: float
    buy_fee_btc: float
    btc_bought_net: float
    btc_gain_gross: float
    btc_gain_net: float
    pct_gain_gross: float
    pct_gain_net: float
    breakeven_buy_price: float
    beats_hodl: bool


def calculate_fee_breakeven_buy_price(
    sell_price: float, sell_fee_rate: float = 0.001, buy_fee_rate: float = 0.001
) -> float:
    """Minimum buyback price to break even on round-trip fees: P_buy = P_sell * (1 - f_s) * (1 - f_b)."""
    if sell_price <= 0:
        raise ValueError("sell_price must be positive.")
    return sell_price * (1.0 - sell_fee_rate) * (1.0 - buy_fee_rate)


def simulate_rotation_accretion(
    btc_sold: float,
    sell_price: float,
    buy_price: float,
    sell_fee_rate: float = 0.001,
    buy_fee_rate: float = 0.001,
) -> RotationSimulation:
    """Compute exact gross and fee-adjusted BTC accretion for a BTC -> USDT -> BTC rotation."""
    if btc_sold <= 0 or sell_price <= 0 or buy_price <= 0:
        raise ValueError("btc_sold, sell_price, and buy_price must all be positive.")
    usdt_gross = btc_sold * sell_price
    sell_fee_usdt = usdt_gross * sell_fee_rate
    usdt_net = usdt_gross - sell_fee_usdt

    btc_bought_gross = usdt_gross / buy_price
    btc_before_buy_fee = usdt_net / buy_price
    buy_fee_btc = btc_before_buy_fee * buy_fee_rate
    btc_bought_net = btc_before_buy_fee - buy_fee_btc

    btc_gain_gross = btc_bought_gross - btc_sold
    btc_gain_net = btc_bought_net - btc_sold
    pct_gain_gross = (btc_gain_gross / btc_sold) * 100.0
    pct_gain_net = (btc_gain_net / btc_sold) * 100.0
    breakeven = calculate_fee_breakeven_buy_price(sell_price, sell_fee_rate, buy_fee_rate)

    return RotationSimulation(
        btc_sold=btc_sold,
        sell_price=sell_price,
        buy_price=buy_price,
        sell_fee_rate=sell_fee_rate,
        buy_fee_rate=buy_fee_rate,
        usdt_gross=usdt_gross,
        sell_fee_usdt=sell_fee_usdt,
        usdt_net=usdt_net,
        btc_bought_gross=btc_bought_gross,
        buy_fee_btc=buy_fee_btc,
        btc_bought_net=btc_bought_net,
        btc_gain_gross=btc_gain_gross,
        btc_gain_net=btc_gain_net,
        pct_gain_gross=pct_gain_gross,
        pct_gain_net=pct_gain_net,
        breakeven_buy_price=breakeven,
        beats_hodl=btc_gain_net > 0.0,
    )


def calculate_atr_position_size(
    account_equity_usd: float,
    entry_price: float,
    structural_invalidation_price: float,
    risk_pct: float = 0.005,
    atr_1d_usd: float = 0.0,
    atr_buffer_fraction: float = 0.0,
    target_price: Optional[float] = None,
    min_rr_ratio: float = 2.0,
) -> PositionSizePlan:
    """
    Derive BTC position size from structural invalidation distance (optionally ATR-padded).

    Formula (Section 5):
        Position Size (BTC) = (Account Equity * Risk %) / |P_entry - P_invalidation|
    """
    if account_equity_usd <= 0:
        raise ValueError("account_equity_usd must be positive.")
    if entry_price <= 0 or structural_invalidation_price <= 0:
        raise ValueError("entry_price and structural_invalidation_price must be positive.")
    if not (0.0 < risk_pct <= 0.02):
        raise ValueError("risk_pct must be between 0 and 2% (recommended 0.25% - 0.50%).")

    direction_sign = 1.0 if structural_invalidation_price > entry_price else -1.0
    atr_pad = max(0.0, atr_1d_usd) * max(0.0, atr_buffer_fraction)
    buffered_invalidation = structural_invalidation_price + (direction_sign * atr_pad)

    stop_distance = abs(entry_price - buffered_invalidation)
    if stop_distance <= 0:
        raise ValueError("Stop distance |P_entry - P_invalidation| must be > 0.")

    max_loss = account_equity_usd * risk_pct
    size_btc = max_loss / stop_distance
    notional = size_btc * entry_price

    rr: Optional[float] = None
    min_rr_ok = True
    if target_price is not None:
        reward_distance = abs(target_price - entry_price)
        # Ensure target is on the opposite side of entry from invalidation.
        target_side_ok = (target_price - entry_price) * (entry_price - buffered_invalidation) > 0
        rr = (reward_distance / stop_distance) if target_side_ok else 0.0
        min_rr_ok = rr >= min_rr_ratio

    return PositionSizePlan(
        account_equity_usd=account_equity_usd,
        risk_pct=risk_pct,
        max_planned_loss_usd=round(max_loss, 2),
        entry_price=entry_price,
        structural_invalidation_price=structural_invalidation_price,
        atr_buffered_invalidation_price=round(buffered_invalidation, 2),
        stop_distance_usd=round(stop_distance, 2),
        position_size_btc=round(size_btc, 6),
        notional_usd=round(notional, 2),
        target_price=target_price,
        reward_to_risk=round(rr, 2) if rr is not None else None,
        min_rr_passed=min_rr_ok,
    )
