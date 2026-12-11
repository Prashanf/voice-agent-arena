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
    DEFAULT_TTS_PROVIDER,
    SYSTEM_PROMPT,
    clamp_eagerness,
    configure_ssl,
    get_pipecat_stop_secs,
    normalize_tts_choice,
    resolve_groq_model,
)

configure_ssl()

from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3  # noqa: E402
from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.audio.vad.vad_analyzer import VADParams  # noqa: E402
from pipecat.frames.frames import Frame, VADParamsUpdateFrame  # noqa: E402
from pipecat.pipeline.pipeline import Pipeline  # noqa: E402
from pipecat.pipeline.runner import PipelineRunner  # noqa: E402
from pipecat.pipeline.task import PipelineParams, PipelineTask  # noqa: E402
from pipecat.processors.aggregators.llm_context import LLMContext  # noqa: E402
from pipecat.processors.aggregators.llm_response_universal import (  # noqa: E402
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameProcessor  # noqa: E402
from pipecat.services.deepgram.flux.tts import DeepgramFluxTTSService  # noqa: E402
from pipecat.services.deepgram.flux.tts_base import DeepgramFluxTTSSettings  # noqa: E402
from pipecat.services.deepgram.stt import DeepgramSTTService, DeepgramSTTSettings  # noqa: E402
from pipecat.services.deepgram.tts import DeepgramTTSService, DeepgramTTSSettings  # noqa: E402
from pipecat.services.groq.llm import GroqLLMService, GroqLLMSettings  # noqa: E402
from pipecat.services.piper.tts import PiperTTSService, PiperTTSSettings  # noqa: E402
from pipecat.transports.base_transport import BaseTransport, TransportParams  # noqa: E402
from pipecat.turns.user_start import VADUserTurnStartStrategy  # noqa: E402
from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy  # noqa: E402
from pipecat.turns.user_turn_strategies import UserTurnStrategies  # noqa: E402

from metrics_collector import PipecatTurnTracker, create_stage_collectors  # noqa: E402

logger = logging.getLogger("pipecat-bot")

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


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


def build_tts_service(api_key: str, tts_choice: str = DEFAULT_TTS_PROVIDER):
    """Build Pipecat TTS service for Piper (local), Deepgram Aura, or Deepgram Flux."""
    provider, model = normalize_tts_choice(tts_choice)
    if provider == "piper":
        return PiperTTSService(settings=PiperTTSSettings(voice=model))
    if provider == "deepgram-flux":
        return DeepgramFluxTTSService(
            api_key=api_key,
            sample_rate=24000,
            settings=DeepgramFluxTTSSettings(voice=model),
        )
    return DeepgramTTSService(
        api_key=api_key,
        sample_rate=24000,
        settings=DeepgramTTSSettings(voice=model),
    )


async def create_pipecat_bot(
    transport_config: dict[str, Any],
    eagerness: int = 3,
    tts_provider: str = DEFAULT_TTS_PROVIDER,
    emit_event: Optional[EventCallback] = None,
    on_task_created: Optional[Callable[[PipelineTask], None]] = None,
    on_tracker_created: Optional[Callable[[PipecatTurnTracker], None]] = None,
) -> None:
    """Create and run the Pipecat voice pipeline."""
    eagerness = clamp_eagerness(eagerness)
    stop_secs = get_pipecat_stop_secs(eagerness)
    llm_model = resolve_groq_model()
    provider_key, tts_model = normalize_tts_choice(tts_provider)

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

    tts = build_tts_service(api_key=deepgram_key, tts_choice=tts_provider)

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

    tracker, procs = create_stage_collectors(
        callback=emit_event,
        eagerness=eagerness,
        llm_model=llm_model,
        tts_model=f"{provider_key}:{tts_model}",
    )
    if on_tracker_created is not None:
        on_tracker_created(tracker)

    stages: list[FrameProcessor] = [
        transport.input(),
        procs["pre_stt"],
        stt,
        procs["post_stt"],
        context_aggregator.user(),
        procs["post_turn"],
        llm,
        procs["post_llm"],
        tts,
        procs["post_tts"],
        transport.output(),
        context_aggregator.assistant(),
    ]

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
        logger.info(
            "Client connected to Pipecat (%s, llm=%s, tts=%s:%s, stop_secs=%s)",
            transport_config.get("mode"),
            llm_model,
            provider_key,
            tts_model,
            stop_secs,
        )
        if emit_event is not None:
            await emit_event({
                "event": "status",
                "data": {
                    "status": "connected",
                    "framework": "pipecat",
                    "llm_model": llm_model,
                    "tts_provider": provider_key,
                    "tts_model": tts_model,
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
