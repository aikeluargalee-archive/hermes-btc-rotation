"""Optional state-change webhook notifier (Telegram / Discord) — fires ONLY on alert transitions."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Dict, Optional

from hermes.engine.synthesizer import SynthesisBundle


def format_alert_message(
    bundle: SynthesisBundle,
    previous_alert_level: Optional[str],
    pages_url: Optional[str] = None,
) -> str:
    out = bundle.output
    refs = bundle.critical_reference_levels
    spot = refs.get("spot_price")
    spot_str = f"${float(spot):,.2f}" if spot is not None else "N/A"
    prev_str = previous_alert_level or "INIT"

    lines = [
        f"HERMES-BTC-ROTATION v1.0 — ALERT CHANGE ({prev_str} -> {out.alert_level.value})",
        f"Time (MYT): {out.timestamp_myt}",
        f"Decision: {out.dashboard_summary.execution_decision}",
        f"Regime: {out.market_regime.value} | Strategy: {out.active_strategy.value} | Bias: {out.bias_direction.value}",
        f"Spot: {spot_str} | Confidence: {out.confidence_score}/100 | Completeness: {out.data_completeness_pct}%",
        f"Guardrails: {'ALL 10 PASSED' if out.guardrail_audit.all_10_rules_passed else 'VETO: ' + str(out.guardrail_audit.veto_reason)}",
    ]
    if out.required_confirmations_for_L3:
        lines.append("Open L3 Gates: " + " | ".join(out.required_confirmations_for_L3[:3]))
    if pages_url:
        lines.append(f"Dashboard: {pages_url}")
    return "\n".join(lines)


def _post_json(url: str, payload: Dict) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "User-Agent": "Hermes-BTC-Rotation/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def notify_if_changed(
    bundle: SynthesisBundle,
    previous_alert_level: Optional[str],
    force: bool = False,
    pages_url: Optional[str] = None,
) -> Dict[str, bool]:
    """
    Quiet-by-default notifier: sends Telegram/Discord alert ONLY when alert_level changes
    (or force=True). Returns delivery flags without raising on network errors.
    """
    curr_level = bundle.output.alert_level.value
    changed = previous_alert_level is not None and previous_alert_level != curr_level
    if not changed and not force:
        return {"notified": False, "telegram": False, "discord": False}

    msg = format_alert_message(bundle, previous_alert_level, pages_url=pages_url)
    sent_tg = False
    sent_dc = False

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        sent_tg = _post_json(
            f"https://api.telegram.org/bot{tg_token}/sendMessage",
            {"chat_id": tg_chat, "text": msg},
        )

    dc_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if dc_url:
        sent_dc = _post_json(dc_url, {"content": f"```\n{msg}\n```"})

    return {"notified": sent_tg or sent_dc, "telegram": sent_tg, "discord": sent_dc}
