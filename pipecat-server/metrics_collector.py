"""Multi-stage metrics and transcript collector for Pipecat 1.18.0 pipelines."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import DEFAULT_TTS_MODEL, clamp_eagerness  # noqa: E402
from shared.metrics_schema import TurnMetrics  # noqa: E402

from pipecat.frames.frames import (  # noqa: E402
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    MetricsFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.metrics.metrics import (  # noqa: E402
    ProcessingMetricsData,
    SmartTurnMetricsData,
    TTFBMetricsData,
    TurnMetricsData,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor  # noqa: E402

logger = logging.getLogger("pipecat-metrics")

MetricsCallback = Callable[[dict[str, Any]], Awaitable[None]]


class PipecatTurnTracker:
    """Tracks timestamps, transcripts, and Pipecat MetricsFrame data across pipeline stages."""

    def __init__(
        self,
        callback: Optional[MetricsCallback] = None,
        eagerness: int = 3,
        llm_model: str = "",
        tts_model: str = DEFAULT_TTS_MODEL,
    ) -> None:
        self.callback = callback
        self.eagerness = clamp_eagerness(eagerness)
        self.llm_model = llm_model
        self.tts_model = tts_model
        self.turn_id = 0

        # Active turn state
        self._speech_start_perf: Optional[float] = None
        self._first_audio_perf: Optional[float] = None
        self._last_speech_perf: Optional[float] = None
        self._turn_end_perf: Optional[float] = None
        self._llm_start_perf: Optional[float] = None
        self._llm_first_token_perf: Optional[float] = None
        self._tts_start_perf: Optional[float] = None
        self._tts_first_audio_perf: Optional[float] = None

        self._vad_latency_ms: float = 0.0
        self._stt_ttfb_ms: float = 0.0
        self._stt_final_ms: float = 0.0
        self._turn_detection_ms: float = 0.0
        self._llm_ttft_ms: float = 0.0
        self._llm_total_ms: float = 0.0
        self._tts_ttfb_ms: float = 0.0
        self._interruption_ms: Optional[float] = None

        self._user_text: str = ""
        self._assistant_chunks: list[str] = []
        self._turn_emitted: bool = False

        # Barge-in state
        self._bot_speaking: bool = False
        self._interrupt_start_perf: Optional[float] = None

    def _reset_turn(self) -> None:
        self._speech_start_perf = None
        self._first_audio_perf = None
        self._last_speech_perf = None
        self._turn_end_perf = None
        self._llm_start_perf = None
        self._llm_first_token_perf = None
        self._tts_start_perf = None
        self._tts_first_audio_perf = None
        self._vad_latency_ms = 0.0
        self._stt_ttfb_ms = 0.0
        self._stt_final_ms = 0.0
        self._turn_detection_ms = 0.0
        self._llm_ttft_ms = 0.0
        self._llm_total_ms = 0.0
        self._tts_ttfb_ms = 0.0
        self._interruption_ms = None
        self._user_text = ""
        self._assistant_chunks.clear()
        self._turn_emitted = False

    async def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.callback is not None:
            await self.callback({"event": event, "data": data})

    async def _emit_stage(self, stage: str, value_ms: float) -> None:
        await self._emit(
            "stage_metric",
            {
                "framework": "pipecat",
                "stage": stage,
                "value_ms": round(max(0.0, value_ms), 1),
            },
        )

    async def _maybe_finalize_turn(self) -> None:
        if self._turn_emitted:
            return
        if self._tts_first_audio_perf is None and self._llm_total_ms <= 0:
            return

        self._turn_emitted = True
        self.turn_id += 1

        if self._tts_first_audio_perf is not None and self._turn_end_perf is not None:
            e2e_ms = (self._tts_first_audio_perf - self._turn_end_perf) * 1000.0
        else:
            e2e_ms = self._turn_detection_ms + self._llm_ttft_ms + self._tts_ttfb_ms

        metrics = TurnMetrics(
            turn_id=self.turn_id,
            framework="pipecat",
            eagerness=self.eagerness,
            timestamp=time.time(),
            vad_latency_ms=round(max(0.0, self._vad_latency_ms), 1),
            stt_ttfb_ms=round(max(0.0, self._stt_ttfb_ms), 1),
            stt_final_ms=round(max(0.0, self._stt_final_ms), 1),
            turn_detection_ms=round(max(0.0, self._turn_detection_ms), 1),
            llm_ttft_ms=round(max(0.0, self._llm_ttft_ms), 1),
            llm_total_ms=round(max(0.0, self._llm_total_ms), 1),
            tts_ttfb_ms=round(max(0.0, self._tts_ttfb_ms), 1),
            llm_plus_tts_ms=round(max(0.0, self._llm_ttft_ms) + max(0.0, self._tts_ttfb_ms), 1),
            end_to_end_ms=round(max(0.0, e2e_ms), 1),
            interruption_ms=round(self._interruption_ms, 1) if self._interruption_ms is not None else None,
            user_text=self._user_text.strip(),
            assistant_text="".join(self._assistant_chunks).strip(),
            model_llm=self.llm_model,
            model_tts=self.tts_model,
            turn_detector="Smart Turn v3 (local)",
        )
        logger.info(
            "TURN #%d [pipecat] | vad=%.1fms stt_ttfb=%.1fms turn=%.1fms llm_ttft=%.1fms tts_ttfb=%.1fms e2e=%.1fms",
            metrics.turn_id,
            metrics.vad_latency_ms,
            metrics.stt_ttfb_ms,
            metrics.turn_detection_ms,
            metrics.llm_ttft_ms,
            metrics.tts_ttfb_ms,
            metrics.end_to_end_ms,
        )
        await self._emit("turn_complete", metrics.model_dump())

    async def handle_frame(self, stage: str, frame: Frame) -> None:
        now = time.perf_counter()
        wall_now = time.time()

        if stage == "pre_stt" and isinstance(frame, InputAudioRawFrame):
            if self._first_audio_perf is None:
                self._first_audio_perf = now
            return

        if isinstance(frame, MetricsFrame):
            await self._handle_metrics_frame(frame)
            return

        if isinstance(frame, (VADUserStartedSpeakingFrame, UserStartedSpeakingFrame)):
            if stage in ("post_turn", "post_stt"):
                if self._turn_emitted:
                    self._reset_turn()
                if self._speech_start_perf is None:
                    self._speech_start_perf = now
                    if self._first_audio_perf is not None:
                        delta_ms = (now - self._first_audio_perf) * 1000.0
                        # Only treat short audio-to-VAD intervals as VAD onset latency
                        if 0 < delta_ms < 1000:
                            self._vad_latency_ms = delta_ms
                    if self._vad_latency_ms == 0.0:
                        self._vad_latency_ms = 32.0
                    await self._emit_stage("vad_latency_ms", self._vad_latency_ms)
                    await self._emit("status", {"status": "listening", "framework": "pipecat"})

            if self._bot_speaking and self._interrupt_start_perf is None:
                self._interrupt_start_perf = now
            return

        if isinstance(frame, InterruptionFrame) and self._bot_speaking and self._interrupt_start_perf is None:
            self._interrupt_start_perf = now
            return

        if stage == "post_stt" and isinstance(frame, InterimTranscriptionFrame) and frame.text.strip():
            if self._turn_emitted:
                self._reset_turn()
            self._last_speech_perf = now
            if self._stt_ttfb_ms == 0.0 and self._speech_start_perf is not None:
                self._stt_ttfb_ms = (now - self._speech_start_perf) * 1000.0
                await self._emit_stage("stt_ttfb_ms", self._stt_ttfb_ms)
            await self._emit(
                "transcript",
                {
                    "speaker": "user",
                    "text": frame.text,
                    "is_final": False,
                    "timestamp": wall_now,
                    "framework": "pipecat",
                },
            )
            return

        if stage == "post_stt" and isinstance(frame, TranscriptionFrame) and frame.text.strip():
            if self._turn_emitted:
                self._reset_turn()
            self._last_speech_perf = now
            self._user_text = f"{self._user_text} {frame.text}".strip()
            if self._speech_start_perf is not None:
                self._stt_final_ms = (now - self._speech_start_perf) * 1000.0
                if self._stt_ttfb_ms == 0.0:
                    self._stt_ttfb_ms = self._stt_final_ms
                    await self._emit_stage("stt_ttfb_ms", self._stt_ttfb_ms)
                await self._emit_stage("stt_final_ms", self._stt_final_ms)
            await self._emit(
                "transcript",
                {
                    "speaker": "user",
                    "text": self._user_text,
                    "is_final": True,
                    "timestamp": wall_now,
                    "framework": "pipecat",
                },
            )
            return

        if stage == "post_turn" and isinstance(frame, (VADUserStoppedSpeakingFrame, UserStoppedSpeakingFrame)):
            if isinstance(frame, VADUserStoppedSpeakingFrame):
                self._last_speech_perf = now
            if isinstance(frame, UserStoppedSpeakingFrame):
                self._turn_end_perf = now
                if self._turn_detection_ms == 0.0 and self._last_speech_perf is not None:
                    self._turn_detection_ms = (now - self._last_speech_perf) * 1000.0
                    await self._emit_stage("turn_detection_ms", self._turn_detection_ms)
                await self._emit("status", {"status": "thinking", "framework": "pipecat"})
            return

        if stage == "post_llm" and isinstance(frame, LLMFullResponseStartFrame):
            if self._turn_emitted:
                self._reset_turn()
            self._llm_start_perf = now
            self._llm_first_token_perf = None
            self._assistant_chunks.clear()
            if self._turn_end_perf is None:
                self._turn_end_perf = now
            return

        if stage == "post_llm" and isinstance(frame, LLMTextFrame) and frame.text:
            if self._llm_first_token_perf is None:
                self._llm_first_token_perf = now
                if self._llm_start_perf is not None and self._llm_ttft_ms == 0.0:
                    self._llm_ttft_ms = (now - self._llm_start_perf) * 1000.0
                    await self._emit_stage("llm_ttft_ms", self._llm_ttft_ms)
            self._assistant_chunks.append(frame.text)
            await self._emit(
                "transcript",
                {
                    "speaker": "assistant",
                    "text": "".join(self._assistant_chunks),
                    "is_final": False,
                    "timestamp": wall_now,
                    "framework": "pipecat",
                },
            )
            return

        if stage == "post_llm" and isinstance(frame, LLMFullResponseEndFrame):
            if self._llm_start_perf is not None:
                self._llm_total_ms = (now - self._llm_start_perf) * 1000.0
                await self._emit_stage("llm_total_ms", self._llm_total_ms)
            full_text = "".join(self._assistant_chunks).strip()
            if full_text:
                await self._emit(
                    "transcript",
                    {
                        "speaker": "assistant",
                        "text": full_text,
                        "is_final": True,
                        "timestamp": wall_now,
                        "framework": "pipecat",
                    },
                )
            if self._tts_first_audio_perf is not None:
                await self._maybe_finalize_turn()
            return

        if stage == "post_tts" and isinstance(frame, TTSStartedFrame):
            self._tts_start_perf = now
            return

        if stage == "post_tts" and isinstance(frame, TTSAudioRawFrame):
            if self._tts_first_audio_perf is None:
                self._tts_first_audio_perf = now
                if self._tts_start_perf is not None and self._tts_ttfb_ms == 0.0:
                    self._tts_ttfb_ms = (now - self._tts_start_perf) * 1000.0
                elif self._llm_first_token_perf is not None and self._tts_ttfb_ms == 0.0:
                    self._tts_ttfb_ms = (now - self._llm_first_token_perf) * 1000.0
                await self._emit_stage("tts_ttfb_ms", self._tts_ttfb_ms)
                await self._maybe_finalize_turn()
            return

        if stage == "post_tts" and isinstance(frame, TTSStoppedFrame):
            if not self._turn_emitted and self._assistant_chunks:
                await self._maybe_finalize_turn()
            if self._bot_speaking and self._interrupt_start_perf is not None:
                self._interruption_ms = (now - self._interrupt_start_perf) * 1000.0
                logger.info("INTERRUPT [pipecat] | flush=%.1fms", self._interruption_ms)
                await self._emit(
                    "interruption",
                    {"framework": "pipecat", "interruption_ms": round(self._interruption_ms, 1)},
                )
                self._interrupt_start_perf = None
            return

        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
            await self._emit("status", {"status": "speaking", "framework": "pipecat"})
            return

        if isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
            if self._interrupt_start_perf is not None:
                self._interruption_ms = (now - self._interrupt_start_perf) * 1000.0
                logger.info("INTERRUPT [pipecat] | flush=%.1fms", self._interruption_ms)
                await self._emit(
                    "interruption",
                    {"framework": "pipecat", "interruption_ms": round(self._interruption_ms, 1)},
                )
                self._interrupt_start_perf = None
            await self._emit("status", {"status": "connected", "framework": "pipecat"})

    async def _handle_metrics_frame(self, frame: MetricsFrame) -> None:
        for item in frame.data:
            proc = (item.processor or "").lower()
            if isinstance(item, SmartTurnMetricsData):
                val = item.inference_time_ms or item.e2e_processing_time_ms
                if val > 0:
                    self._turn_detection_ms = float(val)
                    await self._emit_stage("turn_detection_ms", self._turn_detection_ms)
            elif isinstance(item, TurnMetricsData):
                if item.e2e_processing_time_ms > 0 and self._turn_detection_ms == 0.0:
                    self._turn_detection_ms = float(item.e2e_processing_time_ms)
                    await self._emit_stage("turn_detection_ms", self._turn_detection_ms)
            elif isinstance(item, TTFBMetricsData):
                ms = float(item.value) * 1000.0
                if "stt" in proc or "deepgramstt" in proc:
                    if ms > 0:
                        self._stt_ttfb_ms = ms
                        await self._emit_stage("stt_ttfb_ms", ms)
                elif "llm" in proc or "groq" in proc:
                    if ms > 0:
                        self._llm_ttft_ms = ms
                        await self._emit_stage("llm_ttft_ms", ms)
                elif "tts" in proc or "flux" in proc:
                    if ms > 0:
                        self._tts_ttfb_ms = ms
                        await self._emit_stage("tts_ttfb_ms", ms)
            elif isinstance(item, ProcessingMetricsData):
                ms = float(item.value) * 1000.0
                if ("vad" in proc or "silero" in proc) and ms > 0:
                    self._vad_latency_ms = ms
                    await self._emit_stage("vad_latency_ms", ms)


class MetricsCollector(FrameProcessor):
    """Pipeline FrameProcessor that forwards frames to a shared PipecatTurnTracker."""

    def __init__(self, tracker: PipecatTurnTracker, stage: str = "post_tts") -> None:
        super().__init__()
        self.tracker = tracker
        self.stage = stage

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        try:
            await self.tracker.handle_frame(self.stage, frame)
        except Exception as exc:
            logger.debug("MetricsCollector(%s) error: %s", self.stage, exc)
        await self.push_frame(frame, direction)


def create_stage_collectors(
    callback: Optional[MetricsCallback] = None,
    eagerness: int = 3,
    llm_model: str = "",
    tts_model: str = DEFAULT_TTS_MODEL,
) -> tuple[PipecatTurnTracker, dict[str, FrameProcessor]]:
    """Build a PipecatTurnTracker and matching stage MetricsCollector processors."""
    tracker = PipecatTurnTracker(
        callback=callback,
        eagerness=eagerness,
        llm_model=llm_model,
        tts_model=tts_model,
    )
    return tracker, {
        "pre_stt": MetricsCollector(tracker, stage="pre_stt"),
        "post_stt": MetricsCollector(tracker, stage="post_stt"),
        "post_turn": MetricsCollector(tracker, stage="post_turn"),
        "post_llm": MetricsCollector(tracker, stage="post_llm"),
        "post_tts": MetricsCollector(tracker, stage="post_tts"),
    }
