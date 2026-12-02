"""Base data-fetcher adapter contracts with graceful fallback on missing paid keys."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from hermes.models import DataFreshness, now_myt_iso


@dataclass(frozen=True)
class FeedResult:
    provider: str
    metric_id: str
    freshness: DataFreshness
    data: Optional[Dict[str, Any]] = None
    missing_reason: Optional[str] = None
    fetched_at_myt: str = field(default_factory=now_myt_iso)

    @property
    def is_available(self) -> bool:
        return self.freshness != DataFreshness.MISSING_FEEDS and self.data is not None


class BaseAdapter:
    """Base HTTP/JSON adapter supporting dry-run stubs and graceful paid-key fallback."""

    provider_name: str = "base"

    def __init__(self, env: Optional[Dict[str, str]] = None, timeout_sec: int = 8) -> None:
        self.env = env or {}
        self.timeout_sec = timeout_sec

    def _http_get_json(
        self, url: str, headers: Optional[Dict[str, str]] = None
    ) -> Optional[Any]:
        req = urllib.request.Request(url, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None

    def _missing(self, metric_id: str, reason: str) -> FeedResult:
        return FeedResult(
            provider=self.provider_name,
            metric_id=metric_id,
            freshness=DataFreshness.MISSING_FEEDS,
            data=None,
            missing_reason=reason,
        )

    def fetch_all(self, live: bool = False) -> List[FeedResult]:
        raise NotImplementedError
