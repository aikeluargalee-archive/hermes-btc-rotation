"""Base Specialist interface enforcing strict domain isolation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Tuple

from hermes.models import ProfileId, SpecialistPacket, now_myt_iso


class BaseSpecialist(ABC):
    profile_id: ProfileId
    assigned_metrics: Tuple[str, ...] = ()

    @abstractmethod
    def evaluate(self, telemetry: Dict[str, Any], timestamp_myt: str | None = None) -> SpecialistPacket:
        """Process ONLY this specialist's assigned slice and emit a Section 8 SpecialistPacket."""
        raise NotImplementedError

    @staticmethod
    def _ts(timestamp_myt: str | None) -> str:
        return timestamp_myt or now_myt_iso()
