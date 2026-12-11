"""LiveKit Agents voice worker using Deepgram Nova-3 STT, Groq LLM, Deepgram Flux TTS, and Silero VAD."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import (  # noqa: E402
    DEFAULT_PIPER_VOICE,
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_PROVIDER,
    SYSTEM_PROMPT,
    clamp_eagerness,
    configure_ssl,
    get_livekit_endpointing_delays,
    normalize_tts_choice,
    resolve_groq_model,
)

configure_ssl()

from livekit.agents import Agent, AgentSession, JobContext, JobProcess, WorkerOptions, cli  # noqa: E402
from livekit.plugins import deepgram, groq, silero  # noqa: E402

from metrics_collector import LiveKitMetricsCollector  # noqa: E402
from local_piper_tts import PiperLiveKitTTS, load_piper_voice  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("livekit-agent")


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()
    load_piper_voice(DEFAULT_PIPER_VOICE)


def _parse_room_config(room_metadata: str | None) -> tuple[int, str]:
    eagerness = clamp_eagerness(int(os.getenv("EAGERNESS", "3")))
    tts_provider = DEFAULT_TTS_PROVIDER
    if room_metadata:
        try:
            parsed = json.loads(room_metadata)
            if "eagerness" in parsed:
                eagerness = clamp_eagerness(int(parsed["eagerness"]))
            if "tts_provider" in parsed and parsed["tts_provider"]:
                tts_provider = str(parsed["tts_provider"])
        except Exception:
            pass
    return eagerness, tts_provider


def build_tts_service(tts_choice: str = DEFAULT_TTS_PROVIDER):
    """Build LiveKit TTS service for Piper (local), Deepgram Aura, or Deepgram Flux."""
    provider, model = normalize_tts_choice(tts_choice)
    if provider == "piper":
        return PiperLiveKitTTS(voice_id=model)
    if provider == "deepgram-flux":
        return deepgram.TTSv2(model=model, sample_rate=24000)
    return deepgram.TTS(model=model, sample_rate=24000)


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    eagerness, tts_choice = _parse_room_config(getattr(ctx.room, "metadata", None))
    tts_provider, tts_model = normalize_tts_choice(tts_choice)
    min_delay, max_delay = get_livekit_endpointing_delays(eagerness)
    llm_model = resolve_groq_model()

    llm_kwargs: dict[str, Any] = {"model": llm_model}
    if "qwen" in llm_model:
        llm_kwargs["reasoning_effort"] = "none"
    elif "gpt-oss" in llm_model:
        llm_kwargs["reasoning_effort"] = "low"

    session = AgentSession(
        stt=deepgram.STT(
            model=DEFAULT_STT_MODEL,
            language="en",
            punctuate=True,
            interim_results=True,
        ),
        llm=groq.LLM(**llm_kwargs),
        tts=build_tts_service(tts_provider),
        vad=ctx.proc.userdata.get("vad") or silero.VAD.load(),
        min_endpointing_delay=min_delay,
        max_endpointing_delay=max_delay,
        allow_interruptions=True,
    )

    collector = LiveKitMetricsCollector(
        room=ctx.room,
        eagerness=eagerness,
        llm_model=llm_model,
        tts_model=f"{tts_provider}:{tts_model}",
    )

    @session.on("metrics_collected")
    def on_metrics(ev: Any) -> None:
        collector.handle_metrics_collected(getattr(ev, "metrics", ev))

    @session.on("user_input_transcribed")
    def on_user_transcribed(ev: Any) -> None:
        collector.handle_user_transcription(
            getattr(ev, "transcript", ""),
            bool(getattr(ev, "is_final", False)),
        )

    @session.on("conversation_item_added")
    def on_item_added(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if item is None:
            return
        role = str(getattr(item, "role", ""))
        text = getattr(item, "text_content", None)
        if callable(text):
            text = text()
        if not text:
            content = getattr(item, "content", [])
            if isinstance(content, list):
                text = " ".join(str(c) for c in content)
            else:
                text = str(content)
        collector.handle_conversation_item(role, str(text or ""))

    @session.on("user_state_changed")
    def on_user_state(ev: Any) -> None:
        collector.handle_user_state_changed(str(getattr(ev, "new_state", "")))

    @session.on("agent_state_changed")
    def on_agent_state(ev: Any) -> None:
        collector.handle_agent_state_changed(str(getattr(ev, "new_state", "")))

    @ctx.room.on("data_received")
    def on_data_received(packet: Any) -> None:
        try:
            payload = json.loads(packet.data.decode("utf-8"))
            if payload.get("type") == "set_eagerness":
                new_eag = clamp_eagerness(int(payload["eagerness"]))
                new_min, new_max = get_livekit_endpointing_delays(new_eag)
                collector.eagerness = new_eag
                session.options.min_endpointing_delay = new_min
                session.options.max_endpointing_delay = new_max
                logger.info("Updated LiveKit eagerness=%s (min=%s, max=%s)", new_eag, new_min, new_max)
        except Exception:
            pass

    @session.on("close")
    def on_session_close(_ev: Any) -> None:
        import asyncio

        asyncio.create_task(collector.close())

    agent = Agent(instructions=SYSTEM_PROMPT)
    await session.start(agent=agent, room=ctx.room)
    collector.emit_async(
        "status",
        {
            "status": "connected",
            "framework": "livekit",
            "llm_model": llm_model,
            "tts_provider": tts_provider,
            "tts_model": tts_model,
            "eagerness": eagerness,
        },
    )
    await session.say("Hi! I'm a voice assistant powered by LiveKit. How can I help?")


if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
        )
    )
