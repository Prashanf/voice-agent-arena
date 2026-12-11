# Voice Agent Arena — Architecture & Framework Research

**Repository:** `voice-agent-arena`  
**Related Benchmark Data:** [`benchmark-research.md`](./benchmark-research.md)  
**Date:** December 11, 2026

---

## 1. Overall Architecture & Tech Stack Built

**Voice Agent Arena** is a real-time side-by-side voice AI benchmarking application that runs the same Speech-to-Text (STT), Large Language Model (LLM), Voice Activity Detection (VAD), and Text-to-Speech (TTS) providers across two competing orchestration frameworks — **Pipecat** and **LiveKit Agents** — with live per-stage latency instrumentation, turn eagerness controls, and dynamic TTS switching.

### 1.1 High-Level System Architecture

```mermaid
flowchart LR
  User["Browser UI (React + Vite :3000)"]

  subgraph PipecatStack["Framework A: Pipecat Server (:8001)"]
    PAPI["FastAPI + SmallWebRTC / Daily"]
    PPipe["Pipeline: Input -> STT -> Silero VAD + Smart Turn v3 -> Groq LLM -> TTS -> Output"]
    PCol["5-Stage MetricsCollector"]
    PAPI --- PPipe --- PCol
  end

  subgraph LiveKitStack["Framework B: LiveKit (:8002 + Worker)"]
    LAPI["FastAPI Token & Metrics Bridge (:8002)"]
    LKCloud["LiveKit Cloud SFU (India South)"]
    LAgent["Agent Worker (agent.py): Silero VAD + EOU v1 + STT -> Groq LLM -> TTS"]
    LCol["LiveKitMetricsCollector"]
    LAPI --- LKCloud --- LAgent --- LCol
  end

  User <-->|"WebRTC Audio + /offer + /ws/metrics"| PAPI
  User <-->|"LiveKit SDK Audio/Data + /token + /ws/metrics"| LKCloud
  User <-->|"POST /token, /eagerness, /tts + WS"| LAPI
```

### 1.2 Directory & Module Breakdown

| Path | Role |
| --- | --- |
| [`shared/config.py`](../shared/config.py) | Shared provider/model defaults, eagerness-to-delay mappings, TTS normalization (`normalize_tts_choice`), and macOS TLS setup (`configure_ssl` via `truststore`/`certifi`). |
| [`shared/metrics_schema.py`](../shared/metrics_schema.py) | Common Pydantic schemas (`TurnMetrics`, `TranscriptEvent`, `MetricsEnvelope`) used identically by both backends and the frontend. |
| [`pipecat-server/bot.py`](../pipecat-server/bot.py) | Builds and runs the Pipecat `PipelineTask` (`SmallWebRTCTransport` default + optional `DailyTransport`, `SileroVADAnalyzer`, `LocalSmartTurnAnalyzerV3`, `DeepgramSTTService`, `GroqLLMService`, and switchable TTS). |
| [`pipecat-server/metrics_collector.py`](../pipecat-server/metrics_collector.py) | `PipecatTurnTracker` + 5 `MetricsCollector` frame processors (`pre_stt`, `post_stt`, `post_turn`, `post_llm`, `post_tts`) emitting real-time stage latencies, transcripts, barge-in flush times, and `turn_complete` summaries. |
| [`pipecat-server/server.py`](../pipecat-server/server.py) | FastAPI server (port `8001`) exposing `/health`, `/start`, `/offer` (`POST`/`PATCH` ICE trickle), `/stop`, `/eagerness`, `/tts`, and `/ws/metrics`, with automatic file + `loguru` logging to `logs/pipecat.log`. |
| [`livekit-server/agent.py`](../livekit-server/agent.py) | LiveKit Agents worker (`prewarm` + `entrypoint`) running `AgentSession` with `silero.VAD`, `deepgram.STT`, `groq.LLM`, switchable TTS, room-metadata config, and live eagerness updates over room data channel. |
| [`livekit-server/local_piper_tts.py`](../livekit-server/local_piper_tts.py) | Custom `livekit.agents.tts.TTS` (`ChunkedStream`) adapter wrapping local `piper_tts.PiperVoice` with in-memory model caching. |
| [`livekit-server/metrics_collector.py`](../livekit-server/metrics_collector.py) | Captures `VADMetrics`, `STTMetrics`, `EOUMetrics`, `LLMMetrics`, `TTSMetrics`, `InterruptionMetrics`, and transcripts; publishes over both LiveKit room data channel (`topic="metrics"`) and `/internal/metrics`. |
| [`livekit-server/server.py`](../livekit-server/server.py) | FastAPI server (port `8002`) issuing LiveKit JWT room tokens (`/token`), updating room metadata (`/eagerness`, `/tts`), and relaying `/internal/metrics` to `/ws/metrics`. |
| [`frontend/src/`](../frontend/src) | React 18 + TypeScript + Tailwind UI: [`App.tsx`](../frontend/src/App.tsx), [`FrameworkToggle.tsx`](../frontend/src/components/FrameworkToggle.tsx), [`TtsSelector.tsx`](../frontend/src/components/TtsSelector.tsx), [`EagernessSlider.tsx`](../frontend/src/components/EagernessSlider.tsx), [`VoiceAgent.tsx`](../frontend/src/components/VoiceAgent.tsx), [`MetricsPanel.tsx`](../frontend/src/components/MetricsPanel.tsx), [`MetricsHistory.tsx`](../frontend/src/components/MetricsHistory.tsx), [`TranscriptView.tsx`](../frontend/src/components/TranscriptView.tsx), [`usePipecat.ts`](../frontend/src/hooks/usePipecat.ts), [`useLiveKit.ts`](../frontend/src/hooks/useLiveKit.ts), and [`useMetrics.ts`](../frontend/src/hooks/useMetrics.ts). |
| [`tests/test_voice_arena.py`](../tests/test_voice_arena.py) | Automated `pytest` suite covering config mappings, schemas, Pipecat multi-turn & LiveKit metric collectors, TTS selection/synthesis, and FastAPI/WebSocket endpoints. |

### 1.3 Tech Stack

| Layer | Technology / Model | Details |
| --- | --- | --- |
| **Framework A** | `pipecat-ai 1.18.0` | Python pipeline framework, `SmallWebRTCTransport` (`aiortc 1.17.2`) / `DailyTransport`, `LocalSmartTurnAnalyzerV3` |
| **Framework B** | `livekit-agents 1.9.1` | Distributed worker & `AgentSession` over LiveKit Cloud SFU (`livekit 1.2.1`, `turn-detector-v1`) |
| **STT** | Deepgram `nova-3` | Streaming WebSocket, `interim_results=true`, `punctuate=true` |
| **LLM** | Groq `qwen/qwen3.8-27b` | `reasoning_effort="none"` (`~112–147 ms` warm TTFT; `61 ms` TCP RTT from host) |
| **TTS (Switchable Live)** | 1. **Piper** (`en_US-lessac-medium`, local ONNX)<br>2. **Deepgram Aura** (`aura-asteria-en`, `/v1/speak` WS)<br>3. **Deepgram Flux** (`flux-haley-en`, `/v2/speak` WS) | Selectable at runtime from the frontend header via `TtsSelector` |
| **VAD** | Silero VAD | Local ONNX model in both frameworks |
| **Backend APIs** | FastAPI + Uvicorn + WebSockets | Ports `8001` (Pipecat) and `8002` (LiveKit token/metrics bridge) |
| **Frontend** | React 18 + Vite 6 + TypeScript + Tailwind CSS + Recharts | Port `3000`; WebRTC mic/speaker via native `RTCPeerConnection` and `livekit-client` |

---

## 2. Pipecat vs LiveKit: Architectural & Operational Differences

Both Pipecat and LiveKit Agents solve the same core problem — streaming user audio through VAD → STT → Turn Detection → LLM → TTS → playback with barge-in support — yet they are built on fundamentally different execution models.

| Dimension | Pipecat (`pipecat-ai 1.18.0`) | LiveKit Agents (`livekit-agents 1.9.1`) |
| --- | --- | --- |
| **Core Abstraction** | **Linear Frame Pipeline:** Linked `FrameProcessor` nodes passing typed frames (`InputAudioRawFrame`, `TranscriptionFrame`, `LLMTextFrame`, `TTSAudioRawFrame`, `MetricsFrame`, `InterruptionFrame`) downstream/upstream. | **Event-Driven `AgentSession` + RoomIO:** High-level orchestrator (`AgentSession`) managing audio I/O, `TranscriptSynchronizer`, turn prediction, preemptive LLM generation, and session state events (`user_state_changed`, `agent_state_changed`, `metrics_collected`). |
| **Transport & Topology** | **Direct Server-in-the-Loop:** In `SmallWebRTCTransport`, the browser negotiates peer-to-peer WebRTC (`POST /offer`) directly with the Python FastAPI process running the pipeline. | **SFU + Separate Agent Worker:** Browser and Python worker both connect as participants to a LiveKit SFU media server/cloud; FastAPI (`8002`) only mints room tokens and forwards metadata, while `agent.py` receives dispatched jobs. |
| **Turn Detection** | **`LocalSmartTurnAnalyzerV3` (`smart-turn-v3.2-cpu.onnx`):** Runs acoustic/semantic end-of-turn classification after Silero VAD detects `stop_secs` silence (`~83–116 ms` inference). If classified `INCOMPLETE`, waits up to `3000 ms` silence before committing. | **Built-in `turn-detector-v1` + Endpointing Delays:** Predicts end-of-turn probability against language threshold (`0.3568` for `en`), gated by `min_endpointing_delay` / `max_endpointing_delay`, paired with **`preemptive_generation`** (speculatively starts LLM before turn commit). |
| **Interruption (Barge-In)** | `VADUserTurnStartStrategy` broadcasts an `InterruptionFrame` through the pipeline, immediately cancelling/flushing in-flight LLM & TTS frames (`11.1 ms` measured flush in `logs/pipecat.log`). | Uses cloud-assisted `adaptive interruption detector` + `3.00s` initial AEC warmup, cancelling speech handles and audio emitters at the `AgentSession` level. |
| **Metrics & Instrumentation** | Frames flow stage-by-stage, and `LLMUserAggregator` consumes `TranscriptionFrame`s — so capturing all metrics requires inserting `MetricsCollector` taps at multiple points (`pre_stt`, `post_stt`, `post_turn`, `post_llm`, `post_tts`). | Centralized session event bus (`metrics_collected`, `EOUMetrics`, `user_input_transcribed`, `conversation_item_added`, `ChatMessage.metrics`) emits structured per-stage telemetry from one place. |
| **Scaling & Multi-User** | Best suited for single-bot pipelines where you want total control over every frame, custom processor ordering, and direct local WebRTC without a separate media server. | Built for multi-participant rooms, cloud SFU routing, worker pool prewarming, horizontal job dispatch, and built-in recording/telemetry. |

### How This Showed Up in Our Benchmarks
- **Preemptive LLM Overlap vs Direct Pipeline:** LiveKit's `preemptive_generation` saved `38–259 ms` by starting Groq before final turn commit, making its pure post-turn processing (`380.9 ms` average with Piper, `452.3 ms` with Aura) slightly faster than or equal to Pipecat's.
- **Turn-Commit Policy Difference:** Pipecat's `e2e` metric (`first_tts_audio_time - turn_end_detected_time`) starts *after* Smart Turn commits (`440.5–623.4 ms` with Piper), whereas LiveKit's `EOUMetrics.end_of_utterance_delay` includes the full silence wait (`~578 ms` at Eagerness `3`), causing LiveKit's reported `e2e` (`874–1049 ms`) to look higher unless post-turn processing (`LLM + TTS`) is compared separately.

---

## 3. What Is Eagerness, and How Does It Affect Performance?

### 3.1 Definition & Configuration
**Eagerness (`1` to `5`)** controls how quickly the voice agent decides the user has finished their turn after they stop speaking:

| Eagerness | Label | Pipecat (`SileroVAD` `stop_secs`) | LiveKit (`min_endpointing_delay` / `max_endpointing_delay`) | Behavioral Tradeoff |
| --- | --- | --- | --- | --- |
| **1** | Very Patient | `0.5s` (`500 ms`) | `0.8s` / `1.3s` | Tolerates long mid-sentence thinking pauses; slowest handoff |
| **2** | Patient | `0.4s` (`400 ms`) | `0.6s` / `1.1s` | Good for thoughtful speech; noticeable pause before AI starts |
| **3** *(default)* | Balanced | `0.3s` (`300 ms`) | `0.4s` / `0.9s` | Balanced pause tolerance and responsiveness |
| **4** | Eager | `0.2s` (`200 ms`) | `0.2s` / `0.7s` | Snappy responses; matches Pipecat Smart Turn v3's recommended `0.2s` default |
| **5** | Very Eager | `0.1s` (`100 ms`) | `0.1s` / `0.6s` | Fastest possible handoff; highest risk of interrupting brief mid-thought pauses |

In our application, changing the **Turn Eagerness** slider updates both frameworks **live without dropping the call**:
- **Pipecat:** `POST /eagerness` queues a `VADParamsUpdateFrame(params=VADParams(stop_secs=...))` directly into the active `PipelineTask`.
- **LiveKit:** `POST /eagerness` updates room metadata and sends a `set_eagerness` message over the room data channel to update `session.options.min_endpointing_delay` and `max_endpointing_delay` in real time.

### 3.2 Measured Effect on Pipecat vs LiveKit

1. **Impact on LiveKit (`EOU` Directly Scales Reported E2E):**
   - LiveKit's `EOUMetrics.end_of_utterance_delay` is measured from physical speech stop (`last_speaking_time`) until turn commit, so **almost every 100 ms reduction in `min_endpointing_delay` reduces LiveKit E2E directly**:
     - At **Eagerness = `2`** (`min=0.6s`), `turn_detection_ms` averaged **`636.7 ms`** (total E2E `1152–1238 ms` with Flux).
     - At **Eagerness = `3`** (`min=0.4s`), `turn_detection_ms` dropped to **`577.7–579.2 ms`** (total E2E `874–1001 ms` with Piper, `1013–1049 ms` with Aura).
   - **Preemptive Generation Cushion:** Even when LiveKit waits `0.4s–0.6s` before committing the turn, `preemptive_generation` begins querying Groq early (`38.4–259.5 ms` observed lead time), overlapping LLM TTFT with the silence hold.

2. **Impact on Pipecat (Perceived Wait vs `stop_secs` + Smart Turn Interaction):**
   - Because Pipecat's `UserStoppedSpeakingFrame` fires *after* `stop_secs` + Smart Turn v3, changing Eagerness moves the **pre-commit silence wait** rather than the post-turn `LLM + TTS` duration (`~440–626 ms`).
   - **Critical `stop_secs >= 0.35s` Interaction Observed in `logs/pipecat.log`:**
     - At **Eagerness = `2` (`stop_secs=0.4s`)**, Pipecat's `TurnAnalyzerUserTurnStopStrategy` logged a warning on every turn: `VAD stop_secs (0.4s) >= STT p99 latency (0.35s). STT wait timeout collapsed to 0s`.
     - At **Eagerness = `3` (`stop_secs=0.3s`)**, Pipecat still noted `VAD stop_secs (0.3s) differs from the recommended default (0.2s)`.
     - Setting **Eagerness = `4` (`stop_secs=0.2s`)** matches Smart Turn v3's calibrated `0.2s` window cleanly.
   - **Incomplete-Turn Timeout Cliff:** When Smart Turn v3 predicts `EndOfTurnState.INCOMPLETE` (seen on short/hesitant pauses in `logs/pipecat.log` at `03:03:55` and `03:04:17`), Pipecat overrides `stop_secs` and waits up to its **`3000.0 ms` silence timeout** before forcing turn completion—showing that high patience at the semantic layer can dominate perceived latency regardless of `stop_secs`.
