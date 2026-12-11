"""Automated test suite for Voice Agent Arena backend modules and servers."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.config import (  # noqa: E402
    DEFAULT_LLM_MODEL,
    DEFAULT_PIPER_VOICE,
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_MODEL,
    DEFAULT_TTS_PROVIDER,
    clamp_eagerness,
    get_livekit_endpointing_delays,
    get_pipecat_stop_secs,
    normalize_tts_choice,
)
from shared.metrics_schema import MetricsEnvelope, TurnMetrics  # noqa: E402


def _load_module(name: str, file_path: Path):
    sys.modules.pop("metrics_collector", None)
    spec = importlib.util.spec_from_file_location(name, file_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(file_path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        if sys.path[0] == str(file_path.parent):
            sys.path.pop(0)
    return mod


def test_shared_config_eagerness_mappings():
    assert DEFAULT_STT_MODEL == "nova-3"
    assert DEFAULT_LLM_MODEL == "qwen/qwen3.8-27b"
    assert DEFAULT_TTS_PROVIDER == "piper"
    assert DEFAULT_PIPER_VOICE == "en_US-lessac-medium"
    assert DEFAULT_TTS_MODEL == "aura-asteria-en"

    assert normalize_tts_choice("piper") == ("piper", "en_US-lessac-medium")
    assert normalize_tts_choice("deepgram-aura") == ("deepgram-aura", "aura-asteria-en")
    assert normalize_tts_choice("deepgram-flux") == ("deepgram-flux", "flux-haley-en")

    assert clamp_eagerness(0) == 1
    assert clamp_eagerness(99) == 5

    assert get_pipecat_stop_secs(1) == 0.5
    assert get_pipecat_stop_secs(3) == 0.3
    assert get_pipecat_stop_secs(5) == 0.1

    assert get_livekit_endpointing_delays(1) == (0.8, 1.3)
    assert get_livekit_endpointing_delays(3) == (0.4, 0.9)
    assert get_livekit_endpointing_delays(5) == (0.1, 0.6)


def test_metrics_schema_roundtrip():
    turn = TurnMetrics(
        turn_id=1,
        framework="pipecat",
        eagerness=3,
        timestamp=1700000000.0,
        vad_latency_ms=42.0,
        stt_ttfb_ms=95.0,
        stt_final_ms=140.0,
        turn_detection_ms=12.0,
        llm_ttft_ms=145.0,
        llm_total_ms=290.0,
        tts_ttfb_ms=78.0,
        end_to_end_ms=235.0,
        interruption_ms=None,
        user_text="Hello there",
        assistant_text="Hi! How can I help?",
    )
    env = MetricsEnvelope(event="turn_complete", data=turn.model_dump())
    assert env.event == "turn_complete"
    assert env.data["end_to_end_ms"] == 235.0


def test_pipecat_metrics_collector_turn_flow():
    from pipecat.frames.frames import (
        BotStartedSpeakingFrame,
        BotStoppedSpeakingFrame,
        InputAudioRawFrame,
        InterimTranscriptionFrame,
        LLMFullResponseEndFrame,
        LLMFullResponseStartFrame,
        LLMTextFrame,
        MetricsFrame,
        TTSAudioRawFrame,
        TTSStartedFrame,
        TranscriptionFrame,
        UserStartedSpeakingFrame,
        UserStoppedSpeakingFrame,
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )
    from pipecat.metrics.metrics import SmartTurnMetricsData, TTFBMetricsData

    pipecat_metrics_mod = _load_module(
        "pipecat_metrics_collector",
        REPO_ROOT / "pipecat-server" / "metrics_collector.py",
    )

    events: list[dict] = []

    async def capture(ev: dict) -> None:
        events.append(ev)

    tracker, _ = pipecat_metrics_mod.create_stage_collectors(
        callback=capture,
        eagerness=4,
        llm_model="qwen/qwen3.8-27b",
    )

    async def simulate() -> None:
        await tracker.handle_frame("pre_stt", InputAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1))
        await tracker.handle_frame("post_turn", VADUserStartedSpeakingFrame())
        await tracker.handle_frame("post_turn", UserStartedSpeakingFrame())
        await tracker.handle_frame("post_stt", InterimTranscriptionFrame(text="Hi", user_id="u1", timestamp=""))
        await tracker.handle_frame("post_stt", TranscriptionFrame(text="Hi there", user_id="u1", timestamp=""))
        await tracker.handle_frame("post_turn", VADUserStoppedSpeakingFrame())
        await tracker.handle_frame("post_turn", UserStoppedSpeakingFrame())
        await tracker.handle_frame(
            "post_turn",
            MetricsFrame(
                data=[
                    SmartTurnMetricsData(
                        processor="LocalSmartTurnAnalyzerV3",
                        is_complete=True,
                        probability=0.95,
                        e2e_processing_time_ms=14.2,
                        inference_time_ms=12.1,
                        server_total_time_ms=14.2,
                    )
                ]
            ),
        )
        await tracker.handle_frame("post_llm", LLMFullResponseStartFrame())
        await tracker.handle_frame("post_llm", LLMTextFrame(text="Hello! "))
        await tracker.handle_frame(
            "post_llm",
            MetricsFrame(data=[TTFBMetricsData(processor="GroqLLMService", value=0.11)]),
        )
        await tracker.handle_frame("post_tts", TTSStartedFrame())
        await tracker.handle_frame(
            "post_tts",
            MetricsFrame(data=[TTFBMetricsData(processor="DeepgramFluxTTSService", value=0.07)]),
        )
        await tracker.handle_frame("post_tts", TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=24000, num_channels=1))
        await tracker.handle_frame("post_llm", LLMFullResponseEndFrame())
        await tracker.handle_frame("post_tts", BotStartedSpeakingFrame())
        await tracker.handle_frame("post_tts", BotStoppedSpeakingFrame())

        # Second turn to verify turn state resets cleanly across consecutive turns
        await tracker.handle_frame("post_turn", VADUserStartedSpeakingFrame())
        await tracker.handle_frame("post_turn", UserStartedSpeakingFrame())
        await tracker.handle_frame("post_stt", TranscriptionFrame(text="Follow up", user_id="u1", timestamp=""))
        await tracker.handle_frame("post_turn", UserStoppedSpeakingFrame())
        await tracker.handle_frame("post_llm", LLMFullResponseStartFrame())
        await tracker.handle_frame("post_llm", LLMTextFrame(text="Sure!"))
        await tracker.handle_frame(
            "post_llm",
            MetricsFrame(data=[TTFBMetricsData(processor="GroqLLMService", value=0.09)]),
        )
        await tracker.handle_frame("post_tts", TTSStartedFrame())
        await tracker.handle_frame(
            "post_tts",
            MetricsFrame(data=[TTFBMetricsData(processor="DeepgramFluxTTSService", value=0.06)]),
        )
        await tracker.handle_frame("post_tts", TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=24000, num_channels=1))
        await tracker.handle_frame("post_llm", LLMFullResponseEndFrame())
        await tracker.handle_frame("post_tts", BotStartedSpeakingFrame())
        await tracker.handle_frame("post_tts", BotStoppedSpeakingFrame())

    asyncio.run(simulate())

    turn_events = [e for e in events if e["event"] == "turn_complete"]
    assert len(turn_events) == 2
    data = turn_events[0]["data"]
    assert data["framework"] == "pipecat"
    assert data["eagerness"] == 4
    assert data["user_text"] == "Hi there"
    assert data["assistant_text"] == "Hello!"
    assert data["turn_detection_ms"] == 12.1
    assert data["llm_ttft_ms"] == 110.0
    assert data["tts_ttfb_ms"] == 70.0
    assert data["llm_plus_tts_ms"] == 180.0
    assert data["end_to_end_ms"] >= 0

    turn2 = turn_events[1]["data"]
    assert turn2["turn_id"] == 2
    assert turn2["user_text"] == "Follow up"
    assert turn2["assistant_text"] == "Sure!"
    assert turn2["llm_ttft_ms"] == 90.0
    assert turn2["tts_ttfb_ms"] == 60.0


def test_livekit_metrics_collector_turn_flow():
    lk_metrics_mod = _load_module(
        "lk_metrics_collector",
        REPO_ROOT / "livekit-server" / "metrics_collector.py",
    )

    collector = lk_metrics_mod.LiveKitMetricsCollector(
        room=None,
        eagerness=2,
        llm_model="qwen/qwen3.8-27b",
        server_ingest_url="",
    )

    published: list[tuple[str, dict]] = []
    collector.emit_async = lambda event, data: published.append((event, data))  # type: ignore[method-assign]

    collector.handle_user_state_changed("speaking")
    collector.handle_user_transcription("How are you?", True)
    collector.handle_metrics_collected(SimpleNamespace(type="vad_metrics", inference_duration_total=0.05, inference_count=2))
    collector.handle_metrics_collected(SimpleNamespace(type="eou_metrics", end_of_utterance_delay=0.18, transcription_delay=0.09))
    collector.handle_metrics_collected(SimpleNamespace(type="llm_metrics", ttft=0.12, duration=0.25))
    collector.handle_metrics_collected(SimpleNamespace(type="tts_metrics", ttfb=0.08))
    collector.handle_conversation_item("assistant", "I am doing great, thanks!")

    turns = [d for ev, d in published if ev == "turn_complete"]
    assert len(turns) == 1
    t = turns[0]
    assert t["framework"] == "livekit"
    assert t["eagerness"] == 2
    assert t["turn_detection_ms"] == 180.0
    assert t["eou_wait_ms"] == 180.0
    assert t["llm_ttft_ms"] == 120.0
    assert t["tts_ttfb_ms"] == 80.0
    assert t["llm_plus_tts_ms"] == 200.0
    assert t["end_to_end_ms"] == 380.0
    assert t["user_text"] == "How are you?"
    assert t["assistant_text"] == "I am doing great, thanks!"


def test_pipecat_server_endpoints():
    pipecat_server = _load_module(
        "pipecat_server_app",
        REPO_ROOT / "pipecat-server" / "server.py",
    )
    client = TestClient(pipecat_server.app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["framework"] == "pipecat"

    start = client.post("/start", json={"eagerness": 4})
    assert start.status_code == 200
    assert start.json()["transport"] == "smallwebrtc"
    assert start.json()["stop_secs"] == 0.2

    eag = client.post("/eagerness", json={"eagerness": 5})
    assert eag.status_code == 200
    assert eag.json() == {"eagerness": 5, "stop_secs": 0.1}

    tts_res = client.post("/tts", json={"tts_provider": "deepgram-aura"})
    assert tts_res.status_code == 200
    assert tts_res.json() == {"tts_provider": "deepgram-aura", "tts_model": "aura-asteria-en"}

    with client.websocket_connect("/ws/metrics") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "status"
        assert msg["data"]["status"] == "ws_ready"


def test_tts_service_selection():
    from pipecat.services.deepgram.flux.tts import DeepgramFluxTTSService
    from pipecat.services.deepgram.tts import DeepgramTTSService
    from pipecat.services.piper.tts import PiperTTSService
    from livekit.plugins import deepgram

    pipecat_bot = _load_module("pipecat_bot_tts", REPO_ROOT / "pipecat-server" / "bot.py")
    lk_agent = _load_module("lk_agent_tts", REPO_ROOT / "livekit-server" / "agent.py")
    lk_piper = _load_module("lk_piper_tts", REPO_ROOT / "livekit-server" / "local_piper_tts.py")

    assert isinstance(pipecat_bot.build_tts_service("test-key", "piper"), PiperTTSService)
    assert isinstance(pipecat_bot.build_tts_service("test-key", "deepgram-aura"), DeepgramTTSService)
    assert isinstance(pipecat_bot.build_tts_service("test-key", "deepgram-flux"), DeepgramFluxTTSService)

    lk_p = lk_agent.build_tts_service("piper")
    assert isinstance(lk_p, lk_piper.PiperLiveKitTTS)
    assert isinstance(lk_agent.build_tts_service("deepgram-aura"), deepgram.TTS)
    assert isinstance(lk_agent.build_tts_service("deepgram-flux"), deepgram.TTSv2)

    async def synth_check() -> list[bytes]:
        async with lk_p.synthesize("Hello world") as stream:
            return [ev.frame.data.tobytes() async for ev in stream]

    pcm_chunks = asyncio.run(synth_check())
    assert sum(len(c) for c in pcm_chunks) > 0


def test_livekit_server_endpoints(monkeypatch):
    lk_server = _load_module(
        "livekit_server_app",
        REPO_ROOT / "livekit-server" / "server.py",
    )
    client = TestClient(lk_server.app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["framework"] == "livekit"

    eag = client.post("/eagerness", json={"eagerness": 5})
    assert eag.status_code == 200
    assert eag.json()["min_endpointing_delay"] == 0.1

    tts_res = client.post("/tts", json={"tts_provider": "piper"})
    assert tts_res.status_code == 200
    assert tts_res.json() == {"tts_provider": "piper", "tts_model": "en_US-lessac-medium"}

    monkeypatch.setenv("LIVEKIT_URL", "wss://example.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "devkey")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "secretsecretsecretsecretsecretsecret")

    tok = client.post("/token", json={"room_name": "test-room", "eagerness": 4})
    assert tok.status_code == 200
    body = tok.json()
    assert body["room_name"] == "test-room"
    assert body["url"] == "wss://example.livekit.cloud"
    assert isinstance(body["token"], str) and len(body["token"]) > 20

    with client.websocket_connect("/ws/metrics") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "status"
        assert msg["data"]["status"] == "ws_ready"


def test_tts_service_selection():
    from pipecat.services.deepgram.flux.tts import DeepgramFluxTTSService
    from pipecat.services.deepgram.tts import DeepgramTTSService
    from livekit.plugins import deepgram

    pipecat_bot = _load_module("pipecat_bot_tts", REPO_ROOT / "pipecat-server" / "bot.py")
    lk_agent = _load_module("lk_agent_tts", REPO_ROOT / "livekit-server" / "agent.py")

    assert isinstance(pipecat_bot.build_tts_service("test-key", "aura-asteria-en"), DeepgramTTSService)
    assert isinstance(pipecat_bot.build_tts_service("test-key", "flux-haley-en"), DeepgramFluxTTSService)
    assert isinstance(lk_agent.build_tts_service("aura-asteria-en"), deepgram.TTS)
    assert isinstance(lk_agent.build_tts_service("flux-haley-en"), deepgram.TTSv2)
