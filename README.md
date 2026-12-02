# HERMES-BTC-ROTATION PROTOCOL (v1.0)

Multi-Agent Spot `BTC/USDT` Bidirectional Swing & Inventory-Accretion Framework.

> **Core Objective:** Increase total BTC holdings over time through disciplined, unleveraged `BTC → USDT → BTC` rotations while maintaining USD-denominated downside protection. Default posture: **`WAIT. PREPARE. PRESERVE CAPITAL.`**

## Architecture Overview

```text
hermes-btc-rotation/
├── config/
│   ├── protocol_config.json          # Instrument, fee, risk, inventory & weight specs
│   ├── data_priority_matrix.json     # 12 ranked data feeds mapped to S1-S5
│   └── providers.example.env         # API key templates (graceful fallback if empty)
├── profiles/                         # System prompt profiles for LLM/multi-agent runners
│   ├── S1_MICRO_FLOW.md              # Core Quad: Spot CVD, L2 Book, Liq Map (firewalled), VP
│   ├── S2_STRUCTURE_REGIME.md        # Regime, 4H/1D structure, AVWAP, 1D ATR
│   ├── S3_DERIVATIVES.md             # BTC-coin OI, OI-Price Matrix, Options Skew/IV
│   ├── S4_ONCHAIN_FLOW.md            # ETF netflows, Exchange flows, SOPR/STH-SOPR
│   ├── S5_MACRO_CATALYST.md          # Global liquidity + 1H-4H News-Reaction audit
│   └── S6_HERMES_DESK_SYNTHESIZER.md # Hierarchy synthesis, State Machine & 10 Guardrails
├── schemas/
│   ├── specialist_packet.schema.json
│   └── synthesizer_output.schema.json
├── hermes/
│   ├── models.py                     # Section 8 JSON contracts & liquidity firewall types
│   ├── adapters/                     # Binance v3, CoinGlass v4, CryptoQuant/Glassnode, Deribit/Velo, Macro
│   ├── specialists/                  # Deterministic S1-S5 processors
│   ├── engine/                       # 10 Guardrails, L0-L3 State Machine, Strategy A/B, ATR Sizing, News Filter, S6
│   ├── dashboard.py                  # Decision-first Readiness Dashboard (CLI & Markdown)
│   ├── scorecard.py                  # Append-only BTC/USDT Rotation Scorecard (JSON + CSV vs HODL)
│   └── cli.py                        # Command-line interface
├── fixtures/
│   └── dec2_calibration_snapshot.json
└── tests/                            # Calibration, guardrail, strategy, fee-math & schema unit tests
```

## Quick Start (Python 3.11+, Zero External Dependencies)

### 1. Run the 2 December Calibration Dry-Run & Readiness Dashboard
```bash
python -m hermes.cli calibrate --show-json
```

### 2. Run the Full Verification & Calibration Test Suite
```bash
python -m unittest discover -s tests -v
```

### 3. Calculate ATR-Adjusted Position Sizing
```bash
python -m hermes.cli size --equity 10000 --entry 61500 --invalidation 63800 --risk-pct 0.005 --target 56000
```

### 4. Simulate Fee-Adjusted Rotation Accretion (`BTC → USDT → BTC`)
```bash
python -m hermes.cli sim-rotation --btc 0.10 --sell-price 65000 --buy-price 60000 --fee 0.001
```

### 5. Record & Audit Rotations in the BTC/USDT Rotation Scorecard
```bash
python -m hermes.cli scorecard --hodl-baseline 1.0 record --btc 0.10 --sell-price 65000 --buy-price 60000 --strategy STRAT_A_TREND --regime BEARISH --note "Failed recovery trim at 4H resistance"
```

---

## GitHub Actions + GitHub Pages Deployment (On-Demand + 4H Schedule)

The repository includes [`.github/workflows/hermes-pages.yml`](.github/workflows/hermes-pages.yml) which:
1. Runs every **4H UTC candle close** (`5 */4 * * *`) **and** on-demand via **Actions → Hermes Readiness Dashboard → Run workflow** (`live` or `calibration_fixture`).
2. Runs the full guardrail/schema unit test suite before publishing.
3. Fetches live free feeds (Binance Spot `data-api.binance.vision` mirror for L2 book, 4H Spot CVD, 4H/1D klines, ATR, AVWAP, Volume Profile; Deribit public Options; OKX public BTC-coin OI) plus any optional paid API keys configured in **GitHub Repository Secrets**.
4. Generates `docs/index.html` + `docs/data/latest_s6.json`, `latest_bundle.json`, `history.json`, and `rotation_scorecard.json`, and deploys directly to **GitHub Pages**.
5. Optionally sends a quiet-by-default Telegram/Discord alert **only** when `alert_level` changes (or if `force_notify` is checked).

### One-Time GitHub Setup
1. Push this directory to a GitHub repository (`main` branch).
2. Go to **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**.
3. Go to **Settings → Actions → General → Workflow permissions** and ensure **Read and write permissions** is enabled (for persisting `docs/data/history.json`).
4. *(Optional)* Add any available API keys or alert webhooks under **Settings → Secrets and variables → Actions**:
   - `COINGLASS_API_KEY`, `CRYPTOQUANT_API_KEY`, `GLASSNODE_API_KEY`, `VELO_API_KEY`, `FRED_API_KEY`
   - `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`, or `DISCORD_WEBHOOK_URL`

### Local Pages Build Command
```bash
# Live BTC/USDT market run -> writes ./docs/index.html + ./docs/data/*.json
python -m hermes.cli build-pages --mode live

# Offline 2 Dec calibration fixture build
python -m hermes.cli build-pages --mode calibration_fixture
```

