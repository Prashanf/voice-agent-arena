# Voice Agent Arena — Pipecat vs LiveKit

A side-by-side voice AI framework comparison application (**Pipecat** vs **LiveKit Agents**) using identical STT/LLM/TTS providers, real-time stage-by-stage latency instrumentation, adjustable turn-detection eagerness, and sub-500ms end-to-end voice response tracking.

## Tech Stack

| Component | Provider | Model / Details |
| --- | --- | --- |
| **STT** | Deepgram | `nova-3` (streaming, `interim_results=true`) |
| **LLM** | Groq | `llama-3.3-70b-versatile` (with automatic account fallback if unavailable) |
| **TTS** | Deepgram Flux | `flux-haley-en` via `/v2/speak` WebSocket |
| **VAD** | Silero VAD | Built into both frameworks |
| **Framework A** | Pipecat | Pipeline-based + Smart Turn v3 (`LocalSmartTurnAnalyzerV3`) + SmallWebRTC / Daily |
| **Framework B** | LiveKit Agents | Agent-based + built-in turn detector + LiveKit Rooms |
| **Frontend** | React + Vite + TypeScript | Tailwind CSS + Recharts |

## Project Structure

```
voice-agent-arena/
├── .env.example
├── docker-compose.yml
├── shared/
│   ├── config.py
│   └── metrics_schema.py
├── pipecat-server/        # Port 8001
├── livekit-server/        # Port 8002
└── frontend/              # Port 3000
```

## Setup

1. Copy `.env.example` to `.env` and populate your API keys (`DEEPGRAM_API_KEY`, `GROQ_API_KEY`, and optionally `LIVEKIT_URL`/`LIVEKIT_API_KEY`/`LIVEKIT_API_SECRET` or `DAILY_API_KEY`).
2. Use the Python virtual environment at `/Users/vishalsharma/Documents/Prashant/venvs/ml_env`.
3. Install frontend dependencies in `frontend/` with `npm install`.

## Running Locally

```bash
# Terminal 1: Pipecat server (port 8001)
cd voice-agent-arena
PYTHONPATH=. /Users/vishalsharma/Documents/Prashant/venvs/ml_env/bin/uvicorn server:app --app-dir pipecat-server --host 0.0.0.0 --port 8001

# Terminal 2: LiveKit API token/metrics server (port 8002)
PYTHONPATH=. /Users/vishalsharma/Documents/Prashant/venvs/ml_env/bin/uvicorn server:app --app-dir livekit-server --host 0.0.0.0 --port 8002

# Terminal 3: LiveKit Agent worker (when LIVEKIT_URL/KEY/SECRET are configured)
PYTHONPATH=. /Users/vishalsharma/Documents/Prashant/venvs/ml_env/bin/python livekit-server/agent.py dev

# Terminal 4: React frontend (port 3000)
cd frontend && npm run dev
```
