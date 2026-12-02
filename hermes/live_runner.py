"""Live telemetry collector & snapshot assembler for GitHub Actions / on-demand runs."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes.adapters import AdapterRegistry
from hermes.config_loader import DATA_DIR, FIXTURES_DIR, load_env_config, load_json
from hermes.indicators import (
    atr,
    compute_anchored_vwap,
    compute_cvd_from_klines,
    compute_volume_profile,
    detect_4h_structure,
    ema,
    extract_visible_orderbook_zones,
    sma,
    wilder_rsi,
)
from hermes.models import now_myt_iso


def _http_get_json(url: str, timeout: int = 8) -> Optional[Any]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Hermes-BTC-Rotation/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def _fetch_public_btc_oi_fallback() -> Optional[Dict[str, Any]]:
    """
    Geo-safe keyless fallback for BTC-coin-denominated Open Interest (OKX public SWAP OI).
    Always returns unit='BTC_COINS' to honor Protocol Section 2 (S3).
    """
    payload = _http_get_json("https://www.okx.com/api/v5/public/open-interest?instType=SWAP&instId=BTC-USDT-SWAP")
    if isinstance(payload, dict) and payload.get("code") == "0" and payload.get("data"):
        row = payload["data"][0]
        oi_ccy = row.get("oiCcy")
        if oi_ccy is not None:
            return {
                "oi_btc": round(float(oi_ccy), 2),
                "unit": "BTC_COINS",
                "source": "okx_public_swap_oi",
                "price_direction": "FLAT",
                "oi_btc_direction": "FLAT",
            }
    return None


def _load_optional_manual_feeds(manual_path: Optional[Path] = None) -> Dict[str, Any]:
    path = manual_path or (DATA_DIR / "manual_feeds.json")
    if path.exists():
        try:
            return load_json(path)
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def collect_live_telemetry(env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Collect live market telemetry across free + optional paid feeds and assemble
    a clean Hermes telemetry dict ready for HermesDeskSynthesizer.synthesize().
    Gracefully marks unavailable paid feeds as None (MISSING_FEEDS) without crashing.
    """
    env_cfg = env if env is not None else load_env_config()
    reg = AdapterRegistry(env=env_cfg)
    manual = _load_optional_manual_feeds()
    ts = now_myt_iso()

    # 1. Binance Spot 4H + 1D klines + L2 depth (uses data-api.binance.vision mirror -> GitHub Actions safe)
    k4_res = reg.binance.fetch_klines(interval="4h", limit=120, live=True)
    k1d_res = reg.binance.fetch_klines(interval="1d", limit=220, live=True)
    depth_res = reg.binance.fetch_orderbook_depth(limit=500, live=True)

    candles_4h: List[Dict[str, float]] = (k4_res.data or {}).get("candles", []) if k4_res.is_available else []
    candles_1d: List[Dict[str, float]] = (k1d_res.data or {}).get("candles", []) if k1d_res.is_available else []

    # If network is completely unavailable, clearly preserve empty telemetry so caller knows live failed
    if not candles_4h or not candles_1d:
        raise RuntimeError(
            "Unable to fetch live BTC/USDT klines from Binance Spot mirrors. "
            "Use --mode calibration_fixture for offline dry-run."
        )

    closes_1d = [c["close"] for c in candles_1d]
    ema21_1d = ema(closes_1d, 21) or closes_1d[-1]
    sma50_1d = sma(closes_1d, 50) or ema21_1d
    sma200_1d = sma(closes_1d, 200) or sma50_1d
    rsi_1d = wilder_rsi(closes_1d, 14)
    atr_1d = atr(candles_1d, 14) or 0.0
    avwap_4h = compute_anchored_vwap(candles_4h, lookback=72)
    vp_4h = compute_volume_profile(candles_4h[-90:], bins=40)
    struct_4h = detect_4h_structure(candles_4h)
    spot_cvd_4h = compute_cvd_from_klines(candles_4h)

    # Order book zones (strictly separated from liquidation estimates!)
    ob_payload = None
    if depth_res.is_available and depth_res.data:
        ob_payload = extract_visible_orderbook_zones(
            depth_res.data.get("bids", []),
            depth_res.data.get("asks", []),
            float(depth_res.data.get("mid_price", struct_4h.get("spot_price", 0.0))),
        )

    # 2. Optional CoinGlass v4 paid feeds (gracefully None if COINGLASS_API_KEY absent)
    cg_liq = reg.coinglass.fetch_metric("liquidation_heatmap", live=True)
    cg_oi = reg.coinglass.fetch_metric("aggregate_oi_btc", live=True)
    cg_etf = reg.coinglass.fetch_metric("etf_netflows", live=True)

    # 3. Deribit public options (keyless!)
    opt_res = reg.options.fetch_options_skew_iv(live=True)
    options_payload = None
    if opt_res.is_available and opt_res.data:
        pc_ratio = opt_res.data.get("put_call_oi_ratio") or 0.7
        # Approximate directional skew proxy when full 25D smile is not subscribed via Velo
        skew_proxy = round((0.75 - float(pc_ratio)) * 12.0, 2)
        options_payload = {
            "skew_25d_7d": skew_proxy,
            "put_call_oi_ratio": pc_ratio,
            "mean_mark_iv_pct": opt_res.data.get("mean_mark_iv_pct"),
            "iv_term_inverted": False,
            "downside_skew_elevated": pc_ratio >= 0.85,
        }

    # 4. OI in BTC coin terms (CoinGlass v4 if present -> OKX public BTC-coin OI fallback)
    oi_payload = None
    if cg_oi.is_available and cg_oi.data:
        oi_payload = {
            "oi_btc": cg_oi.data.get("raw"),
            "unit": "BTC_COINS",
            "price_direction": "UP" if (spot_cvd_4h or {}).get("price_change_4h_pct", 0) > 0.3 else "DOWN",
            "oi_btc_direction": "FLAT",
        }
    else:
        oi_payload = _fetch_public_btc_oi_fallback()

    # 5. Macro / FRED (if FRED_API_KEY present) or manual override
    macro_res = reg.macro.fetch_global_liquidity(live=True)
    global_liq = manual.get("global_liquidity")
    if macro_res.is_available and macro_res.data:
        obs = macro_res.data.get("dfii10_observations") or []
        vals = [float(o["value"]) for o in obs if o.get("value") not in (None, ".")]
        if len(vals) >= 2:
            trend = "CONTRACTING" if vals[0] > vals[-1] + 0.05 else ("EXPANDING" if vals[0] < vals[-1] - 0.05 else "FLAT")
            global_liq = {"trend": trend, "us_10y_real_yield": vals[0]}

    # 6. Merge optional manual feeds (e.g., daily ETF flows, Exchange netflows, SOPR, catalyst event)
    etf_payload = manual.get("etf_netflows")
    if cg_etf.is_available and cg_etf.data:
        etf_payload = {"raw": cg_etf.data.get("raw")}

    liq_payload = manual.get("liquidation_heatmap")
    if cg_liq.is_available and cg_liq.data:
        liq_payload = {"estimated_liquidation_clusters": [], "raw": cg_liq.data.get("raw")}

    s2_block: Dict[str, Any] = {
        "freshness": "LIVE",
        **struct_4h,
        "daily_ema21": round(ema21_1d, 2),
        "daily_sma50": round(sma50_1d, 2),
        "daily_sma200": round(sma200_1d, 2),
        "major_daily_ma_zone": [round(min(sma50_1d, sma200_1d), 2), round(max(sma50_1d, sma200_1d), 2)],
        "atr_1d_usd": round(atr_1d, 2),
        "rsi_daily": round(rsi_1d, 2) if rsi_1d is not None else None,
        "anchored_vwap": avwap_4h,
    }

    return {
        "mode": "live",
        "timestamp_myt": ts,
        "s1_micro_flow": {
            "freshness": "LIVE" if (spot_cvd_4h and ob_payload and liq_payload and vp_4h) else "MISSING_FEEDS",
            "spot_cvd": spot_cvd_4h,
            "perp_cvd": None,
            "orderbook_depth": ob_payload,
            "liquidation_heatmap": liq_payload,
            "historical_volume_profile": vp_4h,
        },
        "s2_structure_regime": s2_block,
        "s3_derivatives": {
            "freshness": "LIVE" if (oi_payload and options_payload) else "MISSING_FEEDS",
            "aggregate_oi_btc": oi_payload,
            "options_skew_iv_term": options_payload,
        },
        "s4_onchain_flow": {
            "freshness": "LIVE" if all(
                [
                    etf_payload,
                    manual.get("exchange_netflows"),
                    manual.get("sopr_sth_sopr"),
                    manual.get("stablecoin_exchange_balances"),
                ]
            ) else "MISSING_FEEDS",
            "etf_netflows": etf_payload,
            "exchange_netflows": manual.get("exchange_netflows"),
            "sopr_sth_sopr": manual.get("sopr_sth_sopr"),
            "stablecoin_exchange_balances": manual.get("stablecoin_exchange_balances"),
        },
        "s5_macro_catalyst": {
            "freshness": "LIVE" if global_liq else "MISSING_FEEDS",
            "global_liquidity": global_liq,
            "catalyst_event": manual.get(
                "catalyst_event",
                {"tier1_shock_active": False, "minutes_since_headline": 0, "headline": ""},
            ),
        },
    }


def load_calibration_telemetry(fixture_path: Optional[Path] = None) -> Dict[str, Any]:
    path = fixture_path or (FIXTURES_DIR / "dec2_calibration_snapshot.json")
    data = load_json(path)
    data["mode"] = "calibration_fixture"
    return data
