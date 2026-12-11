"""Local Piper TTS plugin adapter for LiveKit Agents."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Optional

from livekit.agents import APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS, tts, utils
from piper_tts import PiperVoice
from piper_tts.download_voices import download_voice

PIPER_CACHE_DIR = Path(os.path.expanduser("~/.cache/pipecat/piper"))
_VOICE_CACHE: dict[str, PiperVoice] = {}


def load_piper_voice(voice_id: str) -> PiperVoice:
    """Load (and cache) a local Piper ONNX voice model."""
    if voice_id in _VOICE_CACHE:
        return _VOICE_CACHE[voice_id]

    PIPER_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    model_path = PIPER_CACHE_DIR / f"{voice_id}.onnx"
    if not model_path.exists():
        download_voice(voice_id, PIPER_CACHE_DIR)

    voice = PiperVoice.load(model_path, use_cuda=False)
    _VOICE_CACHE[voice_id] = voice
    return voice


class PiperLiveKitTTS(tts.TTS):
    """LiveKit Agents TTS adapter backed by local Piper ONNX synthesis."""

    def __init__(self, voice_id: str = "en_US-lessac-medium") -> None:
        self._voice_id = voice_id
        self._voice = load_piper_voice(voice_id)
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=self._voice.config.sample_rate,
            num_channels=1,
        )

    @property
    def model(self) -> str:
        return self._voice_id

    @property
    def provider(self) -> str:
        return "piper"

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> tts.ChunkedStream:
        return _PiperChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class _PiperChunkedStream(tts.ChunkedStream):
    def __init__(
        self,
        *,
        tts: PiperLiveKitTTS,
        input_text: str,
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._piper_tts = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id=utils.shortuuid(),
            sample_rate=self._piper_tts.sample_rate,
            num_channels=1,
            mime_type="audio/pcm",
        )

        def _synthesize_all() -> list[bytes]:
            return [chunk.audio_int16_bytes for chunk in self._piper_tts._voice.synthesize(self._input_text)]

        chunks: list[bytes] = await asyncio.to_thread(_synthesize_all)
        for audio_bytes in chunks:
            if audio_bytes:
                output_emitter.push(audio_bytes)
        output_emitter.flush()
