"""Metrics and transcript collector for LiveKit Agents 1.9.1."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

import aiohttp

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import DEFAULT_TTS_MODEL, clamp_eagerness  # noqa: E402
from shared.metrics_schema import TurnMetrics  # noqa: E402

logger = logging.getLogger("livekit-metrics")


class LiveKitMetricsCollector:
    """Collects LiveKit AgentSession metrics/events and emits TurnMetrics JSON envelopes."""

    def __init__(
        self,
        room: Any = None,
        eagerness: int = 3,
        llm_model: str = "",
        tts_model: str = DEFAULT_TTS_MODEL,
        server_ingest_url: Optional[str] = None,
    ) -> None:
        self.room = room
        self.eagerness = clamp_eagerness(eagerness)
        self.llm_model = llm_model
        self.tts_model = tts_model
        self.server_ingest_url = server_ingest_url or os.getenv(
            "LIVEKIT_METRICS_INGEST_URL",
            f"http://localhost:{os.getenv('LIVEKIT_SERVER_PORT', '8002')}/internal/metrics",
        )
        self.turn_id = 0

        # Active turn buffers
        self._vad_latency_ms: float = 0.0
        self._stt_ttfb_ms: float = 0.0
        self._stt_final_ms: float = 0.0
        self._turn_detection_ms: float = 0.0
        self._llm_ttft_ms: float = 0.0
        self._llm_total_ms: float = 0.0
        self._tts_ttfb_ms: float = 0.0
        self._interruption_ms: Optional[float] = None
        self._user_text: str = ""
        self._assistant_text: str = ""

        self._user_speech_start_perf: Optional[float] = None
        self._eou_perf: Optional[float] = None
        self._has_llm = False
        self._has_tts = False
        self._http_session: Optional[aiohttp.ClientSession] = None

    def _reset_turn(self) -> None:
        self._vad_latency_ms = 0.0
        self._stt_ttfb_ms = 0.0
        self._stt_final_ms = 0.0
        self._turn_detection_ms = 0.0
        self._llm_ttft_ms = 0.0
        self._llm_total_ms = 0.0
        self._tts_ttfb_ms = 0.0
        self._interruption_ms = None
        self._user_text = ""
        self._assistant_text = ""
        self._user_speech_start_perf = None
        self._eou_perf = None
        self._has_llm = False
        self._has_tts = False

    async def _publish(self, envelope: dict[str, Any]) -> None:
        payload = json.dumps(envelope).encode("utf-8")
        if self.room is not None and getattr(self.room, "local_participant", None) is not None:
            try:
                await self.room.local_participant.publish_data(payload, reliable=True, topic="metrics")
            except Exception as exc:
                logger.debug("Room data publish error: %s", exc)

        if self.server_ingest_url:
            try:
                if self._http_session is None or self._http_session.closed:
                    self._http_session = aiohttp.ClientSession()
                async with self._http_session.post(self.server_ingest_url, json=envelope, timeout=aiohttp.ClientTimeout(total=1.5)):
                    pass
            except Exception:
                pass

    def emit_async(self, event: str, data: dict[str, Any]) -> None:
        envelope = {"event": event, "data": data}
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._publish(envelope))
        except RuntimeError:
            pass

    def handle_user_state_changed(self, new_state: str) -> None:
        now = time.perf_counter()
        if new_state == "speaking":
            if self._has_llm or self._has_tts:
                self._reset_turn()
            self._user_speech_start_perf = now
            self.emit_async("status", {"status": "listening", "framework": "livekit"})
        elif new_state == "listening":
            self.emit_async("status", {"status": "thinking", "framework": "livekit"})

    def handle_agent_state_changed(self, new_state: str) -> None:
        if new_state == "thinking":
            self.emit_async("status", {"status": "thinking", "framework": "livekit"})
        elif new_state == "speaking":
            self.emit_async("status", {"status": "speaking", "framework": "livekit"})
        elif new_state == "listening":
            self.emit_async("status", {"status": "connected", "framework": "livekit"})

    def handle_user_transcription(self, transcript: str, is_final: bool) -> None:
        if not transcript.strip():
            return
        now = time.perf_counter()
        if self._user_speech_start_perf is not None:
            elapsed_ms = (now - self._user_speech_start_perf) * 1000.0
            if self._stt_ttfb_ms == 0.0:
                self._stt_ttfb_ms = elapsed_ms
                self.emit_async("stage_metric", {"framework": "livekit", "stage": "stt_ttfb_ms", "value_ms": round(elapsed_ms, 1)})
            if is_final:
                self._stt_final_ms = elapsed_ms
        if is_final:
            self._user_text = transcript.strip()
        self.emit_async(
            "transcript",
            {
                "speaker": "user",
                "text": transcript.strip(),
                "is_final": is_final,
                "timestamp": time.time(),
                "framework": "livekit",
            },
        )

    def handle_conversation_item(self, role: str, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        if role == "user":
            self._user_text = clean
        elif role == "assistant":
            self._assistant_text = clean
            self.emit_async(
                "transcript",
                {
                    "speaker": "assistant",
                    "text": clean,
                    "is_final": True,
                    "timestamp": time.time(),
                    "framework": "livekit",
                },
            )
            self._maybe_emit_turn()

    def handle_metrics_collected(self, metric: Any) -> None:
        mtype = getattr(metric, "type", type(metric).__name__).lower()

        if "vad" in mtype:
            count = max(1, int(getattr(metric, "inference_count", 1) or 1))
            total_s = float(getattr(metric, "inference_duration_total", 0.0) or 0.0)
            ms = (total_s / count) * 1000.0
            if ms > 0:
                self._vad_latency_ms = ms
                self.emit_async("stage_metric", {"framework": "livekit", "stage": "vad_latency_ms", "value_ms": round(ms, 1)})
        elif "stt" in mtype:
            dur_s = float(getattr(metric, "duration", 0.0) or 0.0)
            if dur_s > 0 and self._stt_ttfb_ms == 0.0:
                self._stt_ttfb_ms = dur_s * 1000.0
                self.emit_async("stage_metric", {"framework": "livekit", "stage": "stt_ttfb_ms", "value_ms": round(self._stt_ttfb_ms, 1)})
        elif "eou" in mtype:
            eou_s = float(getattr(metric, "end_of_utterance_delay", 0.0) or 0.0)
            tx_s = float(getattr(metric, "transcription_delay", 0.0) or 0.0)
            self._turn_detection_ms = max(0.0, eou_s * 1000.0)
            if tx_s > 0:
                self._stt_final_ms = tx_s * 1000.0
            self._eou_perf = time.perf_counter()
            rounded_eou = round(self._turn_detection_ms, 1)
            self.emit_async("stage_metric", {"framework": "livekit", "stage": "turn_detection_ms", "value_ms": rounded_eou})
            self.emit_async("stage_metric", {"framework": "livekit", "stage": "eou_wait_ms", "value_ms": rounded_eou})
        elif "llm" in mtype:
            ttft_s = float(getattr(metric, "ttft", 0.0) or 0.0)
            dur_s = float(getattr(metric, "duration", 0.0) or 0.0)
            self._llm_ttft_ms = max(0.0, ttft_s * 1000.0)
            self._llm_total_ms = max(0.0, dur_s * 1000.0)
            self._has_llm = True
            self.emit_async("stage_metric", {"framework": "livekit", "stage": "llm_ttft_ms", "value_ms": round(self._llm_ttft_ms, 1)})
        elif "tts" in mtype:
            ttfb_s = float(getattr(metric, "ttfb", 0.0) or 0.0)
            self._tts_ttfb_ms = max(0.0, ttfb_s * 1000.0)
            self._has_tts = True
            self.emit_async("stage_metric", {"framework": "livekit", "stage": "tts_ttfb_ms", "value_ms": round(self._tts_ttfb_ms, 1)})
            self._maybe_emit_turn()
        elif "interruption" in mtype:
            delay_s = float(getattr(metric, "detection_delay", 0.0) or 0.0)
            if delay_s > 0:
                self._interruption_ms = delay_s * 1000.0
                logger.info("INTERRUPT [livekit] | delay=%.1fms", self._interruption_ms)
                self.emit_async("interruption", {"framework": "livekit", "interruption_ms": round(self._interruption_ms, 1)})

    def _maybe_emit_turn(self) -> None:
        if not (self._has_llm and self._has_tts):
            return
        if not self._assistant_text:
            return

        self.turn_id += 1
        eou_wait_ms = self._turn_detection_ms
        llm_plus_tts_ms = self._llm_ttft_ms + self._tts_ttfb_ms
        e2e_ms = eou_wait_ms + llm_plus_tts_ms
        turn = TurnMetrics(
            turn_id=self.turn_id,
            framework="livekit",
            eagerness=self.eagerness,
            timestamp=time.time(),
            vad_latency_ms=round(self._vad_latency_ms or 32.0, 1),
            stt_ttfb_ms=round(self._stt_ttfb_ms, 1),
            stt_final_ms=round(self._stt_final_ms, 1),
            turn_detection_ms=round(self._turn_detection_ms, 1),
            eou_wait_ms=round(eou_wait_ms, 1),
            llm_ttft_ms=round(self._llm_ttft_ms, 1),
            llm_total_ms=round(self._llm_total_ms, 1),
            tts_ttfb_ms=round(self._tts_ttfb_ms, 1),
            llm_plus_tts_ms=round(llm_plus_tts_ms, 1),
            end_to_end_ms=round(e2e_ms, 1),
            interruption_ms=round(self._interruption_ms, 1) if self._interruption_ms is not None else None,
            user_text=self._user_text,
            assistant_text=self._assistant_text,
            model_llm=self.llm_model,
            model_tts=self.tts_model,
            turn_detector="Built-in Turn Detector",
        )
        logger.info(
            "TURN #%d [livekit] | vad=%.1fms stt_ttfb=%.1fms eou_wait=%.1fms llm_ttft=%.1fms tts_ttfb=%.1fms llm_plus_tts=%.1fms e2e=%.1fms",
            turn.turn_id,
            turn.vad_latency_ms,
            turn.stt_ttfb_ms,
            turn.eou_wait_ms or 0.0,
            turn.llm_ttft_ms,
            turn.tts_ttfb_ms,
            turn.llm_plus_tts_ms or 0.0,
            turn.end_to_end_ms,
        )
        self.emit_async("turn_complete", turn.model_dump())
        self._reset_turn()

    async def close(self) -> None:
        if self._http_session is not None and not self._http_session.closed:
            await self._http_session.close()
