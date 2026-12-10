"""Pipecat voice bot pipeline using Deepgram STT, Smart Turn v3, Groq LLM, and Deepgram Flux TTS."""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

# Ensure shared package is importable whether run from repo root or pipecat-server/
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import (  # noqa: E402
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_MODEL,
    SYSTEM_PROMPT,
    clamp_eagerness,
    configure_ssl,
    get_pipecat_stop_secs,
    resolve_groq_model,
)

configure_ssl()

from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3  # noqa: E402
from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.audio.vad.vad_analyzer import VADParams  # noqa: E402
from pipecat.frames.frames import (  # noqa: E402
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterimTranscriptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADParamsUpdateFrame,
)
from pipecat.pipeline.pipeline import Pipeline  # noqa: E402
from pipecat.pipeline.runner import PipelineRunner  # noqa: E402
from pipecat.pipeline.task import PipelineParams, PipelineTask  # noqa: E402
from pipecat.processors.aggregators.llm_context import LLMContext  # noqa: E402
from pipecat.processors.aggregators.llm_response_universal import (  # noqa: E402
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor  # noqa: E402
from pipecat.services.deepgram.flux.tts import DeepgramFluxTTSService  # noqa: E402
from pipecat.services.deepgram.flux.tts_base import DeepgramFluxTTSSettings  # noqa: E402
from pipecat.services.deepgram.stt import DeepgramSTTService, DeepgramSTTSettings  # noqa: E402
from pipecat.services.groq.llm import GroqLLMService, GroqLLMSettings  # noqa: E402
from pipecat.transports.base_transport import BaseTransport, TransportParams  # noqa: E402
from pipecat.turns.user_start import VADUserTurnStartStrategy  # noqa: E402
from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy  # noqa: E402
from pipecat.turns.user_turn_strategies import UserTurnStrategies  # noqa: E402

logger = logging.getLogger("pipecat-bot")

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


class TranscriptEventProcessor(FrameProcessor):
    """Lightweight frame observer that forwards transcript & status events to the server."""

    def __init__(self, emit_event: Optional[EventCallback] = None) -> None:
        super().__init__()
        self._emit_event = emit_event
        self._assistant_buffer: list[str] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        if self._emit_event is not None:
            now = time.time()
            if isinstance(frame, UserStartedSpeakingFrame):
                await self._emit_event({"event": "status", "data": {"status": "listening", "framework": "pipecat"}})
            elif isinstance(frame, UserStoppedSpeakingFrame):
                await self._emit_event({"event": "status", "data": {"status": "thinking", "framework": "pipecat"}})
            elif isinstance(frame, InterimTranscriptionFrame) and frame.text.strip():
                await self._emit_event({
                    "event": "transcript",
                    "data": {
                        "speaker": "user",
                        "text": frame.text,
                        "is_final": False,
                        "timestamp": now,
                        "framework": "pipecat",
                    },
                })
            elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
                await self._emit_event({
                    "event": "transcript",
                    "data": {
                        "speaker": "user",
                        "text": frame.text,
                        "is_final": True,
                        "timestamp": now,
                        "framework": "pipecat",
                    },
                })
            elif isinstance(frame, LLMFullResponseStartFrame):
                self._assistant_buffer.clear()
            elif isinstance(frame, LLMTextFrame) and frame.text:
                self._assistant_buffer.append(frame.text)
                await self._emit_event({
                    "event": "transcript",
                    "data": {
                        "speaker": "assistant",
                        "text": "".join(self._assistant_buffer),
                        "is_final": False,
                        "timestamp": now,
                        "framework": "pipecat",
                    },
                })
            elif isinstance(frame, LLMFullResponseEndFrame):
                full_text = "".join(self._assistant_buffer).strip()
                if full_text:
                    await self._emit_event({
                        "event": "transcript",
                        "data": {
                            "speaker": "assistant",
                            "text": full_text,
                            "is_final": True,
                            "timestamp": now,
                            "framework": "pipecat",
                        },
                    })
                self._assistant_buffer.clear()
            elif isinstance(frame, BotStartedSpeakingFrame):
                await self._emit_event({"event": "status", "data": {"status": "speaking", "framework": "pipecat"}})
            elif isinstance(frame, BotStoppedSpeakingFrame):
                await self._emit_event({"event": "status", "data": {"status": "connected", "framework": "pipecat"}})

        await self.push_frame(frame, direction)


def build_transport(transport_config: dict[str, Any]) -> BaseTransport:
    """Create either SmallWebRTCTransport or DailyTransport from transport_config."""
    mode = transport_config.get("mode", "smallwebrtc")
    if mode == "daily":
        from pipecat.transports.daily.transport import DailyParams, DailyTransport

        return DailyTransport(
            room_url=transport_config["room_url"],
            token=transport_config.get("token"),
            bot_name="Pipecat Voice Agent",
            params=DailyParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                audio_in_sample_rate=16000,
                audio_out_sample_rate=24000,
            ),
        )

    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    return SmallWebRTCTransport(
        webrtc_connection=transport_config["webrtc_connection"],
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=16000,
            audio_out_sample_rate=24000,
        ),
    )


async def update_task_eagerness(task: PipelineTask, eagerness: int) -> float:
    """Dynamically update Silero VAD stop_secs on a running Pipecat PipelineTask."""
    stop_secs = get_pipecat_stop_secs(eagerness)
    await task.queue_frame(VADParamsUpdateFrame(params=VADParams(stop_secs=stop_secs)))
    return stop_secs


async def create_pipecat_bot(
    transport_config: dict[str, Any],
    eagerness: int = 3,
    emit_event: Optional[EventCallback] = None,
    on_task_created: Optional[Callable[[PipelineTask], None]] = None,
    extra_processors: Optional[dict[str, FrameProcessor]] = None,
) -> None:
    """Create and run the Pipecat voice pipeline."""
    eagerness = clamp_eagerness(eagerness)
    stop_secs = get_pipecat_stop_secs(eagerness)
    llm_model = resolve_groq_model()

    deepgram_key = os.getenv("DEEPGRAM_API_KEY", "")
    groq_key = os.getenv("GROQ_API_KEY", "")
    if not deepgram_key or not groq_key:
        raise RuntimeError("DEEPGRAM_API_KEY and GROQ_API_KEY must be configured in .env")

    transport = build_transport(transport_config)

    stt = DeepgramSTTService(
        api_key=deepgram_key,
        settings=DeepgramSTTSettings(
            model=DEFAULT_STT_MODEL,
            language="en",
            interim_results=True,
            punctuate=True,
        ),
    )

    llm_kwargs: dict[str, Any] = {"model": llm_model}
    if "qwen" in llm_model:
        llm_kwargs["reasoning_effort"] = "none"
    elif "gpt-oss" in llm_model:
        llm_kwargs["reasoning_effort"] = "low"

    llm = GroqLLMService(
        api_key=groq_key,
        settings=GroqLLMSettings(**llm_kwargs),
    )

    tts = DeepgramFluxTTSService(
        api_key=deepgram_key,
        sample_rate=24000,
        settings=DeepgramFluxTTSSettings(voice=DEFAULT_TTS_MODEL),
    )

    context = LLMContext([{"role": "system", "content": SYSTEM_PROMPT}])
    vad_analyzer = SileroVADAnalyzer(params=VADParams(stop_secs=stop_secs))
    turn_analyzer = LocalSmartTurnAnalyzerV3()

    context_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=vad_analyzer,
            user_turn_strategies=UserTurnStrategies(
                start=[VADUserTurnStartStrategy()],
                stop=[TurnAnalyzerUserTurnStopStrategy(turn_analyzer=turn_analyzer)],
            ),
        ),
    )

    transcript_observer = TranscriptEventProcessor(emit_event=emit_event)
    procs = extra_processors or {}

    stages: list[FrameProcessor] = [transport.input()]
    if "pre_stt" in procs:
        stages.append(procs["pre_stt"])
    stages.append(stt)
    if "post_stt" in procs:
        stages.append(procs["post_stt"])
    stages.append(context_aggregator.user())
    if "post_turn" in procs:
        stages.append(procs["post_turn"])
    stages.append(llm)
    if "post_llm" in procs:
        stages.append(procs["post_llm"])
    stages.append(tts)
    stages.append(transcript_observer)
    if "post_tts" in procs:
        stages.append(procs["post_tts"])
    stages.append(transport.output())
    stages.append(context_aggregator.assistant())

    pipeline = Pipeline(stages)
    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            enable_metrics=True,
            enable_usage_metrics=True,
            audio_in_sample_rate=16000,
            audio_out_sample_rate=24000,
        ),
    )

    if on_task_created is not None:
        on_task_created(task)

    @transport.event_handler("on_client_connected")
    async def on_client_connected(_transport: Any, _client: Any) -> None:
        logger.info("Client connected to Pipecat (%s, llm=%s, stop_secs=%s)", transport_config.get("mode"), llm_model, stop_secs)
        if emit_event is not None:
            await emit_event({
                "event": "status",
                "data": {
                    "status": "connected",
                    "framework": "pipecat",
                    "llm_model": llm_model,
                    "tts_model": DEFAULT_TTS_MODEL,
                    "eagerness": eagerness,
                    "stop_secs": stop_secs,
                },
            })

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport: Any, _client: Any) -> None:
        logger.info("Client disconnected from Pipecat")
        if emit_event is not None:
            await emit_event({"event": "status", "data": {"status": "disconnected", "framework": "pipecat"}})
        await task.cancel()

    runner = PipelineRunner(handle_sigint=False)
    await runner.run(task)
