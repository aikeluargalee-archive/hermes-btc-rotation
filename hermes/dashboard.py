"""Decision-centric Readiness Dashboard renderer (Terminal & Markdown)."""

from __future__ import annotations

from typing import List

from hermes.engine.synthesizer import SynthesisBundle


def render_dashboard_text(bundle: SynthesisBundle) -> str:
    """Render a clean decision-first CLI Readiness Dashboard prioritizing decisions over indicator dumps."""
    out = bundle.output
    refs = bundle.critical_reference_levels
    lines: List[str] = []

    bar = "=" * 86
    thin = "-" * 86
    lines.append(bar)
    lines.append(" HERMES-BTC-ROTATION PROTOCOL (v1.0) — TRADING READINESS DASHBOARD")
    lines.append(f" Timestamp (MYT): {out.timestamp_myt}   |   Pair: BTC/USDT (Spot Only, 0x Leverage)")
    lines.append(bar)
    lines.append(f" EXECUTION DECISION : {out.dashboard_summary.execution_decision}")
    lines.append(
        f" MARKET REGIME      : {out.market_regime.value:<10} | ALERT LEVEL : {out.alert_level.value}"
    )
    lines.append(
        f" ACTIVE STRATEGY    : {out.active_strategy.value:<26} | BIAS : {out.bias_direction.value}"
    )
    lines.append(
        f" CONFIDENCE SCORE   : {out.confidence_score}/100{'':<6} | DATA COMPLETENESS : {out.data_completeness_pct}%"
    )
    lines.append(
        f" 10-GUARDRAIL AUDIT : {'ALL 10 RULES PASSED' if out.guardrail_audit.all_10_rules_passed else 'VETOED: ' + str(out.guardrail_audit.veto_reason)}"
    )
    lines.append(thin)
    lines.append(" ROTATION STATUS")
    lines.append(f"  * Sell-Rotation : {out.dashboard_summary.short_rotation_status}")
    lines.append(f"  * Buyback       : {out.dashboard_summary.buyback_status}")
    lines.append(f"  * News Filter   : {bundle.news_assessment.classification} — {bundle.news_assessment.reason}")
    lines.append(thin)

    lines.append(" CRITICAL REFERENCE LEVELS (Dynamic S2 Structure)")
    spot = refs.get("spot_price")
    sup = refs.get("range_4h_support")
    res = refs.get("range_4h_resistance")
    ema21 = refs.get("daily_ema21")
    ma_zone = refs.get("major_daily_ma_zone")
    atr = refs.get("atr_1d_usd")
    if spot is not None:
        lines.append(f"  * Spot Reference Price   : ${float(spot):,.2f}")
    if sup is not None:
        lines.append(f"  * 4H Range Support       : ${float(sup):,.0f}")
    if res is not None:
        lines.append(f"  * 4H Range Resistance    : ${float(res):,.0f}")
    if ema21 is not None:
        lines.append(f"  * Daily EMA21            : ${float(ema21):,.0f}")
    if ma_zone:
        lines.append(f"  * Major Daily MA Zone    : ${float(ma_zone[0]):,.0f} – ${float(ma_zone[1]):,.0f}")
    if atr is not None and spot:
        lines.append(f"  * Daily ATR (1D)         : ${float(atr):,.2f} ({(float(atr) / float(spot)) * 100:.2f}% of spot)")
    lines.append(thin)

    lines.append(" MISSING EVIDENCE FLAG (Lowered Conviction When Offline)")
    if bundle.missing_evidence_labels:
        for lbl in bundle.missing_evidence_labels:
            lines.append(f"  [!] MISSING: {lbl}")
    else:
        lines.append("  [OK] All 12 Master Priority Matrix feeds online.")
    lines.append(thin)

    lines.append(" REQUIRED CONFIRMATIONS FOR L3_EXECUTION_READY")
    if out.required_confirmations_for_L3:
        for idx, item in enumerate(out.required_confirmations_for_L3, 1):
            lines.append(f"  {idx}. {item}")
    else:
        lines.append("  (None — all confirmation gates closed)")

    if out.proposed_limit_plan_if_confirmed is not None:
        plan = out.proposed_limit_plan_if_confirmed
        lines.append(thin)
        lines.append(" CONDITIONAL LIMIT PLAN (IF L3 CONFIRMED — NOT AN ACTIVE ORDER)")
        lines.append(f"  * Action              : {plan.action}")
        lines.append(f"  * Limit Zone (USD)    : ${plan.zone_usd[0]:,.2f} – ${plan.zone_usd[1]:,.2f}")
        lines.append(f"  * Invalidation (USD)  : ${plan.invalidation_usd:,.2f}")
        lines.append(f"  * Core BTC Protected  : {plan.core_btc_protected}")
        lines.append(f"  * >= 2:1 R:R Check    : {plan.min_rr_check_passed}")

    lines.append(thin)
    lines.append(" SCENARIO EVALUATION MATRIX")
    for sc in bundle.scenario_evaluations:
        lines.append(f"  - {sc.consideration:<42} => {sc.grade}")
        lines.append(f"      Reason: {sc.reasoning}")

    lines.append(thin)
    lines.append(" SPECIALIST STATE CHANGES (S1-S5) & LIQUIDITY FIREWALL")
    for pid, pkt in bundle.specialist_packets.items():
        lines.append(
            f"  [{pid}] Freshness={pkt.data_freshness_status.value} | "
            f"Bias={pkt.directional_bias.value} | Strength={pkt.signal_strength_0_to_100}"
        )
        for ch in pkt.state_changes_detected:
            lines.append(
                f"      Δ {ch.metric}: {ch.previous_state} -> {ch.current_state} "
                f"({ch.significance.value}) — {ch.note}"
            )
        if pkt.separated_liquidity_context.visible_orderbook_zones:
            for z in pkt.separated_liquidity_context.visible_orderbook_zones:
                lines.append(
                    f"      [VISIBLE ORDERBOOK {z.side.value}] ${z.price_zone[0]:,.0f}–${z.price_zone[1]:,.0f} ({z.strength.value})"
                )
        if pkt.separated_liquidity_context.estimated_liquidation_clusters:
            for c in pkt.separated_liquidity_context.estimated_liquidation_clusters:
                lines.append(
                    f"      [ESTIMATED LIQ CLUSTER {c.side.value}] ${c.price_zone[0]:,.0f}–${c.price_zone[1]:,.0f} ({c.confidence})"
                )
    lines.append(bar)
    return "\n".join(lines)


def render_dashboard_markdown(bundle: SynthesisBundle) -> str:
    """Render the Readiness Dashboard in clean GitHub-Flavored Markdown."""
    out = bundle.output
    refs = bundle.critical_reference_levels
    missing_str = ", ".join(bundle.missing_evidence_labels) if bundle.missing_evidence_labels else "None"

    md = [
        "# HERMES-BTC-ROTATION — Trading Readiness Dashboard",
        "",
        f"> **Execution Decision:** `{out.dashboard_summary.execution_decision}`  ",
        f"> **Timestamp (MYT):** `{out.timestamp_myt}` | **Alert Level:** `{out.alert_level.value}` | **Completeness:** `{out.data_completeness_pct}%`",
        "",
        "| Dashboard Module | Active State | Detail |",
        "| --- | --- | --- |",
        f"| **Market Regime** | `{out.market_regime.value}` | Strategy: `{out.active_strategy.value}` ({out.bias_direction.value}) |",
        f"| **Sell-Rotation Opportunity** | `{out.alert_level.value}` | {out.dashboard_summary.short_rotation_status} |",
        f"| **Buyback Opportunity** | `AWAITING` | {out.dashboard_summary.buyback_status} |",
        f"| **Missing Evidence Flag** | `{len(bundle.missing_evidence_labels)} Offline` | {missing_str} |",
        f"| **Guardrail Audit (10 Rules)** | `{'PASS' if out.guardrail_audit.all_10_rules_passed else 'VETO'}` | {out.guardrail_audit.veto_reason or 'All 10 Permanent Desk Guardrails passed'} |",
        "",
        "## Scenario Evaluation Matrix",
        "",
        "| Trading Consideration | Hermes Grade | Reasoning |",
        "| --- | --- | --- |",
    ]
    for sc in bundle.scenario_evaluations:
        md.append(f"| {sc.consideration} | **{sc.grade}** | {sc.reasoning} |")
    if refs.get("range_4h_support") is not None:
        md.extend(
            [
                "",
                "## Critical Reference Levels",
                f"- **4H Range Support:** `${float(refs['range_4h_support']):,.0f}`",
                f"- **4H Range Resistance:** `${float(refs['range_4h_resistance']):,.0f}`",
                f"- **Daily EMA21:** `${float(refs['daily_ema21']):,.0f}`",
            ]
        )
    return "\n".join(md)


def render_dashboard_html(bundle: SynthesisBundle) -> str:
    """Render a standalone, zero-dependency local browser HTML Readiness Dashboard."""
    import html as _html
    import json as _json

    out = bundle.output
    refs = bundle.critical_reference_levels
    esc = _html.escape

    missing_chips = (
        "".join(f'<span class="chip warn">! {esc(m)}</span>' for m in bundle.missing_evidence_labels)
        if bundle.missing_evidence_labels
        else '<span class="chip ok">All 12 feeds online</span>'
    )
    conf_items = "".join(f"<li>{esc(c)}</li>" for c in out.required_confirmations_for_L3) or "<li>None</li>"
    scenario_rows = "".join(
        f"<tr><td>{esc(s.consideration)}</td><td class='mono bold'>{esc(s.grade)}</td><td class='muted'>{esc(s.reasoning)}</td></tr>"
        for s in bundle.scenario_evaluations
    )
    spec_cards = "".join(
        f"<div class='card'><div class='mono bold accent'>{esc(pid)}</div>"
        f"<div class='muted small'>Freshness: {esc(pkt.data_freshness_status.value)} | Bias: {esc(pkt.directional_bias.value)} | Strength: {pkt.signal_strength_0_to_100}/100</div></div>"
        for pid, pkt in bundle.specialist_packets.items()
    )
    plan = out.proposed_limit_plan_if_confirmed
    plan_html = (
        f"<div class='mono small'>Action: <b>{esc(plan.action)}</b><br>"
        f"Zone: ${plan.zone_usd[0]:,.2f} – ${plan.zone_usd[1]:,.2f} | Invalidation: ${plan.invalidation_usd:,.2f}<br>"
        f"Core BTC Protected: <b>{plan.core_btc_protected}</b> | ≥ 2:1 R:R: <b>{plan.min_rr_check_passed}</b></div>"
        if plan
        else "<div class='muted small'>No conditional limit plan active (STAND_DOWN).</div>"
    )
    raw_json = esc(_json.dumps(out.to_dict(), indent=2))
    ma_zone = refs.get("major_daily_ma_zone") or [0, 0]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>HERMES-BTC-ROTATION v1.0 — Readiness Dashboard</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: #0d1117; color: #e6edf3; margin: 0; padding: 24px; line-height: 1.5; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; display: grid; gap: 16px; }}
  .card {{ background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 16px; }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }}
  .grid-4 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .muted {{ color: #8b949e; }}
  .small {{ font-size: 13px; }}
  .bold {{ font-weight: 700; }}
  .accent {{ color: #58a6ff; }}
  .ok {{ color: #3fb950; }}
  .warn {{ color: #d29922; }}
  .chip {{ display: inline-block; padding: 2px 8px; border-radius: 999px; border: 1px solid #30363d; background: #0d1117; font-size: 12px; margin: 2px 4px 2px 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #21262d; }}
  th {{ color: #8b949e; }}
  pre {{ background: #0d1117; border: 1px solid #30363d; border-radius: 8px; padding: 12px; overflow-x: auto; font-size: 12px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div class="muted small mono">HERMES-BTC-ROTATION PROTOCOL (v1.0) • {esc(out.timestamp_myt)} • BTC/USDT SPOT ONLY (0x)</div>
    <h1 style="margin: 6px 0 4px 0; font-size: 22px;">{esc(out.dashboard_summary.execution_decision)}</h1>
    <div class="muted small">{esc(out.dashboard_summary.short_rotation_status)}</div>
  </div>

  <div class="grid-4">
    <div class="card"><div class="muted small">Market Regime</div><div class="mono bold">{esc(out.market_regime.value)}</div></div>
    <div class="card"><div class="muted small">Alert Level</div><div class="mono bold warn">{esc(out.alert_level.value)}</div></div>
    <div class="card"><div class="muted small">Confidence / Completeness</div><div class="mono bold">{out.confidence_score}/100 • {out.data_completeness_pct}%</div></div>
    <div class="card"><div class="muted small">10-Guardrail Audit</div><div class="mono bold ok">{'ALL 10 PASSED' if out.guardrail_audit.all_10_rules_passed else esc(str(out.guardrail_audit.veto_reason))}</div></div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h3 style="margin-top:0;">Critical Reference Levels</h3>
      <div class="mono small">
        Spot Reference: <b>${float(refs.get('spot_price') or 0):,.2f}</b><br>
        4H Range Support: <span class="ok">${float(refs.get('range_4h_support') or 0):,.0f}</span><br>
        4H Range Resistance: <span class="warn">${float(refs.get('range_4h_resistance') or 0):,.0f}</span><br>
        Daily EMA21: ${float(refs.get('daily_ema21') or 0):,.0f}<br>
        Major Daily MA Zone: ${float(ma_zone[0]):,.0f} – ${float(ma_zone[1]):,.0f}<br>
        Daily ATR (1D): ${float(refs.get('atr_1d_usd') or 0):,.2f}
      </div>
      <h4 style="margin:14px 0 6px 0;">Missing Evidence Flag</h4>
      <div>{missing_chips}</div>
    </div>
    <div class="card">
      <h3 style="margin-top:0;">Required Confirmations for L3</h3>
      <ul class="small muted">{conf_items}</ul>
      <h4 style="margin:14px 0 6px 0;">Conditional Limit Plan (If Confirmed)</h4>
      {plan_html}
    </div>
  </div>

  <div class="card">
    <h3 style="margin-top:0;">Scenario Evaluation Matrix</h3>
    <table>
      <thead><tr><th>Trading Consideration</th><th>Hermes Grade</th><th>Reasoning</th></tr></thead>
      <tbody>{scenario_rows}</tbody>
    </table>
  </div>

  <div class="grid-4">{spec_cards}</div>

  <div class="card">
    <h3 style="margin-top:0;">Exact Section 8 S6 JSON Output</h3>
    <pre class="mono">{raw_json}</pre>
  </div>
</div>
</body>
</html>
"""

