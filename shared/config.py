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


# Provider & Model Defaults (aligned with dev_docs/voice-agent-dev-prompt.md)
DEFAULT_STT_MODEL = os.getenv("DEEPGRAM_STT_MODEL", "nova-3")
DEFAULT_LLM_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
DEFAULT_TTS_MODEL = os.getenv("DEEPGRAM_TTS_MODEL", "flux-haley-en")
FALLBACK_GROQ_MODELS = ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b")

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


def resolve_groq_model(preferred: str | None = None) -> str:
    """Return preferred Groq model if accessible on the API key, else a fast fallback."""
    model = preferred or DEFAULT_LLM_MODEL
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return model

    configure_ssl()
    try:
        import groq

        client = groq.Groq(api_key=api_key, timeout=5.0)
        available = {m.id for m in client.models.list().data}
        if model in available:
            return model
        for candidate in FALLBACK_GROQ_MODELS:
            if candidate in available:
                logger.warning(
                    "Configured Groq model '%s' is unavailable on this API key; using '%s' instead.",
                    model,
                    candidate,
                )
                return candidate
    except Exception as exc:
        logger.debug("Could not probe Groq models (%s); using '%s'.", exc, model)

    return model
