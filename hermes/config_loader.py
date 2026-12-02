"""Configuration and schema loader for Hermes-BTC-Rotation Protocol."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
SCHEMAS_DIR = PROJECT_ROOT / "schemas"
PROFILES_DIR = PROJECT_ROOT / "profiles"
FIXTURES_DIR = PROJECT_ROOT / "fixtures"
DATA_DIR = PROJECT_ROOT / "data"


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_protocol_config() -> Dict[str, Any]:
    return load_json(CONFIG_DIR / "protocol_config.json")


def load_priority_matrix() -> Dict[str, Any]:
    return load_json(CONFIG_DIR / "data_priority_matrix.json")


def load_env_config() -> Dict[str, str]:
    """Read optional .env file if present, overlaid with live environment variables."""
    env_vars: Dict[str, str] = {}
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            env_vars[key.strip()] = val.strip().strip('"').strip("'")
    for key in (
        "BINANCE_SPOT_BASE_URL",
        "COINGLASS_API_KEY",
        "COINGLASS_BASE_URL",
        "CRYPTOQUANT_API_KEY",
        "GLASSNODE_API_KEY",
        "ONCHAIN_MANUAL_FEED_PATH",
        "DERIBIT_BASE_URL",
        "VELO_API_KEY",
        "FRED_API_KEY",
        "DEFILLAMA_STABLECOINS_URL",
        "MACRO_MANUAL_FEED_PATH",
    ):
        if key in os.environ and os.environ[key] != "":
            env_vars[key] = os.environ[key]
    return env_vars
