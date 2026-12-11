"""Common metric and WebSocket event schemas shared by Pipecat and LiveKit servers."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

FrameworkName = Literal["pipecat", "livekit"]


class TurnMetrics(BaseModel):
    """Per-turn latency breakdown in milliseconds."""

    turn_id: int
    framework: FrameworkName
    eagerness: int = 3
    timestamp: float

    # Timing breakdown (all in milliseconds)
    vad_latency_ms: float = 0.0
    stt_ttfb_ms: float = 0.0
    stt_final_ms: float = 0.0
    turn_detection_ms: float = 0.0
    eou_wait_ms: Optional[float] = None
    llm_ttft_ms: float = 0.0
    llm_total_ms: float = 0.0
    tts_ttfb_ms: float = 0.0
    llm_plus_tts_ms: Optional[float] = None
    end_to_end_ms: float = 0.0
    interruption_ms: Optional[float] = None

    # Content
    user_text: str = ""
    assistant_text: str = ""

    # Optional metadata for diagnostics
    model_llm: Optional[str] = None
    model_tts: Optional[str] = None
    turn_detector: Optional[str] = None


class TranscriptEvent(BaseModel):
    """Real-time transcript update event."""

    speaker: Literal["user", "assistant"]
    text: str
    is_final: bool = True
    timestamp: float
    framework: FrameworkName
    turn_id: Optional[int] = None


class MetricsEnvelope(BaseModel):
    """WebSocket JSON envelope sent to the frontend."""

    event: Literal[
        "turn_complete",
        "stage_metric",
        "transcript",
        "status",
        "interruption",
        "error",
    ]
    data: dict[str, Any] = Field(default_factory=dict)
