# Voice Agent Arena — Architecture & Experimental Research

**Repository:** `voice-agent-arena`  
**Benchmark Dataset:** [`benchmark-research.md`](./benchmark-research.md)  
**Experiments Analyzed:** 3 TTS configurations across **24 logged voice turns + 1 barge-in** (`logs/pipecat.log` and `logs/livekit-agent.log`)  
**Date:** December 11, 2026

---

## 1. Overall Architecture & Tech Stack Built

**Voice Agent Arena** is a real-time side-by-side voice AI benchmarking application that runs identical Speech-to-Text (STT), Large Language Model (LLM), Voice Activity Detection (VAD), and switchable Text-to-Speech (TTS) providers across **Pipecat** and **LiveKit Agents**, with per-stage latency instrumentation, turn-eagerness controls, and runtime TTS switching.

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

### 1.2 Modules Built

| Path | Responsibility |
| --- | --- |
| [`shared/config.py`](../shared/config.py) | Shared model defaults, eagerness mappings, `normalize_tts_choice()`, and macOS TLS bootstrap (`truststore`/`certifi`). |
| [`shared/metrics_schema.py`](../shared/metrics_schema.py) | Shared Pydantic schemas (`TurnMetrics`, `TranscriptEvent`, `MetricsEnvelope`) emitted identically by both backends. |
| [`pipecat-server/bot.py`](../pipecat-server/bot.py) | Pipecat `PipelineTask` (`SmallWebRTCTransport` default + `DailyTransport` option, `SileroVADAnalyzer`, `LocalSmartTurnAnalyzerV3`, `DeepgramSTTService`, `GroqLLMService`, switchable TTS). |
| [`pipecat-server/metrics_collector.py`](../pipecat-server/metrics_collector.py) | `PipecatTurnTracker` + 5 `MetricsCollector` frame taps (`pre_stt`, `post_stt`, `post_turn`, `post_llm`, `post_tts`) logging and streaming `TURN #` & `INTERRUPT` metrics. |
| [`pipecat-server/server.py`](../pipecat-server/server.py) | FastAPI server (`8001`) exposing `/health`, `/start`, `/offer` (`POST`/`PATCH`), `/stop`, `/eagerness`, `/tts`, and `/ws/metrics`, logging to `logs/pipecat.log`. |
| [`livekit-server/agent.py`](../livekit-server/agent.py) | LiveKit worker (`prewarm` + `entrypoint`) running `AgentSession` with `silero.VAD`, `deepgram.STT`, `groq.LLM`, switchable TTS, room metadata config, and live eagerness updates. |
| [`livekit-server/local_piper_tts.py`](../livekit-server/local_piper_tts.py) | Custom `livekit.agents.tts.TTS` adapter wrapping cached local `piper_tts.PiperVoice` ONNX synthesis. |
| [`livekit-server/metrics_collector.py`](../livekit-server/metrics_collector.py) | Captures `VADMetrics`, `STTMetrics`, `EOUMetrics`, `LLMMetrics`, `TTSMetrics`, `InterruptionMetrics`, and transcripts; publishes via room data channel (`topic="metrics"`) and `/internal/metrics`. |
| [`livekit-server/server.py`](../livekit-server/server.py) | FastAPI bridge (`8002`) minting LiveKit JWT tokens (`/token`), updating room metadata (`/eagerness`, `/tts`), and relaying `/internal/metrics` to `/ws/metrics`. |
| [`frontend/src/`](../frontend/src) | React 18 + TypeScript UI: [`FrameworkToggle.tsx`](../frontend/src/components/FrameworkToggle.tsx), [`TtsSelector.tsx`](../frontend/src/components/TtsSelector.tsx), [`EagernessSlider.tsx`](../frontend/src/components/EagernessSlider.tsx), [`VoiceAgent.tsx`](../frontend/src/components/VoiceAgent.tsx), [`MetricsPanel.tsx`](../frontend/src/components/MetricsPanel.tsx), [`MetricsHistory.tsx`](../frontend/src/components/MetricsHistory.tsx), [`TranscriptView.tsx`](../frontend/src/components/TranscriptView.tsx), [`usePipecat.ts`](../frontend/src/hooks/usePipecat.ts), [`useLiveKit.ts`](../frontend/src/hooks/useLiveKit.ts), [`useMetrics.ts`](../frontend/src/hooks/useMetrics.ts). |
| [`tests/test_voice_arena.py`](../tests/test_voice_arena.py) | Automated `pytest` suite (`7 passed`) verifying config, schemas, Pipecat multi-turn & LiveKit collectors, TTS selection/synthesis, and server endpoints. |

### 1.3 Tech Stack (Backed by Measured Baseline Numbers)

| Layer | Technology / Model | Observed Performance in Experiments |
| --- | --- | --- |
| **Framework A** | `pipecat-ai 1.18.0` (`SmallWebRTCTransport` + `LocalSmartTurnAnalyzerV3`) | Smart Turn v3 inference **`82.7–115.6 ms`**; barge-in flush **`11.1 ms`**; best E2E **`440.5 ms`** (Piper) / **`459.7 ms`** (Aura). |
| **Framework B** | `livekit-agents 1.9.1` (LiveKit Cloud `India South` + `turn-detector-v1`) | Worker cold process init **`1.57–2.27s`**; VAD **`1.0–1.3 ms`**; preemptive LLM lead **`38.4–259.5 ms`**; best post-turn `LLM+TTS` **`295.3 ms`** (Piper). |
| **STT** | Deepgram `nova-3` (streaming, `interim_results=true`) | Pipecat STT TTFB **`574.3–708.1 ms`**; LiveKit STT TTFB **`312.1–1275.8 ms`** (`transcript_delay` **`266.4–634.3 ms`**). |
| **LLM** | Groq `qwen/qwen3.8-27b` (`reasoning_effort="none"`) | Host TCP RTT **`61 ms`**; warm TTFT **`112.2–146.6 ms`** (cold Turn #1 `174.3–387.4 ms`, single spike `693.4 ms`); free-tier OTPM limit **`1000`** hit `HTTP 429` at `03:03:24` & `03:03:55` when default `max_tokens` was `2048`. |
| **TTS (Switchable)** | 1. **Piper** (`en_US-lessac-medium`, local ONNX)<br>2. **Deepgram Aura** (`aura-asteria-en`, `/v1/speak` WS)<br>3. **Deepgram Flux** (`flux-haley-en`, `/v2/speak` WS) | Host TCP RTT to `api.deepgram.com` **`444 ms`**. Observed TTS TTFB means:<br>• **Flux:** `439.1 ms` (Pipecat) / `413.1 ms` (LiveKit)<br>• **Aura:** `341.0 ms` (`301.5 ms` med, Pipecat) / `311.1 ms` (LiveKit)<br>• **Piper:** **`235.2 ms`** (min **`102.6 ms`**, Pipecat) / **`202.1 ms`** (min **`161.0 ms`**, LiveKit). |
| **Frontend** | React 18 + Vite 6 + TypeScript + Tailwind CSS + Recharts | Port `3000`; live framework toggle, live TTS switcher, eagerness slider (`1–5`), and historical charts. |

---

## 2. Pipecat vs LiveKit: How Both Handle Similar Tasks Differently (According to Our Experiments)

Even when driving the exact same STT (`nova-3`), LLM (`qwen/qwen3.8-27b`), VAD (`Silero`), and TTS engines, our logs revealed five concrete operational differences between Pipecat and LiveKit:

### 2.1 Transport Topology & Connection Lifecycle
- **Pipecat (Direct P2P WebRTC inside FastAPI):**
  - The browser negotiated WebRTC directly with `pipecat-server` (`POST /offer`), initializing `SmallWebRTCConnection` + `LocalSmartTurnAnalyzerV3` + Deepgram WebSockets inline per call.
  - Because `LLMUserAggregator` consumes `TranscriptionFrame`s mid-pipeline, capturing full telemetry required placing 5 `MetricsCollector` taps (`pre_stt` → `post_tts`).
  - In Round 1, missing an `rtvi` WebRTC data channel caused `50` queued app messages to be discarded after `10s`; adding `pc.createDataChannel('rtvi')` eliminated all data-channel warnings in Rounds 2–3.
- **LiveKit (SFU Room + Dispatched Worker):**
  - The browser connected to LiveKit Cloud (`India South`), while `livekit-server` (`8002`) only minted tokens and `agent.py` received dispatched jobs (`process initialized` in `1.57–2.27s`).
  - LiveKit automatically played an opening greeting on join, enforced a **`3.00s` AEC warmup window** (`aec warmup active, disabling interruptions for 3.00s`), and streamed all metrics from one `AgentSession` event bus (`metrics_collected`, `EOUMetrics`, `user_input_transcribed`, `conversation_item_added`).

### 2.2 Turn Detection & Speculative Overlap (`preemptive_generation`)
- **Pipecat (`LocalSmartTurnAnalyzerV3` + Sequential Execution):**
  - Once Silero VAD detected `stop_secs` silence, Pipecat ran `smart-turn-v3.2-cpu.onnx` locally in **`82.7–115.6 ms`** (mean `88.9 ms` in Round 1, `89.0 ms` in Round 2, `91.0 ms` in Round 3).
  - On `EndOfTurnState.COMPLETE` turns, Pipecat dispatched Groq immediately (`1 ms` after turn stop at `03:04:51.955 → 03:04:51.956`), with no speculative LLM pre-start.
  - On turns Smart Turn classified as `EndOfTurnState.INCOMPLETE` (e.g., `03:03:55` and `03:04:17`), Pipecat waited for its **`3000.0 ms` silence timeout** before forcing turn completion.
- **LiveKit (`turn-detector-v1` + `preemptive_generation`):**
  - LiveKit scored EOT probability (`0.878–0.996` vs `0.3568` `en` threshold) alongside `min_endpointing_delay`, resulting in **`601.2–672.1 ms`** EOU at Eagerness `2` (`0.6s`) and **`577.0–583.4 ms`** EOU at Eagerness `3` (`0.4s`), with minimal VAD overhead (`1.0–1.3 ms`).
  - Crucially, LiveKit used **`preemptive_generation`** on every turn (`preemptive_lead_time` of **`38.4–105.1 ms`** in Round 1 and **`115.7–259.5 ms`** in Round 3), starting Groq *while still waiting out the endpointing window*.
  - **Experimental Result:** Because of that speculative head start, LiveKit's pure post-turn `LLM + TTS` time was consistently faster than Pipecat's on average across every TTS engine:
    - **Flux:** LiveKit `558.4 ms` vs Pipecat `~628 ms`
    - **Aura:** LiveKit **`452.3 ms`** vs Pipecat `534.3 ms` *(median `440.1 ms` excl. spikes)*
    - **Piper:** LiveKit **`380.9 ms`** *(best **`295.3 ms`**)* vs Pipecat `501.2 ms` *(best `352.4 ms`)*

### 2.3 End-to-End (E2E) Latency Definition vs Perceived Wait
- **Pipecat's reported E2E (`440.5–796.7 ms` in Rounds 2–3)** starts at `UserStoppedSpeakingFrame` (*after* `stop_secs` + Smart Turn finish), so it reflects post-turn `LLM TTFT + TTS TTFB + ~10 ms` pipeline framing.
- **LiveKit's reported E2E (`874.4–1237.8 ms` across all rounds)** adds `EOUMetrics.end_of_utterance_delay` (`577.0–672.1 ms`, which includes `min_endpointing_delay`) on top of `LLM TTFT + TTS TTFB`.
- **Practical takeaway from our numbers:** Pipecat felt faster when Smart Turn predicted `COMPLETE` (`~400 ms` hold + `~90 ms` inference + `440–572 ms` post-turn ≈ `~930–1060 ms` total physical silence), whereas LiveKit overlapped LLM during its `~578 ms` EOU (`~959 ms` total physical silence with Piper at Eagerness `3`), and Pipecat spiked to `>3.5s` whenever Smart Turn predicted `INCOMPLETE`.

### 2.4 Barge-In & Audio Pacing Behavior
- **Pipecat:** Cancelled queued TTS frames cleanly via `InterruptionFrame` with a measured **`11.1 ms`** flush (`13:13:31` in `logs/pipecat.log`).
- **LiveKit:** Handled interruptions via cloud-assisted `adaptive interruption detector` (`base_url: agent-gateway.livekit.cloud/v1`, `threshold: 0.656`) and logged `flush audio emitter due to slow audio generation` whenever network TTS (`288–435 ms`) or full-sentence Piper synthesis (`161–269 ms`) paused emitter pacing.

### 2.5 TTS Streaming & Resampling Differences Observed
- **Deepgram Aura (`/v1/speak` WS):** Virtually identical on both platforms (`282.9–306.8 ms` normal turns on Pipecat; `288.1–324.6 ms` on LiveKit).
- **Local Piper (`en_US-lessac-medium`, `22050 Hz`):**
  - Pipecat's `PiperTTSService` aggregated LLM tokens (`0.058–125.9 ms` text aggregation), synthesized sentence-by-sentence (`102.6 ms` on a 30-char clause; `231.8–351.3 ms` on `104–153` char sentences), and resampled `22050 → 24000 Hz` (`TTFA 156–434 ms`).
  - LiveKit's `StreamAdapter` + `PiperLiveKitTTS` averaged **`202.1 ms`** (`161.0–269.4 ms`), delivering our lowest post-turn `LLM + TTS` (**`295.3 ms`** on Turn #3 at `15:54:42`).

---

## 3. What Is Eagerness, and How Does It Affect Performance?

### 3.1 Definition & Mapping in Our System
**Eagerness (`1` to `5`)** controls how aggressively the turn detector ends the user's turn after speech stops:

| Eagerness | Label | Pipecat (`SileroVAD` `stop_secs`) | LiveKit (`min_endpointing_delay` / `max_endpointing_delay`) | Tradeoff |
| --- | --- | --- | --- | --- |
| **1** | Very Patient | `0.5s` (`500 ms`) | `0.8s` / `1.3s` | Preserves long mid-thought pauses; slowest response |
| **2** | Patient | `0.4s` (`400 ms`) | `0.6s` / `1.1s` | Tested in Round 1 (`Flux`) |
| **3** *(default)* | Balanced | `0.3s` (`300 ms`) | `0.4s` / `0.9s` | Tested in Rounds 2 (`Aura`) & 3 (`Piper`) |
| **4** | Eager | `0.2s` (`200 ms`) | `0.2s` / `0.7s` | Matches Smart Turn v3's calibrated `0.2s` default |
| **5** | Very Eager | `0.1s` (`100 ms`) | `0.1s` / `0.6s` | Fastest handoff; highest risk of interrupting brief pauses |

Both frameworks update live mid-call without reconnecting:
- **Pipecat:** `POST /eagerness` queues `VADParamsUpdateFrame(params=VADParams(stop_secs=...))`.
- **LiveKit:** `POST /eagerness` updates room metadata and sends a room data message (`set_eagerness`) updating `session.options` in place (verified in `logs/livekit-agent.log` at `15:53:56–15:54:00`: `2 → 3 → 4 → 5 → 4 → 2 → 3`).

### 3.2 Experimental Impact on Both Platforms

1. **LiveKit (Direct Reduction in `EOU` & Reported E2E):**
   - Because `EOUMetrics.end_of_utterance_delay` includes `min_endpointing_delay`, moving from **Eagerness `2` (`0.6s`) → Eagerness `3` (`0.4s`)** directly reduced turn detection latency:
     - **Eagerness `2` (Round 1, `n=2`):** `turn_detection_ms` mean = **`636.7 ms`** (`601.2–672.1 ms`); total E2E mean = **`1195.0 ms`**.
     - **Eagerness `3` (Rounds 2–3, `n=9`):** `turn_detection_ms` mean = **`578.5 ms`** (`577.0–583.4 ms`); total E2E dropped to **`1031.5 ms`** (Aura) and **`958.7 ms`** (Piper, min **`874.4 ms`**).
   - At Eagerness `4` (`0.2s`) or `5` (`0.1s`), `EOU` drops another `~200–300 ms`, which—paired with Piper (`202.1 ms`) and `preemptive_generation` (`~116–260 ms` lead)—projects LiveKit E2E into the **`~550–650 ms`** range.

2. **Pipecat (Pre-Commit Wait, STT Timeout Interaction, and `INCOMPLETE` Fallback):**
   - Pipecat's reported `e2e` (`440.5–796.7 ms` in Rounds 2–3) is measured *after* `stop_secs` + Smart Turn, so lowering `stop_secs` primarily cuts **unmeasured pre-commit silence wait** while keeping Smart Turn inference steady (**`88.9 ms`** at `stop_secs=0.4s` vs **`89.0–91.0 ms`** at `stop_secs=0.3s`).
   - **Observed `stop_secs` Threshold Warning (`logs/pipecat.log`):**
     - At **Eagerness `2` (`stop_secs=0.4s`)**, Pipecat warned on every turn: `VAD stop_secs (0.4s) >= STT p99 latency (0.35s). STT wait timeout collapsed to 0s`.
     - At **Eagerness `3` (`stop_secs=0.3s`)**, the `0s` collapse warning disappeared, leaving only the advisory that `0.3s` differs from Smart Turn's recommended `0.2s` (**Eagerness `4`**).
   - **Semantic Override (`INCOMPLETE`):** When Smart Turn predicted `EndOfTurnState.INCOMPLETE` (`03:03:55`, `03:04:17`), Pipecat ignored `stop_secs=0.4s` and waited its full **`3000.0 ms`** silence cap—showing that Eagerness speeds up `COMPLETE` turns, whereas ambiguous prosody triggers Smart Turn's 3-second safety hold.
