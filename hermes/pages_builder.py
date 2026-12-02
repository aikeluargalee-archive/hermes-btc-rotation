"""Static GitHub Pages site builder (docs/index.html + docs/data/*.json)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes.config_loader import DATA_DIR, PROJECT_ROOT, load_priority_matrix
from hermes.engine.synthesizer import SynthesisBundle
from hermes.scorecard import RotationScorecard


def _bundle_to_web_payload(
    bundle: SynthesisBundle,
    mode: str,
    raw_telemetry: Optional[Dict[str, Any]] = None,
    workflow_url: Optional[str] = None,
) -> Dict[str, Any]:
    out = bundle.output
    return {
        "protocol": "HERMES-BTC-ROTATION PROTOCOL",
        "version": "1.0",
        "mode": mode,
        "workflow_url": workflow_url
        or "https://github.com/aikeluargalee-tech/hermes-btc-rotation/actions/workflows/hermes-pages.yml",
        "schedule_note_myt": "Auto-runs every 4H candle close (00:05, 04:05, 08:05, 12:05, 16:05, 20:05 MYT) + On-Demand",
        "s6": out.to_dict(),
        "guardrail_rule_results": dict(out.guardrail_audit.rule_results),
        "guardrail_warnings": list(out.guardrail_audit.warnings),
        "critical_reference_levels": dict(bundle.critical_reference_levels),
        "raw_metrics": raw_telemetry or {},
        "missing_metrics": list(bundle.missing_metrics),
        "missing_evidence_labels": list(bundle.missing_evidence_labels),
        "news_assessment": asdict(bundle.news_assessment),
        "strategy_assessment": {
            "active_strategy": bundle.strategy_assessment.active_strategy.value,
            "bias_direction": bundle.strategy_assessment.bias_direction.value,
            "anti_collision_cap_applied": bundle.strategy_assessment.anti_collision_cap_applied,
            "max_usdt_deployment_cap_pct": bundle.strategy_assessment.max_usdt_deployment_cap_pct,
            "notes": bundle.strategy_assessment.notes,
        },
        "scenario_evaluations": [asdict(s) for s in bundle.scenario_evaluations],
        "specialists": {pid: pkt.to_dict() for pid, pkt in bundle.specialist_packets.items()},
        "priority_matrix": load_priority_matrix()["feeds"],
    }


def _update_history(history_path: Path, bundle: SynthesisBundle, mode: str, max_entries: int = 90) -> tuple[List[Dict[str, Any]], Optional[str]]:
    history: List[Dict[str, Any]] = []
    if history_path.exists():
        try:
            loaded = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                history = loaded
        except (OSError, json.JSONDecodeError):
            history = []

    previous_alert = history[0].get("alert_level") if history else None
    out = bundle.output
    entry = {
        "timestamp_myt": out.timestamp_myt,
        "mode": mode,
        "spot_price": bundle.critical_reference_levels.get("spot_price"),
        "market_regime": out.market_regime.value,
        "alert_level": out.alert_level.value,
        "active_strategy": out.active_strategy.value,
        "bias_direction": out.bias_direction.value,
        "confidence_score": out.confidence_score,
        "data_completeness_pct": out.data_completeness_pct,
        "execution_decision": out.dashboard_summary.execution_decision,
        "guardrails_passed": out.guardrail_audit.all_10_rules_passed,
    }
    # Avoid duplicating identical timestamp runs
    if not history or history[0].get("timestamp_myt") != entry["timestamp_myt"]:
        history.insert(0, entry)
    else:
        history[0] = entry
    history = history[:max_entries]
    return history, previous_alert


def _build_index_html(
    web_payload: Dict[str, Any],
    history: List[Dict[str, Any]],
    scorecard_payload: Dict[str, Any],
) -> str:
    """
    Build a zero-CDN, responsive, dark/light-switchable static GitHub Pages cockpit.
    Embeds latest data inline so it also opens cleanly via file://, while attempting
    live fetch of ./data/*.json when served over GitHub Pages HTTP(S).
    """
    embedded_bundle = json.dumps(web_payload).replace("</", "<\\/")
    embedded_history = json.dumps(history).replace("</", "<\\/")
    embedded_scorecard = json.dumps(scorecard_payload).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>HERMES-BTC-ROTATION v1.0 — Readiness Dashboard</title>
  <style>
    :root {{
      --bg: #0b0f14;
      --surface: #121821;
      --surface-2: #18212d;
      --border: #253243;
      --text: #e6edf3;
      --muted: #8b9bb0;
      --primary: #4ea1ff;
      --ok: #34d399;
      --warn: #f59e0b;
      --err: #f87171;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
    }}
    [data-theme="light"] {{
      --bg: #f4f6f9;
      --surface: #ffffff;
      --surface-2: #f8fafc;
      --border: #d8e1eb;
      --text: #0f172a;
      --muted: #475569;
      --primary: #1d4ed8;
      --ok: #059669;
      --warn: #b45309;
      --err: #dc2626;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 20px; background: var(--bg); color: var(--text);
      font-family: var(--sans); font-size: 14px; line-height: 1.5;
    }}
    .container {{ max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }}
    .header {{
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 12px; padding-bottom: 14px; border-bottom: 1px solid var(--border);
    }}
    .title {{ font-size: 18px; font-weight: 700; margin: 0; letter-spacing: -0.01em; }}
    .subtitle {{ font-size: 12px; color: var(--muted); margin-top: 2px; font-family: var(--mono); }}
    .btn-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .btn {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 6px 11px; border-radius: 7px; font-size: 12px; font-weight: 600; cursor: pointer;
    }}
    .btn.active {{ background: var(--primary); color: #ffffff; border-color: var(--primary); }}
    .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }}
    .card h2 {{ font-size: 14px; margin: 0 0 10px 0; }}
    .grid-4 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }}
    .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(330px, 1fr)); gap: 16px; }}
    .grid-5 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }}
    .kpi-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }}
    .kpi-val {{ font-family: var(--mono); font-size: 16px; font-weight: 700; margin-top: 4px; }}
    .decision-box {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px;
      border-left: 4px solid var(--warn);
    }}
    .decision-box.ready {{ border-left-color: var(--ok); }}
    .decision-box.veto {{ border-left-color: var(--err); }}
    .decision-title {{ font-size: 20px; font-weight: 800; letter-spacing: -0.01em; margin: 4px 0; }}
    .mono {{ font-family: var(--mono); }}
    .muted {{ color: var(--muted); }}
    .small {{ font-size: 12px; }}
    .ok {{ color: var(--ok); }}
    .warn {{ color: var(--warn); }}
    .err {{ color: var(--err); }}
    .primary {{ color: var(--primary); }}
    .stepper {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }}
    .step {{
      padding: 10px 12px; border-radius: 8px; background: var(--surface); border: 1px solid var(--border);
      opacity: 0.55; font-size: 12px;
    }}
    .step.current {{ opacity: 1; border-color: var(--primary); background: var(--surface-2); }}
    .chip {{
      display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 11px;
      font-family: var(--mono); background: var(--surface-2); border: 1px solid var(--border); margin: 2px 4px 2px 0;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{ color: var(--muted); font-weight: 600; font-size: 11.5px; text-transform: uppercase; }}
    .panel {{ display: none; flex-direction: column; gap: 16px; }}
    .panel.active {{ display: flex; }}
    .input-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 10px; }}
    label.field {{ display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }}
    input[type="number"] {{
      padding: 7px 8px; border-radius: 6px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--text); font-family: var(--mono); font-size: 13px;
    }}
    pre {{
      margin: 0; padding: 12px; border-radius: 8px; background: var(--surface-2);
      border: 1px solid var(--border); overflow-x: auto; font-size: 12px; font-family: var(--mono);
    }}
    .bar-bg {{ height: 6px; border-radius: 999px; background: var(--surface-2); overflow: hidden; margin-top: 6px; }}
    .bar-fill {{ height: 100%; background: var(--primary); }}
  </style>
</head>
<body>
  <div class="container">
    <header class="header">
      <div>
        <h1 class="title">HERMES-BTC-ROTATION PROTOCOL (v1.0)</h1>
        <div id="metaLine" class="subtitle"></div>
        <div id="scheduleLine" class="subtitle" style="margin-top:3px;"></div>
      </div>
      <div class="btn-row">
        <span id="modeBadge" class="chip"></span>
        <button id="copyPacketBtn" class="btn active" title="Copy complete S1-S6 + raw metrics + guardrail packet for Gemini deep analysis">Copy Gemini Packet</button>
        <a id="runWorkflowLink" class="btn" href="https://github.com/aikeluargalee-tech/hermes-btc-rotation/actions/workflows/hermes-pages.yml" target="_blank" rel="noopener" style="text-decoration:none;">&#9654; Run Workflow &#8599;</a>
        <button id="reloadBtn" class="btn" title="Fetch latest published JSON now">&#8635; Reload</button>
        <a class="btn" href="./data/latest_s6.json" target="_blank" style="text-decoration:none;">S6 JSON</a>
        <a class="btn" href="./data/rotation_scorecard.json" target="_blank" style="text-decoration:none;">Scorecard</a>
        <button id="themeBtn" class="btn">Light/Dark</button>
      </div>
    </header>

    <nav class="tabs">
      <button class="btn active" data-tab="overview">1. Readiness Dashboard</button>
      <button class="btn" data-tab="specialists">2. S1–S5 &amp; 12-Feed Matrix</button>
      <button class="btn" data-tab="tools">3. ATR Sizing &amp; Scorecard</button>
      <button class="btn" data-tab="history">4. Audit History &amp; JSON</button>
    </nav>

    <!-- TAB 1: READINESS DASHBOARD -->
    <section id="tab-overview" class="panel active">
      <div id="decisionCard" class="card decision-box">
        <div>
          <div class="kpi-label">S6 Chief Synthesizer Execution Decision</div>
          <div id="execDecision" class="decision-title"></div>
          <div id="rotStatus" class="small muted"></div>
        </div>
        <div style="text-align:right;">
          <div class="kpi-label">10-Guardrail Audit</div>
          <div id="guardrailBadge" class="kpi-val"></div>
        </div>
      </div>

      <div class="grid-4">
        <div class="card">
          <div class="kpi-label">Market Regime (S2)</div>
          <div id="kpiRegime" class="kpi-val"></div>
          <div id="kpiStrategy" class="small muted mono" style="margin-top:4px;"></div>
        </div>
        <div class="card">
          <div class="kpi-label">Alert State</div>
          <div id="kpiAlert" class="kpi-val"></div>
          <div id="kpiBias" class="small muted mono" style="margin-top:4px;"></div>
        </div>
        <div class="card">
          <div class="kpi-label">Conviction / Confidence</div>
          <div id="kpiConf" class="kpi-val"></div>
          <div class="bar-bg"><div id="barConf" class="bar-fill"></div></div>
        </div>
        <div class="card">
          <div class="kpi-label">Data Completeness (12 Feeds)</div>
          <div id="kpiComp" class="kpi-val"></div>
          <div class="bar-bg"><div id="barComp" class="bar-fill"></div></div>
        </div>
      </div>

      <div class="stepper">
        <div id="st-L0" class="step"><div class="mono" style="font-weight:700;">L0: STAND_DOWN</div><div class="muted">No clean setup / chop</div></div>
        <div id="st-L1" class="step"><div class="mono" style="font-weight:700;">L1: WATCHLIST_ALERT</div><div class="muted">Approaching zone (NOT execution)</div></div>
        <div id="st-L2" class="step"><div class="mono" style="font-weight:700;">L2: DEVELOPING</div><div class="muted">Trigger active; await gates</div></div>
        <div id="st-L3" class="step"><div class="mono" style="font-weight:700;">L3: EXECUTION_READY</div><div class="muted">All gates + 10 rules cleared</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h2>Structural Price Ladder &amp; Liquidity Firewall</h2>
          <div id="svgLadderWrap"></div>
          <div class="grid-2" style="margin-top:12px; gap:10px;">
            <div style="padding:10px; border-radius:8px; background:var(--surface-2); border:1px solid var(--border);">
              <div class="small primary" style="font-weight:700;">Visible Resting Order Book (L2)</div>
              <div id="fwOb" class="small mono muted" style="margin-top:4px;"></div>
            </div>
            <div style="padding:10px; border-radius:8px; background:var(--surface-2); border:1px solid var(--border);">
              <div class="small warn" style="font-weight:700;">Estimated Liquidations (ESTIMATE_ONLY)</div>
              <div id="fwLiq" class="small mono muted" style="margin-top:4px;"></div>
            </div>
          </div>
        </div>

        <div style="display:flex; flex-direction:column; gap:16px;">
          <div class="card">
            <h2>Required Confirmations for L3</h2>
            <ul id="reqConfs" class="small muted" style="margin:0; padding-left:18px;"></ul>
          </div>
          <div class="card">
            <h2>Conditional Limit Plan (If L3 Confirmed)</h2>
            <div id="limitPlan" class="small mono"></div>
          </div>
          <div class="card">
            <h2>Missing Evidence Flag &amp; News-Reaction Filter</h2>
            <div id="missingChips"></div>
            <div id="newsLine" class="small muted mono" style="margin-top:10px; padding-top:8px; border-top:1px solid var(--border);"></div>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>Scenario Evaluation Matrix</h2>
        <div style="overflow-x:auto;">
          <table>
            <thead><tr><th>Trading Consideration</th><th>Hermes Grade</th><th>Reasoning</th></tr></thead>
            <tbody id="scenarioBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- TAB 2: S1-S5 SPECIALISTS & 12 FEEDS -->
    <section id="tab-specialists" class="panel">
      <div id="specGrid" class="grid-5"></div>
      <div class="card">
        <h2>Master Data Priority Matrix (12 Ranked Feeds)</h2>
        <div style="overflow-x:auto;">
          <table>
            <thead><tr><th>Rank</th><th>Feed</th><th>Importance</th><th>Owner</th><th>Status</th><th>Decision Question</th></tr></thead>
            <tbody id="feedMatrixBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- TAB 3: ATR SIZING & ROTATION SCORECARD -->
    <section id="tab-tools" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2>ATR-Adjusted Position Sizer (0.25%–0.50% Risk)</h2>
          <div class="input-grid">
            <label class="field">Equity ($)<input id="szEq" type="number" value="10000" /></label>
            <label class="field">Risk %<input id="szRisk" type="number" step="0.05" value="0.50" /></label>
            <label class="field">Entry ($)<input id="szEntry" type="number" step="100" value="61500" /></label>
            <label class="field">Inval ($)<input id="szInval" type="number" step="100" value="63500" /></label>
            <label class="field">1D ATR ($)<input id="szAtr" type="number" step="50" value="2825.75" /></label>
            <label class="field">Target ($)<input id="szTarget" type="number" step="100" value="55000" /></label>
          </div>
          <div id="szOut" class="small mono" style="margin-top:12px; padding:12px; border-radius:8px; background:var(--surface-2); border:1px solid var(--border);"></div>
        </div>

        <div class="card">
          <h2>Fee-Adjusted BTC Rotation Simulator (0.10% × 2 Legs)</h2>
          <div class="input-grid">
            <label class="field">BTC Sold<input id="rotBtc" type="number" step="0.01" value="0.10" /></label>
            <label class="field">Sell Price ($)<input id="rotSell" type="number" step="500" value="65000" /></label>
            <label class="field">Buyback ($)<input id="rotBuy" type="number" step="500" value="60000" /></label>
            <label class="field">Fee % / Leg<input id="rotFee" type="number" step="0.01" value="0.10" /></label>
          </div>
          <div id="rotOut" class="small mono" style="margin-top:12px; padding:12px; border-radius:8px; background:var(--surface-2); border:1px solid var(--border);"></div>
        </div>
      </div>

      <div class="card">
        <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:10px;">
          <h2 style="margin:0;">BTC/USDT Rotation Scorecard (Benchmarked vs. Passive HODL)</h2>
          <span id="scSummaryBadge" class="chip ok"></span>
        </div>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr><th>ID</th><th>Strategy</th><th>Sold BTC</th><th>Sell $</th><th>Buy $</th><th>Net Δ BTC</th><th>Accret %</th><th>vs HODL</th><th>Notes</th></tr>
            </thead>
            <tbody id="scorecardBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- TAB 4: AUDIT HISTORY & EXACT S6 JSON -->
    <section id="tab-history" class="panel">
      <div class="card">
        <h2>GitHub Actions Run History Audit Log (Last 90 Runs)</h2>
        <div style="overflow-x:auto;">
          <table>
            <thead><tr><th>Timestamp (MYT)</th><th>Mode</th><th>Spot $</th><th>Regime</th><th>Alert Level</th><th>Conf / Comp</th><th>Decision</th></tr></thead>
            <tbody id="historyBody"></tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <h2>Exact Section 8 S6_HERMES_DESK JSON Contract</h2>
        <pre id="rawJson"></pre>
      </div>
    </section>
  </div>

  <script>
    const FALLBACK_BUNDLE = {embedded_bundle};
    const FALLBACK_HISTORY = {embedded_history};
    const FALLBACK_SCORECARD = {embedded_scorecard};
    let CURRENT_BUNDLE = FALLBACK_BUNDLE;
    let CURRENT_HISTORY = FALLBACK_HISTORY;
    let CURRENT_SCORECARD = FALLBACK_SCORECARD;

    function buildGeminiVerificationPacket() {{
      const b = CURRENT_BUNDLE || FALLBACK_BUNDLE;
      const sc = CURRENT_SCORECARD || FALLBACK_SCORECARD;
      const packet = {{
        protocol: "HERMES-BTC-ROTATION PROTOCOL (v1.0)",
        exported_from: location.href,
        snapshot_timestamp_myt: b.s6 ? b.s6.timestamp_myt : null,
        mode: b.mode,
        s6_synthesizer_output: b.s6,
        guardrail_rule_results: b.guardrail_rule_results,
        guardrail_warnings: b.guardrail_warnings,
        critical_reference_levels: b.critical_reference_levels,
        raw_available_metrics: b.raw_metrics,
        missing_metrics: b.missing_metrics,
        missing_evidence_labels: b.missing_evidence_labels,
        news_reaction_assessment: b.news_assessment,
        strategy_assessment: b.strategy_assessment,
        scenario_evaluations: b.scenario_evaluations,
        specialist_packets_s1_to_s5: b.specialists,
        rotation_scorecard_summary: sc ? sc.summary : null
      }};
      return [
        "Analyze and cross-audit this live HERMES-BTC-ROTATION (v1.0) BTC/USDT Spot telemetry packet against the 10 Permanent Desk Guardrails, Strategy A/B rules, Liquidity Firewall, and Section 8 JSON schemas.",
        "Highlight any hidden risks, missing-evidence blind spots, key levels to watch, and whether the current WAIT / alert level is justified:",
        "",
        "```json",
        JSON.stringify(packet, null, 2),
        "```"
      ].join("\\n");
    }}

    async function copyGeminiPacket() {{
      const text = buildGeminiVerificationPacket();
      const btn = document.getElementById("copyPacketBtn");
      try {{
        await navigator.clipboard.writeText(text);
      }} catch (_err) {{
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }}
      const prev = btn.textContent;
      btn.textContent = "✓ Copied Gemini Packet!";
      setTimeout(() => {{ btn.textContent = prev; }}, 2200);
    }}

    function fetchFreshData() {{
      if (!location.protocol.startsWith("http")) return;
      const q = "?t=" + Date.now();
      Promise.all([
        fetch("./data/latest_bundle.json" + q, {{ cache: "no-store" }}).then(r => r.ok ? r.json() : CURRENT_BUNDLE).catch(() => CURRENT_BUNDLE),
        fetch("./data/history.json" + q, {{ cache: "no-store" }}).then(r => r.ok ? r.json() : CURRENT_HISTORY).catch(() => CURRENT_HISTORY),
        fetch("./data/rotation_scorecard.json" + q, {{ cache: "no-store" }}).then(r => r.ok ? r.json() : CURRENT_SCORECARD).catch(() => CURRENT_SCORECARD),
      ]).then(([b, h, s]) => renderAll(b, h, s));
    }}

    function fmtUsd(v) {{
      if (v === null || v === undefined || isNaN(v)) return "N/A";
      return "$" + Number(v).toLocaleString(undefined, {{ maximumFractionDigits: 2 }});
    }}

    function renderSvgLadder(refs) {{
      const spot = Number(refs.spot_price || 60000);
      const sup = Number(refs.range_4h_support || spot * 0.95);
      const res = Number(refs.range_4h_resistance || spot * 1.03);
      const ema21 = Number(refs.daily_ema21 || spot * 1.05);
      const ma = refs.major_daily_ma_zone || [spot * 1.1, spot * 1.12];
      const vals = [spot, sup, res, ema21, Number(ma[0]), Number(ma[1])].filter(x => x > 0);
      const minP = Math.min(...vals) * 0.985;
      const maxP = Math.max(...vals) * 1.015;
      const yOf = (p) => Math.round(205 - ((p - minP) / Math.max(1, maxP - minP)) * 175);

      const rows = [
        {{ p: Number(ma[1]), label: `Major Daily MA Zone (${{fmtUsd(ma[0])}}–${{fmtUsd(ma[1])}})`, color: "var(--muted)", dash: "4 4" }},
        {{ p: ema21, label: `Daily EMA21 (${{fmtUsd(ema21)}})`, color: "var(--err)", dash: "4 4" }},
        {{ p: res, label: `4H Resistance (${{fmtUsd(res)}})`, color: "var(--warn)", dash: "4 4" }},
        {{ p: spot, label: `Spot Reference (${{fmtUsd(spot)}})`, color: "var(--primary)", dash: "" }},
        {{ p: sup, label: `4H Support (${{fmtUsd(sup)}})`, color: "var(--ok)", dash: "4 4" }}
      ];
      const lines = rows.map(r => {{
        const y = yOf(r.p);
        return `
          <line x1="12" y1="${{y}}" x2="548" y2="${{y}}" stroke="${{r.color}}" stroke-width="${{r.dash ? 1.5 : 2.5}}" stroke-dasharray="${{r.dash}}" />
          <text x="16" y="${{y - 5}}" fill="${{r.color}}" font-family="ui-monospace, monospace" font-size="11.5" font-weight="${{r.dash ? 500 : 700}}">${{r.label}}</text>
        `;
      }}).join("");
      document.getElementById("svgLadderWrap").innerHTML = `
        <svg viewBox="0 0 560 225" width="100%" style="background:var(--surface-2); border:1px solid var(--border); border-radius:8px; display:block;">
          ${{lines}}
        </svg>
      `;
    }}

    function renderAll(bundle, history, scorecard) {{
      CURRENT_BUNDLE = bundle;
      CURRENT_HISTORY = history;
      CURRENT_SCORECARD = scorecard;
      const s6 = bundle.s6;
      const refs = bundle.critical_reference_levels || {{}};
      document.getElementById("metaLine").textContent = `Updated (MYT): ${{s6.timestamp_myt}} • Pair: BTC/USDT Spot Only (0x Leverage) • 1D ATR: ${{fmtUsd(refs.atr_1d_usd)}}`;
      document.getElementById("scheduleLine").textContent = `${{bundle.schedule_note_myt || "Auto-runs every 4H candle close (00:05 / 04:05 / 08:05 / 12:05 / 16:05 / 20:05 MYT) + On-Demand"}} • Tab auto-checks every 5m`;
      if (bundle.workflow_url) {{
        document.getElementById("runWorkflowLink").href = bundle.workflow_url;
      }}
      document.getElementById("modeBadge").textContent = `MODE: ${{(bundle.mode || "live").toUpperCase()}}`;
      document.getElementById("execDecision").textContent = s6.dashboard_summary.execution_decision;
      document.getElementById("rotStatus").textContent = `${{s6.dashboard_summary.short_rotation_status}} | ${{s6.dashboard_summary.buyback_status}}`;

      const dc = document.getElementById("decisionCard");
      dc.className = "card decision-box " + (!s6.guardrail_audit.all_10_rules_passed ? "veto" : (s6.alert_level === "L3_EXECUTION_READY" ? "ready" : ""));

      const gb = document.getElementById("guardrailBadge");
      gb.textContent = s6.guardrail_audit.all_10_rules_passed ? "ALL 10 PASSED" : "VETOED";
      gb.className = "kpi-val " + (s6.guardrail_audit.all_10_rules_passed ? "ok" : "err");

      document.getElementById("kpiRegime").textContent = s6.market_regime;
      document.getElementById("kpiStrategy").textContent = s6.active_strategy;
      document.getElementById("kpiAlert").textContent = s6.alert_level;
      document.getElementById("kpiBias").textContent = s6.bias_direction;
      document.getElementById("kpiConf").textContent = `${{s6.confidence_score}} / 100`;
      document.getElementById("barConf").style.width = `${{s6.confidence_score}}%`;
      document.getElementById("kpiComp").textContent = `${{s6.data_completeness_pct}}%`;
      document.getElementById("barComp").style.width = `${{s6.data_completeness_pct}}%`;

      ["L0", "L1", "L2", "L3"].forEach(l => {{
        document.getElementById("st-" + l).classList.toggle("current", s6.alert_level.startsWith(l));
      }});

      renderSvgLadder(refs);

      const s1 = (bundle.specialists || {{}}).S1_MICRO_FLOW || {{}};
      const liqCtx = s1.separated_liquidity_context || {{ visible_orderbook_zones: [], estimated_liquidation_clusters: [] }};
      document.getElementById("fwOb").innerHTML = liqCtx.visible_orderbook_zones.length
        ? liqCtx.visible_orderbook_zones.map(z => `${{z.side}} ${{fmtUsd(z.price_zone[0])}}–${{fmtUsd(z.price_zone[1])}} (${{z.strength}})`).join("<br>")
        : "No resting walls / feed offline";
      document.getElementById("fwLiq").innerHTML = liqCtx.estimated_liquidation_clusters.length
        ? liqCtx.estimated_liquidation_clusters.map(c => `${{c.side}} ${{fmtUsd(c.price_zone[0])}}–${{fmtUsd(c.price_zone[1])}} [${{c.confidence}}]`).join("<br>")
        : "Liquidation heatmap offline (paid CoinGlass v4 key optional)";

      document.getElementById("reqConfs").innerHTML = (s6.required_confirmations_for_L3 || []).length
        ? s6.required_confirmations_for_L3.map(x => `<li>${{x}}</li>`).join("")
        : "<li>All L3 confirmation gates cleared.</li>";

      const p = s6.proposed_limit_plan_if_confirmed;
      document.getElementById("limitPlan").innerHTML = p ? `
        <div>Action: <b>${{p.action}}</b></div>
        <div>Zone: ${{fmtUsd(p.zone_usd[0])}} – ${{fmtUsd(p.zone_usd[1])}} | Invalidation: ${{fmtUsd(p.invalidation_usd)}}</div>
        <div>Core BTC Protected: <b class="ok">${{p.core_btc_protected}}</b> | ≥ 2:1 R:R: <b class="${{p.min_rr_check_passed ? 'ok' : 'err'}}">${{p.min_rr_check_passed}}</b></div>
      ` : `<span class="muted">No conditional limit plan active (STAND_DOWN).</span>`;

      document.getElementById("missingChips").innerHTML = (bundle.missing_evidence_labels || []).length
        ? bundle.missing_evidence_labels.map(m => `<span class="chip warn">! ${{m}}</span>`).join("")
        : `<span class="chip ok">All 12 Master Priority feeds online</span>`;

      const na = bundle.news_assessment || {{}};
      document.getElementById("newsLine").textContent = `News-Reaction Filter: ${{na.classification || "CLEAR"}} — ${{na.reason || ""}}`;

      document.getElementById("scenarioBody").innerHTML = (bundle.scenario_evaluations || []).map(sc => `
        <tr>
          <td style="font-weight:600;">${{sc.consideration}}</td>
          <td class="mono" style="font-weight:700;">${{sc.grade}}</td>
          <td class="muted">${{sc.reasoning}}</td>
        </tr>
      `).join("");

      // Specialists
      const specs = bundle.specialists || {{}};
      document.getElementById("specGrid").innerHTML = Object.entries(specs).map(([pid, pkt]) => `
        <div class="card">
          <div class="mono primary" style="font-weight:700; font-size:12.5px;">${{pid}}</div>
          <div class="small mono muted" style="margin:4px 0;">${{pkt.data_freshness_status}} • ${{pkt.directional_bias}} • ${{pkt.signal_strength_0_to_100}}/100</div>
          <div class="small muted">${{(pkt.state_changes_detected || []).length ? pkt.state_changes_detected.map(c => `Δ ${{c.metric}}: ${{c.current_state}}`).join("<br>") : "No major state change"}}</div>
        </div>
      `).join("");

      const missingSet = new Set(bundle.missing_metrics || []);
      document.getElementById("feedMatrixBody").innerHTML = (bundle.priority_matrix || []).map(f => {{
        const off = missingSet.has(f.metric_id);
        return `
          <tr>
            <td class="mono">#${{f.rank}}</td>
            <td style="font-weight:600;">${{f.name}}</td>
            <td class="mono">${{f.importance}}</td>
            <td class="mono">${{f.specialist}}</td>
            <td class="mono ${{off ? 'warn' : 'ok'}}" style="font-weight:700;">${{off ? 'MISSING' : 'LIVE'}}</td>
            <td class="muted">${{f.decision_question}}</td>
          </tr>
        `;
      }}).join("");

      // Pre-fill sizer defaults from live levels
      if (refs.range_4h_resistance) document.getElementById("szEntry").value = Math.round(refs.range_4h_resistance);
      if (refs.daily_ema21) document.getElementById("szInval").value = Math.round(refs.daily_ema21);
      if (refs.atr_1d_usd) document.getElementById("szAtr").value = Number(refs.atr_1d_usd).toFixed(2);
      if (refs.range_4h_support) document.getElementById("szTarget").value = Math.round(refs.range_4h_support * 0.96);
      recalcSizer();
      recalcRot();

      // Scorecard
      const scSum = (scorecard && scorecard.summary) || {{}};
      document.getElementById("scSummaryBadge").textContent = scSum.current_portfolio_btc
        ? `BTC: ${{Number(scSum.current_portfolio_btc).toFixed(6)}} (${{Number(scSum.vs_hodl_outperformance_pct || 0) >= 0 ? "+" : ""}}${{Number(scSum.vs_hodl_outperformance_pct || 0).toFixed(2)}}% vs HODL)`
        : "No completed rotations logged yet";
      const rots = (scorecard && scorecard.rotations) || [];
      document.getElementById("scorecardBody").innerHTML = rots.length ? rots.map(r => `
        <tr class="mono">
          <td>${{r.rotation_id}}</td>
          <td>${{r.strategy_tag}}</td>
          <td>${{Number(r.btc_sold).toFixed(4)}}</td>
          <td>${{fmtUsd(r.avg_sell_price)}}</td>
          <td>${{r.avg_buy_price ? fmtUsd(r.avg_buy_price) : "OPEN"}}</td>
          <td class="${{(r.net_btc_delta || 0) >= 0 ? 'ok' : 'err'}}">${{r.net_btc_delta !== null ? (r.net_btc_delta >= 0 ? "+" : "") + Number(r.net_btc_delta).toFixed(6) : "OPEN"}}</td>
          <td>${{r.btc_accretion_pct !== null ? Number(r.btc_accretion_pct).toFixed(2) + "%" : "OPEN"}}</td>
          <td>${{r.vs_hodl_btc_benchmark ? Number(r.vs_hodl_btc_benchmark).toFixed(4) + "x" : "OPEN"}}</td>
          <td class="muted">${{r.fill_quality_note || ""}}</td>
        </tr>
      `).join("") : `<tr><td colspan="9" class="muted">No rotations recorded yet. Use <code>python -m hermes.cli scorecard record ...</code> to log completed BTC → USDT → BTC cycles.</td></tr>`;

      // History
      document.getElementById("historyBody").innerHTML = (history || []).map(h => `
        <tr class="mono">
          <td>${{h.timestamp_myt}}</td>
          <td>${{h.mode}}</td>
          <td>${{fmtUsd(h.spot_price)}}</td>
          <td>${{h.market_regime}}</td>
          <td>${{h.alert_level}}</td>
          <td>${{h.confidence_score}} / ${{h.data_completeness_pct}}%</td>
          <td class="muted">${{h.execution_decision}}</td>
        </tr>
      `).join("");

      document.getElementById("rawJson").textContent = JSON.stringify(s6, null, 2);
    }}

    function recalcSizer() {{
      const eq = parseFloat(document.getElementById("szEq").value) || 10000;
      const risk = (parseFloat(document.getElementById("szRisk").value) || 0.5) / 100;
      const entry = parseFloat(document.getElementById("szEntry").value) || 61500;
      const inval = parseFloat(document.getElementById("szInval").value) || 63500;
      const atr = parseFloat(document.getElementById("szAtr").value) || 0;
      const target = parseFloat(document.getElementById("szTarget").value) || 55000;
      const sign = inval > entry ? 1 : -1;
      const buffered = inval + sign * 0.25 * atr;
      const dist = Math.abs(entry - buffered);
      const maxLoss = eq * risk;
      const btc = dist > 0 ? maxLoss / dist : 0;
      const rr = dist > 0 ? Math.abs(target - entry) / dist : 0;
      document.getElementById("szOut").innerHTML = `
        Max Planned Loss: <b>$${{maxLoss.toFixed(2)}}</b><br>
        ATR-Buffered Invalidation (0.25×ATR): <b>$${{buffered.toFixed(2)}}</b> (Stop Dist: $${{dist.toFixed(2)}})<br>
        Position Size: <b class="primary">${{btc.toFixed(6)}} BTC</b> ($${{(btc*entry).toFixed(2)}} notional)<br>
        Reward : Risk = <b class="${{rr >= 2 ? 'ok' : 'err'}}">${{rr.toFixed(2)}}:1</b> (${{rr >= 2 ? 'PASSES >= 2:1 floor' : 'BELOW 2:1 floor'}})
      `;
    }}

    function recalcRot() {{
      const btc = parseFloat(document.getElementById("rotBtc").value) || 0.1;
      const sell = parseFloat(document.getElementById("rotSell").value) || 65000;
      const buy = parseFloat(document.getElementById("rotBuy").value) || 60000;
      const fee = (parseFloat(document.getElementById("rotFee").value) || 0.1) / 100;
      const usdtNet = btc * sell * (1 - fee);
      const btcNet = (usdtNet / buy) * (1 - fee);
      const delta = btcNet - btc;
      const pct = (delta / btc) * 100;
      const be = sell * (1 - fee) * (1 - fee);
      document.getElementById("rotOut").innerHTML = `
        Net USDT Proceeds: <b>$${{usdtNet.toFixed(2)}}</b> | Fee Breakeven Buy: <b>$${{be.toFixed(2)}}</b><br>
        Net BTC Repurchased: <b>${{btcNet.toFixed(6)}} BTC</b><br>
        Net BTC Δ vs HODL: <b class="${{delta >= 0 ? 'ok' : 'err'}}">${{delta >= 0 ? '+' : ''}}${{delta.toFixed(6)}} BTC (${{pct >= 0 ? '+' : ''}}${{pct.toFixed(2)}}%)</b>
      `;
    }}

    document.querySelectorAll(".tabs .btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll(".tabs .btn").forEach(b => b.classList.remove("active"));
        document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
      }});
    }});
    document.getElementById("themeBtn").addEventListener("click", () => {{
      const root = document.documentElement;
      root.setAttribute("data-theme", root.getAttribute("data-theme") === "dark" ? "light" : "dark");
    }});
    ["szEq", "szRisk", "szEntry", "szInval", "szAtr", "szTarget"].forEach(id => document.getElementById(id).addEventListener("input", recalcSizer));
    ["rotBtc", "rotSell", "rotBuy", "rotFee"].forEach(id => document.getElementById(id).addEventListener("input", recalcRot));

    document.getElementById("copyPacketBtn").addEventListener("click", copyGeminiPacket);
    document.getElementById("reloadBtn").addEventListener("click", () => {{
      const btn = document.getElementById("reloadBtn");
      btn.textContent = "↻ Refreshing...";
      fetchFreshData();
      setTimeout(() => {{ btn.textContent = "↻ Reload"; }}, 1000);
    }});

    // Render embedded snapshot immediately, then attempt fresh JSON fetch when hosted on GitHub Pages
    renderAll(FALLBACK_BUNDLE, FALLBACK_HISTORY, FALLBACK_SCORECARD);
    fetchFreshData();
    // Lightweight silent auto-check every 5 minutes so an open tab picks up each 4H Actions deploy
    if (location.protocol.startsWith("http")) {{
      setInterval(fetchFreshData, 5 * 60 * 1000);
    }}
  </script>
</body>
</html>
"""


def build_github_pages_site(
    bundle: SynthesisBundle,
    mode: str = "live",
    docs_dir: Optional[Path] = None,
    scorecard_path: Optional[Path] = None,
    raw_telemetry: Optional[Dict[str, Any]] = None,
    workflow_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate docs/index.html, docs/data/*.json, and docs/.nojekyll for GitHub Pages."""
    out_docs = Path(docs_dir) if docs_dir else (PROJECT_ROOT / "docs")
    data_out = out_docs / "data"
    data_out.mkdir(parents=True, exist_ok=True)

    # 1. Export .nojekyll
    (out_docs / ".nojekyll").write_text("", encoding="utf-8")

    # 2. Export latest_s6.json & latest_bundle.json
    web_payload = _bundle_to_web_payload(
        bundle, mode=mode, raw_telemetry=raw_telemetry, workflow_url=workflow_url
    )
    (data_out / "latest_s6.json").write_text(
        json.dumps(bundle.output.to_dict(), indent=2), encoding="utf-8"
    )
    (data_out / "latest_bundle.json").write_text(
        json.dumps(web_payload, indent=2), encoding="utf-8"
    )

    # 3. Update rolling history.json
    history_path = data_out / "history.json"
    history, previous_alert = _update_history(history_path, bundle, mode=mode)
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    # 4. Sync Rotation Scorecard
    sc_src = Path(scorecard_path) if scorecard_path else (DATA_DIR / "rotation_scorecard.json")
    sc = RotationScorecard(sc_src, initial_hodl_btc_baseline=1.0)
    scorecard_payload = {
        "protocol_version": "1.0",
        "initial_hodl_btc_baseline": sc.initial_hodl_btc_baseline,
        "summary": sc.summary(),
        "rotations": [asdict(r) for r in sc.records],
    }
    (data_out / "rotation_scorecard.json").write_text(
        json.dumps(scorecard_payload, indent=2), encoding="utf-8"
    )

    # 5. Render static docs/index.html
    index_html = _build_index_html(web_payload, history, scorecard_payload)
    (out_docs / "index.html").write_text(index_html, encoding="utf-8")

    return {
        "docs_dir": str(out_docs.resolve()),
        "index_html": str((out_docs / "index.html").resolve()),
        "previous_alert_level": previous_alert,
        "current_alert_level": bundle.output.alert_level.value,
        "history_count": len(history),
    }
