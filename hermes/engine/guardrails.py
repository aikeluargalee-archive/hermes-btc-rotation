"""Hard-coded 10 Permanent Desk Guardrails (Section 1 Veto Engine)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from hermes.config_loader import load_protocol_config
from hermes.engine.risk_sizing import calculate_fee_breakeven_buy_price
from hermes.models import (
    ActiveStrategy,
    AlertLevel,
    CandidateTradeRequest,
    GuardrailAudit,
    MarketRegime,
    PortfolioInventory,
)


class DeskGuardrailEngine:
    """
    Deterministic validator enforcing all 10 Permanent Desk Guardrails from Protocol Section 1.
    Supports two modes:
      - execute_now=True: Strict execution gate (must be L3_EXECUTION_READY, zero open confirmations, etc.)
      - execute_now=False: Planning/Watchlist audit (verifies that conditional limit plans obey all structural rules)
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_protocol_config()

    def audit(
        self,
        req: CandidateTradeRequest,
        inventory: PortfolioInventory,
        execute_now: bool = True,
    ) -> GuardrailAudit:
        rules: Dict[str, bool] = {}
        vetoes: List[str] = []
        warnings: List[str] = []

        is_stand_down = req.action == "STAND_DOWN"
        is_sell = req.action == "SELL_TACTICAL_BTC_LIMIT"
        is_buy = req.action == "BUY_TACTICAL_BTC_LIMIT"

        # Rule 1: Never force a trade.
        if is_stand_down:
            rules["R01_NEVER_FORCE_TRADE"] = True
        elif execute_now and (
            req.alert_level != AlertLevel.L3_EXECUTION_READY or req.active_strategy == ActiveStrategy.NONE
        ):
            rules["R01_NEVER_FORCE_TRADE"] = False
            vetoes.append(
                f"R01_NEVER_FORCE_TRADE: Cannot force execution at {req.alert_level.value} "
                f"(strategy={req.active_strategy.value}); default posture is WAIT."
            )
        else:
            rules["R01_NEVER_FORCE_TRADE"] = True

        # Rule 2: Never confuse an estimated liquidation cluster with guaranteed S/R.
        if req.relies_solely_on_liq_cluster:
            rules["R02_LIQ_NOT_GUARANTEED_SR"] = False
            vetoes.append(
                "R02_LIQ_NOT_GUARANTEED_SR: Trade thesis relies solely on an estimated liquidation cluster "
                "without visible order-book / structural confirmation."
            )
        else:
            rules["R02_LIQ_NOT_GUARANTEED_SR"] = True

        # Rule 3: Never sell entire BTC inventory / always isolate and protect Core BTC.
        if is_sell:
            exceeds_tactical = req.quantity_btc > inventory.tactical_btc + 1e-9
            liquidates_all = req.quantity_btc >= inventory.total_btc - 1e-9 and inventory.total_btc > 0
            if req.touches_core_btc or exceeds_tactical or liquidates_all:
                rules["R03_PROTECT_CORE_BTC"] = False
                vetoes.append(
                    f"R03_PROTECT_CORE_BTC: Sell qty ({req.quantity_btc:.6f} BTC) violates Core BTC protection "
                    f"(tactical_btc={inventory.tactical_btc:.6f}, core_btc={inventory.core_btc:.6f})."
                )
            else:
                rules["R03_PROTECT_CORE_BTC"] = True
        else:
            rules["R03_PROTECT_CORE_BTC"] = True

        # Rule 4: Never buy simply because price has fallen or RSI is oversold.
        if is_buy and req.rsi_oversold_only:
            rules["R04_NO_OVERSOLD_BUY"] = False
            vetoes.append(
                "R04_NO_OVERSOLD_BUY: Buying solely because price fell or RSI is oversold is prohibited; "
                "require exhaustion, reclaim, 4H Higher Low, and Spot CVD confirmation."
            )
        else:
            rules["R04_NO_OVERSOLD_BUY"] = True

        # Rule 5: Prefer limit orders at predefined trading zones; never chase.
        if not is_stand_down:
            if req.order_type.upper() != "LIMIT" or req.is_chasing_breakdown_or_breakout:
                rules["R05_LIMIT_ORDER_PREFERENCE"] = False
                vetoes.append(
                    "R05_LIMIT_ORDER_PREFERENCE: Market orders or chasing breakdowns/breakouts are prohibited; "
                    "stage limit orders at predefined zones."
                )
            else:
                rules["R05_LIMIT_ORDER_PREFERENCE"] = True
                if req.crosses_spread_taker:
                    warnings.append(
                        "R05_WARNING: Limit order price crosses existing spread and will incur taker fees."
                    )
        else:
            rules["R05_LIMIT_ORDER_PREFERENCE"] = True

        # Rule 6: Require confirmation appropriate to the strategy (and News-Reaction audit).
        if not is_stand_down and execute_now:
            if req.missing_confirmations or req.news_audit_window_active or req.spot_orderflow_missing:
                rules["R06_REQUIRE_CONFIRMATION"] = False
                reasons = []
                if req.missing_confirmations:
                    reasons.append(f"open confirmations={req.missing_confirmations}")
                if req.news_audit_window_active:
                    reasons.append("1H-4H News-Reaction audit window still active")
                if req.spot_orderflow_missing:
                    reasons.append("Tier-1 Spot CVD / order flow feed missing")
                vetoes.append(f"R06_REQUIRE_CONFIRMATION: Execution blocked ({'; '.join(reasons)}).")
            else:
                rules["R06_REQUIRE_CONFIRMATION"] = True
        else:
            rules["R06_REQUIRE_CONFIRMATION"] = True

        # Rule 7: Maintain dual inventory (both BTC and USDT) at all times.
        floor_pct = float(self.config["inventory_policy"]["min_dual_inventory_floor_pct"])
        if not is_stand_down and not req.explicit_regime_override and inventory.total_equity_usd > 0:
            trade_usd = req.quantity_btc * req.entry_price
            if is_sell:
                post_btc_usd = max(0.0, inventory.btc_value_usd - trade_usd)
                post_usdt_usd = inventory.usdt_reserve + trade_usd
            else:
                post_btc_usd = inventory.btc_value_usd + trade_usd
                post_usdt_usd = inventory.usdt_reserve - trade_usd

            btc_pct_after = post_btc_usd / inventory.total_equity_usd
            usdt_pct_after = post_usdt_usd / inventory.total_equity_usd
            if post_usdt_usd < 0 or btc_pct_after < floor_pct or usdt_pct_after < floor_pct:
                rules["R07_DUAL_INVENTORY_MANDATE"] = False
                vetoes.append(
                    f"R07_DUAL_INVENTORY_MANDATE: Post-trade split (BTC={btc_pct_after:.1%}, USDT={usdt_pct_after:.1%}) "
                    f"breaches {floor_pct:.0%} dual-inventory floor without explicit regime override."
                )
            else:
                rules["R07_DUAL_INVENTORY_MANDATE"] = True
        else:
            rules["R07_DUAL_INVENTORY_MANDATE"] = True

        # Rule 8: Measure performance vs holding BTC (must clear round-trip fee breakeven).
        if is_sell and req.entry_price > 0 and req.target_price > 0:
            breakeven = calculate_fee_breakeven_buy_price(
                req.entry_price, req.fee_rate_per_leg, req.fee_rate_per_leg
            )
            if req.target_price >= breakeven:
                rules["R08_BTC_ACCRETION_BENCHMARK"] = False
                vetoes.append(
                    f"R08_BTC_ACCRETION_BENCHMARK: Planned buyback target ${req.target_price:,.2f} does not beat "
                    f"round-trip fee breakeven ${breakeven:,.2f} (negative BTC accretion vs HODL)."
                )
            else:
                rules["R08_BTC_ACCRETION_BENCHMARK"] = True
        else:
            rules["R08_BTC_ACCRETION_BENCHMARK"] = True

        # Rule 9: Adapt inventory allocation to market regime (enforce anti-collision & regime discipline).
        if not is_stand_down and not req.explicit_regime_override:
            regime_cfg = self.config["inventory_policy"]["regime_targets"][req.market_regime.value]
            if is_buy and req.market_regime == MarketRegime.BEARISH and req.active_strategy == ActiveStrategy.STRATEGY_B_MEAN_REVERSION:
                max_cap = float(regime_cfg["strategy_b_buyback_cap_pct_of_usdt"])
                requested_usdt = req.quantity_btc * req.entry_price
                if inventory.usdt_reserve > 0 and (requested_usdt / inventory.usdt_reserve) > max_cap + 1e-6:
                    rules["R09_REGIME_ADAPTIVE_ALLOCATION"] = False
                    vetoes.append(
                        f"R09_REGIME_ADAPTIVE_ALLOCATION: Strategy B buyback in BEARISH regime deploys "
                        f"{requested_usdt / inventory.usdt_reserve:.1%} of USDT reserve, exceeding {max_cap:.0%} anti-collision cap."
                    )
                else:
                    rules["R09_REGIME_ADAPTIVE_ALLOCATION"] = True
            else:
                rules["R09_REGIME_ADAPTIVE_ALLOCATION"] = True
        else:
            rules["R09_REGIME_ADAPTIVE_ALLOCATION"] = True

        # Rule 10: Preserve capital (2:1 R:R floor, 0.50% max initial risk, no unbudgeted averaging down).
        if not is_stand_down:
            stop_dist = abs(req.entry_price - req.invalidation_price)
            reward_dist = abs(req.target_price - req.entry_price)
            target_side_ok = (req.target_price - req.entry_price) * (req.entry_price - req.invalidation_price) > 0
            rr = (reward_dist / stop_dist) if (stop_dist > 0 and target_side_ok) else 0.0
            min_rr = float(self.config["risk_management"]["min_reward_to_risk_ratio"])

            planned_loss = req.quantity_btc * stop_dist
            max_risk_pct = float(self.config["risk_management"]["risk_per_trade_max_pct"])
            risk_pct_actual = (planned_loss / inventory.total_equity_usd) if inventory.total_equity_usd > 0 else 0.0

            r10_reasons = []
            if rr < min_rr:
                r10_reasons.append(f"R:R {rr:.2f}:1 below minimum {min_rr:.1f}:1")
            if risk_pct_actual > max_risk_pct + 1e-6:
                r10_reasons.append(f"risk {risk_pct_actual:.2%} exceeds max {max_risk_pct:.2%}")
            if req.unbudgeted_average_down:
                r10_reasons.append("unbudgeted averaging down is prohibited")
            if execute_now and not req.spot_cvd_supports_direction:
                r10_reasons.append("Spot CVD does not support trade direction")

            if r10_reasons:
                rules["R10_PRESERVE_CAPITAL_AND_RR"] = False
                vetoes.append(f"R10_PRESERVE_CAPITAL_AND_RR: {'; '.join(r10_reasons)}.")
            else:
                rules["R10_PRESERVE_CAPITAL_AND_RR"] = True
        else:
            rules["R10_PRESERVE_CAPITAL_AND_RR"] = True

        all_passed = all(rules.values())
        return GuardrailAudit(
            all_10_rules_passed=all_passed,
            veto_reason="; ".join(vetoes) if vetoes else None,
            rule_results=rules,
            warnings=warnings,
        )
