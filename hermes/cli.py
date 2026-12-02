"""CLI entrypoint for Hermes-BTC-Rotation Protocol (v1.0)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Optional

from hermes.config_loader import DATA_DIR, FIXTURES_DIR, load_json
from hermes.dashboard import render_dashboard_html, render_dashboard_markdown, render_dashboard_text
from hermes.engine.risk_sizing import calculate_atr_position_size, simulate_rotation_accretion
from hermes.engine.synthesizer import HermesDeskSynthesizer
from hermes.live_runner import collect_live_telemetry, load_calibration_telemetry
from hermes.notifier import notify_if_changed
from hermes.pages_builder import build_github_pages_site
from hermes.scorecard import RotationScorecard


def cmd_calibrate(args: argparse.Namespace) -> int:
    fixture_path = Path(args.fixture) if args.fixture else FIXTURES_DIR / "dec2_calibration_snapshot.json"
    telemetry = load_json(fixture_path)
    synth = HermesDeskSynthesizer()
    bundle = synth.synthesize(telemetry)

    if args.format == "json":
        content = json.dumps(bundle.output.to_dict(), indent=2)
    elif args.format == "markdown":
        content = render_dashboard_markdown(bundle)
    elif args.format == "html":
        content = render_dashboard_html(bundle)
    else:
        content = render_dashboard_text(bundle)
        if args.show_json:
            content += "\n\n--- EXACT SECTION 8 S6 JSON CONTRACT ---\n" + json.dumps(bundle.output.to_dict(), indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Wrote {args.format} output to {out_path.resolve()}")
    else:
        print(content)
    return 0


def cmd_size(args: argparse.Namespace) -> int:
    plan = calculate_atr_position_size(
        account_equity_usd=args.equity,
        entry_price=args.entry,
        structural_invalidation_price=args.invalidation,
        risk_pct=args.risk_pct,
        atr_1d_usd=args.atr,
        atr_buffer_fraction=args.atr_buffer,
        target_price=args.target,
    )
    print(json.dumps(plan.__dict__, indent=2))
    return 0


def cmd_sim_rotation(args: argparse.Namespace) -> int:
    sim = simulate_rotation_accretion(
        btc_sold=args.btc,
        sell_price=args.sell_price,
        buy_price=args.buy_price,
        sell_fee_rate=args.fee,
        buy_fee_rate=args.fee,
    )
    print(json.dumps(sim.__dict__, indent=2))
    return 0


def cmd_scorecard(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger) if args.ledger else DATA_DIR / "rotation_scorecard.json"
    sc = RotationScorecard(ledger_path, initial_hodl_btc_baseline=args.hodl_baseline)
    if args.sc_action == "record":
        rec = sc.record_completed_rotation(
            btc_sold=args.btc,
            avg_sell_price=args.sell_price,
            avg_buy_price=args.buy_price,
            strategy_tag=args.strategy,
            regime_at_entry=args.regime,
            sell_fee_rate=args.fee,
            buy_fee_rate=args.fee,
            sell_fee_type=args.fee_type,
            buy_fee_type=args.fee_type,
            fill_quality_note=args.note,
        )
        sc.save()
        print(f"Recorded {rec.rotation_id}: Net BTC delta = {rec.net_btc_delta:+.6f} BTC ({rec.btc_accretion_pct:+.2f}%)")
    print(sc.render_table())
    return 0


def cmd_build_pages(args: argparse.Namespace) -> int:
    mode = args.mode
    if mode == "live":
        telemetry = collect_live_telemetry()
    else:
        fixture_path = Path(args.fixture) if args.fixture else None
        telemetry = load_calibration_telemetry(fixture_path)

    synth = HermesDeskSynthesizer()
    bundle = synth.synthesize(telemetry)
    result = build_github_pages_site(
        bundle=bundle,
        mode=mode,
        docs_dir=Path(args.docs_dir) if args.docs_dir else None,
        scorecard_path=Path(args.ledger) if args.ledger else None,
        raw_telemetry=telemetry,
        workflow_url=args.workflow_url,
    )
    notify_res = notify_if_changed(
        bundle=bundle,
        previous_alert_level=result["previous_alert_level"],
        force=args.force_notify,
        pages_url=args.pages_url,
    )
    print(
        json.dumps(
            {
                **result,
                "execution_decision": bundle.output.dashboard_summary.execution_decision,
                "market_regime": bundle.output.market_regime.value,
                "data_completeness_pct": bundle.output.data_completeness_pct,
                "notifications": notify_res,
            },
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hermes", description="HERMES-BTC-ROTATION PROTOCOL (v1.0) CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_cal = sub.add_parser("calibrate", help="Run dry-run synthesis & Readiness Dashboard on a snapshot fixture")
    p_cal.add_argument("--fixture", type=str, default=None, help="Path to snapshot JSON (default: 2 Dec fixture)")
    p_cal.add_argument("--format", choices=["text", "markdown", "json", "html"], default="text")
    p_cal.add_argument("--out", type=str, default=None, help="Optional file path to write output (e.g. dashboard.html)")
    p_cal.add_argument("--show-json", action="store_true", help="Also print raw Section 8 S6 JSON")
    p_cal.set_defaults(func=cmd_calibrate)

    p_size = sub.add_parser("size", help="Calculate ATR-adjusted BTC position size")
    p_size.add_argument("--equity", type=float, required=True)
    p_size.add_argument("--entry", type=float, required=True)
    p_size.add_argument("--invalidation", type=float, required=True)
    p_size.add_argument("--risk-pct", type=float, default=0.005)
    p_size.add_argument("--atr", type=float, default=0.0)
    p_size.add_argument("--atr-buffer", type=float, default=0.0)
    p_size.add_argument("--target", type=float, default=None)
    p_size.set_defaults(func=cmd_size)

    p_sim = sub.add_parser("sim-rotation", help="Simulate fee-adjusted BTC -> USDT -> BTC accretion")
    p_sim.add_argument("--btc", type=float, required=True)
    p_sim.add_argument("--sell-price", type=float, required=True)
    p_sim.add_argument("--buy-price", type=float, required=True)
    p_sim.add_argument("--fee", type=float, default=0.001)
    p_sim.set_defaults(func=cmd_sim_rotation)

    p_sc = sub.add_parser("scorecard", help="View or append to the BTC/USDT Rotation Scorecard ledger")
    p_sc.add_argument("--ledger", type=str, default=None)
    p_sc.add_argument("--hodl-baseline", type=float, default=1.0)
    sc_sub = p_sc.add_subparsers(dest="sc_action", required=True)
    sc_sub.add_parser("show", help="Render Scorecard table")
    p_rec = sc_sub.add_parser("record", help="Record a completed BTC -> USDT -> BTC rotation")
    p_rec.add_argument("--btc", type=float, required=True)
    p_rec.add_argument("--sell-price", type=float, required=True)
    p_rec.add_argument("--buy-price", type=float, required=True)
    p_rec.add_argument("--strategy", choices=["STRAT_A_TREND", "STRAT_B_MEAN_REV"], default="STRAT_A_TREND")
    p_rec.add_argument("--regime", choices=["BEARISH", "BULLISH", "SIDEWAYS"], default="BEARISH")
    p_rec.add_argument("--fee", type=float, default=0.001)
    p_rec.add_argument("--fee-type", choices=["MAKER", "TAKER"], default="MAKER")
    p_rec.add_argument("--note", type=str, default="")
    p_sc.set_defaults(func=cmd_scorecard)

    p_pages = sub.add_parser("build-pages", help="Collect live or fixture telemetry and build docs/ for GitHub Pages")
    p_pages.add_argument("--mode", choices=["live", "calibration_fixture"], default="live")
    p_pages.add_argument("--fixture", type=str, default=None, help="Optional fixture path when --mode calibration_fixture")
    p_pages.add_argument("--docs-dir", type=str, default=None, help="Output directory (default: ./docs)")
    p_pages.add_argument("--ledger", type=str, default=None, help="Optional rotation_scorecard.json path")
    p_pages.add_argument("--force-notify", action="store_true", help="Send webhook alert even if alert_level did not change")
    p_pages.add_argument("--pages-url", type=str, default=None, help="GitHub Pages URL to include in alert messages")
    p_pages.add_argument("--workflow-url", type=str, default=None, help="GitHub Actions workflow URL for Run Workflow button")
    p_pages.set_defaults(func=cmd_build_pages)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
