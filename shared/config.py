"""Shared configuration for Pipecat and LiveKit voice agent servers."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# Load repository root .env if present
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def configure_ssl() -> None:
    """Configure macOS/Python TLS trust store using system certs or certifi."""
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        try:
            import certifi

            os.environ.setdefault("SSL_CERT_FILE", certifi.where())
            os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
        except Exception:
            pass


# Provider & Model Defaults
DEFAULT_STT_MODEL = os.getenv("DEEPGRAM_STT_MODEL", "nova-3")
DEFAULT_LLM_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
DEFAULT_TTS_PROVIDER = os.getenv("TTS_PROVIDER", "piper")
DEFAULT_PIPER_VOICE = os.getenv("PIPER_VOICE", "en_US-lessac-medium")
DEFAULT_TTS_MODEL = os.getenv("DEEPGRAM_TTS_MODEL", "aura-asteria-en")

TTS_PROVIDER_MODELS: dict[str, str] = {
    "piper": DEFAULT_PIPER_VOICE,
    "deepgram-aura": "aura-asteria-en",
    "deepgram-flux": "flux-haley-en",
}

SYSTEM_PROMPT = (
    "You are a helpful voice assistant. Keep responses concise — under 2 sentences. "
    "Be conversational and natural. Respond in English."
)

# Eagerness (1-5) mappings
# 1 = Very Patient, 5 = Very Eager
PIPECAT_STOP_SECS_MAP: dict[int, float] = {
    1: 0.5,
    2: 0.4,
    3: 0.3,
    4: 0.2,
    5: 0.1,
}

LIVEKIT_MIN_DELAY_MAP: dict[int, float] = {
    1: 0.8,
    2: 0.6,
    3: 0.4,
    4: 0.2,
    5: 0.1,
}

EAGERNESS_LABELS: dict[int, str] = {
    1: "Very Patient",
    2: "Patient",
    3: "Balanced",
    4: "Eager",
    5: "Very Eager",
}

SUB_500MS_TARGET_MS = 500


def clamp_eagerness(value: int) -> int:
    """Clamp eagerness integer to [1, 5]."""
    return max(1, min(5, int(value)))


def get_pipecat_stop_secs(eagerness: int) -> float:
    """Return Silero VAD stop_secs for the given eagerness level."""
    return PIPECAT_STOP_SECS_MAP[clamp_eagerness(eagerness)]


def get_livekit_endpointing_delays(eagerness: int) -> tuple[float, float]:
    """Return (min_endpointing_delay, max_endpointing_delay) for LiveKit."""
    min_delay = LIVEKIT_MIN_DELAY_MAP[clamp_eagerness(eagerness)]
    return min_delay, round(min_delay + 0.5, 2)


def normalize_tts_choice(choice: str | None = None) -> tuple[str, str]:
    """Return (provider_key, model_id) for 'piper', 'deepgram-aura', or 'deepgram-flux'."""
    raw = (choice or DEFAULT_TTS_PROVIDER).strip().lower()
    if raw in TTS_PROVIDER_MODELS:
        return raw, TTS_PROVIDER_MODELS[raw]
    if raw.startswith("flux-"):
        return "deepgram-flux", raw
    if raw.startswith("aura-"):
        return "deepgram-aura", raw
    if "_" in raw and "-" in raw:
        # e.g. en_US-lessac-medium
        return "piper", choice.strip()  # type: ignore[union-attr]
    return "piper", DEFAULT_PIPER_VOICE


def resolve_groq_model(preferred: str | None = None) -> str:
    """Return configured Groq model directly with zero startup network probe."""
    return preferred or DEFAULT_LLM_MODEL
