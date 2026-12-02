"""Pure-Python quantitative indicators and 4H/1D market-structure computations (zero external deps)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def sma(values: List[float], period: int) -> Optional[float]:
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / period


def ema(values: List[float], period: int) -> Optional[float]:
    if len(values) < period or period <= 0:
        return None
    k = 2.0 / (period + 1.0)
    val = sum(values[:period]) / period
    for price in values[period:]:
        val = (price * k) + (val * (1.0 - k))
    return val


def wilder_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) <= period:
        return None
    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = ((avg_gain * (period - 1)) + gains[i]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def atr(candles: List[Dict[str, float]], period: int = 14) -> Optional[float]:
    if len(candles) <= period:
        return None
    trs: List[float] = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        pc = candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = ((val * (period - 1)) + tr) / period
    return val


def compute_volume_profile(
    candles: List[Dict[str, float]], bins: int = 40
) -> Optional[Dict[str, float]]:
    """Compute historical Volume Profile (POC, VAH, VAL covering 70% of volume)."""
    if not candles:
        return None
    lo = min(c["low"] for c in candles)
    hi = max(c["high"] for c in candles)
    if hi <= lo:
        return {"poc": lo, "vah": hi, "val": lo}
    step = (hi - lo) / bins
    hist = [0.0] * bins
    for c in candles:
        typical = (c["high"] + c["low"] + c["close"]) / 3.0
        idx = min(bins - 1, max(0, int((typical - lo) / step)))
        hist[idx] += c.get("volume_btc", 0.0)

    total_vol = sum(hist)
    if total_vol <= 0:
        return None
    poc_idx = max(range(bins), key=lambda i: hist[i])
    poc = lo + (poc_idx + 0.5) * step

    # Expand outward from POC until 70% of volume is captured
    cum = hist[poc_idx]
    left = poc_idx
    right = poc_idx
    target = total_vol * 0.70
    while cum < target and (left > 0 or right < bins - 1):
        left_vol = hist[left - 1] if left > 0 else -1.0
        right_vol = hist[right + 1] if right < bins - 1 else -1.0
        if right_vol >= left_vol and right < bins - 1:
            right += 1
            cum += hist[right]
        elif left > 0:
            left -= 1
            cum += hist[left]
        else:
            break

    return {
        "poc": round(poc, 2),
        "vah": round(lo + (right + 1) * step, 2),
        "val": round(lo + left * step, 2),
    }


def compute_anchored_vwap(candles: List[Dict[str, float]], lookback: int = 60) -> Optional[float]:
    """Anchor VWAP from the major swing high inside the lookback window."""
    if not candles:
        return None
    window = candles[-lookback:]
    anchor_idx = max(range(len(window)), key=lambda i: window[i]["high"])
    segment = window[anchor_idx:]
    pv = 0.0
    v = 0.0
    for c in segment:
        typical = (c["high"] + c["low"] + c["close"]) / 3.0
        vol = c.get("volume_btc", 0.0)
        pv += typical * vol
        v += vol
    return round(pv / v, 2) if v > 0 else None


def compute_cvd_from_klines(candles: List[Dict[str, float]]) -> Optional[Dict[str, Any]]:
    """
    Compute multi-candle CVD trajectory using Binance kline taker-buy base volume.
    candle_delta = taker_buy_btc - (total_vol_btc - taker_buy_btc) = 2 * taker_buy - total_vol.
    """
    if len(candles) < 8 or any("taker_buy_btc" not in c for c in candles[-8:]):
        return None
    recent = candles[-8:]
    prev_4 = recent[:4]
    curr_4 = recent[4:]

    prev_delta = sum((2.0 * c["taker_buy_btc"] - c["volume_btc"]) for c in prev_4)
    curr_delta = sum((2.0 * c["taker_buy_btc"] - c["volume_btc"]) for c in curr_4)
    avg_vol = sum(c["volume_btc"] for c in recent) / len(recent)
    threshold = max(1.0, avg_vol * 0.12)

    def _label(d: float) -> str:
        if d <= -threshold:
            return "DETERIORATING"
        if d >= threshold:
            return "IMPROVING"
        return "FLAT"

    prev_state = _label(prev_delta)
    curr_state = _label(curr_delta)
    # Detect selling deceleration (absorption)
    if prev_delta < -threshold and curr_delta > prev_delta * 0.5 and curr_delta < threshold:
        curr_state = "SELLING_DECELERATING"

    price_start = curr_4[0]["open"]
    price_end = curr_4[-1]["close"]
    price_chg_pct = ((price_end - price_start) / price_start) * 100.0 if price_start > 0 else 0.0

    # Sustained breakdown: at least 3 of the last 4 candles had negative spot delta
    neg_count = sum(1 for c in curr_4 if (2.0 * c["taker_buy_btc"] - c["volume_btc"]) < 0)
    pos_count = sum(1 for c in curr_4 if (2.0 * c["taker_buy_btc"] - c["volume_btc"]) > 0)

    return {
        "previous_state": prev_state,
        "current_state": curr_state,
        "prev_4candle_delta_btc": round(prev_delta, 2),
        "curr_4candle_delta_btc": round(curr_delta, 2),
        "price_change_4h_pct": round(price_chg_pct, 2),
        "sustained_breakdown_confirmed": curr_delta < -threshold and neg_count >= 3,
        "sustained_demand_confirmed": curr_delta > threshold and pos_count >= 3,
    }


def detect_4h_structure(candles_4h: List[Dict[str, float]]) -> Dict[str, Any]:
    """Derive 4H range support/resistance, sweep/reclaim, rejection, and HH/HL vs LH/LL structure."""
    if len(candles_4h) < 12:
        return {}
    # Use prior 36 candles (excluding latest 2) to establish prior 4H swing range
    prior = candles_4h[-42:-2] if len(candles_4h) >= 42 else candles_4h[:-2]
    latest = candles_4h[-2:]
    curr = latest[-1]
    prev = latest[-2]

    sup = min(c["low"] for c in prior)
    res = max(c["high"] for c in prior)
    spot = curr["close"]

    # Split prior into two halves to detect LH/LL vs HH/HL
    mid = len(prior) // 2
    first_half, second_half = prior[:mid], prior[mid:]
    h1, l1 = max(c["high"] for c in first_half), min(c["low"] for c in first_half)
    h2, l2 = max(c["high"] for c in second_half), min(c["low"] for c in second_half)

    if h2 < h1 and l2 < l1:
        struct = "LH_LL"
    elif h2 > h1 and l2 > l1:
        struct = "HH_HL"
    else:
        struct = "RANGE_IN_DOWNTREND" if spot < (h1 + l1) / 2 else "MIXED"

    # Rejection at resistance: upper wick >= 40% of candle range near resistance + bearish close
    candle_range = max(1e-6, curr["high"] - curr["low"])
    upper_wick = curr["high"] - max(curr["open"], curr["close"])
    near_res = curr["high"] >= res * 0.985
    rejection = near_res and (upper_wick / candle_range >= 0.35) and (curr["close"] < res)

    # Sweep & reclaim of 4H support
    swept_sup = min(prev["low"], curr["low"]) < sup
    reclaimed_sup = swept_sup and curr["close"] > sup
    hl_4h = reclaimed_sup and curr["low"] > prev["low"]
    lh_4h = near_res and curr["high"] < res and curr["close"] < prev["close"]

    # Volume climax check
    avg_vol = sum(c["volume_btc"] for c in prior) / len(prior)
    vol_climax = max(prev["volume_btc"], curr["volume_btc"]) >= avg_vol * 2.0
    shock_drop = ((curr["low"] - prior[-1]["close"]) / prior[-1]["close"]) <= -0.04

    return {
        "spot_price": round(spot, 2),
        "range_4h_support": round(sup, 2),
        "range_4h_resistance": round(res, 2),
        "structure_4h": struct,
        "approaching_or_testing_resistance": spot >= res * 0.965,
        "active_resistance_test": curr["high"] >= res * 0.99,
        "resistance_rejection_confirmed": rejection,
        "lower_high_confirmed_4h": lh_4h,
        "swept_4h_support": swept_sup,
        "reclaimed_4h_support": reclaimed_sup,
        "higher_low_confirmed_4h": hl_4h,
        "selling_volume_climax": vol_climax,
        "downside_shock_move": shock_drop,
    }


def extract_visible_orderbook_zones(
    bids: List[Tuple[float, float]], asks: List[Tuple[float, float]], mid_price: float
) -> Dict[str, Any]:
    """Identify concentrated visible resting bid/ask walls from L2 book (NEVER mixed with liquidations)."""
    if not bids or not asks or mid_price <= 0:
        return {"visible_orderbook_zones": [], "ask_wall_appeared_near_resistance": False}

    def _find_wall(levels: List[Tuple[float, float]], side: str) -> Optional[Dict[str, Any]]:
        bucket_size = max(100.0, round(mid_price * 0.005, -2))  # ~0.5% price buckets
        buckets: Dict[float, float] = {}
        for p, q in levels:
            if abs(p - mid_price) / mid_price > 0.05:
                continue
            b = (p // bucket_size) * bucket_size
            buckets[b] = buckets.get(b, 0.0) + q
        if not buckets:
            return None
        top_b, top_qty = max(buckets.items(), key=lambda kv: kv[1])
        avg_qty = sum(buckets.values()) / len(buckets)
        ratio = top_qty / avg_qty if avg_qty > 0 else 1.0
        strength = "HEAVY" if ratio >= 2.2 else ("MODERATE" if ratio >= 1.4 else "LIGHT")
        return {
            "side": side,
            "price_zone": [round(top_b, 2), round(top_b + bucket_size, 2)],
            "strength": strength,
            "resting_btc": round(top_qty, 2),
        }

    zones = []
    ask_wall = _find_wall(asks, "ASK")
    bid_wall = _find_wall(bids, "BID")
    if ask_wall:
        zones.append({k: ask_wall[k] for k in ("side", "price_zone", "strength")})
    if bid_wall:
        zones.append({k: bid_wall[k] for k in ("side", "price_zone", "strength")})

    return {
        "visible_orderbook_zones": zones,
        "ask_wall_appeared_near_resistance": bool(ask_wall and ask_wall["strength"] == "HEAVY"),
    }
