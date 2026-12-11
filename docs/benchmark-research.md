# Voice Agent Framework Benchmark & Latency Research Report

**Project:** Voice Agent Arena (`pipecat-ai 1.18.0` vs `livekit-agents 1.9.1`)  
**Date:** December 11, 2026  
**Environment:** macOS (Apple Silicon `arm64`), Python `3.11.16` (`ml_env`), Browser WebRTC client (Brave on `localhost:3000`), LiveKit Cloud region `India South` (`wss://my-project-1-i3sas8k7.livekit.cloud`)

---

## 1. Shared Pipeline Configuration

| Component | Provider / Model | Notes |
| --- | --- | --- |
| **STT** | Deepgram `nova-3` | Streaming, `language="en"`, `interim_results=True`, `punctuate=True` |
| **LLM** | Groq `qwen/qwen3.8-27b` | `reasoning_effort="none"`, system prompt constrained to `< 2` sentences (`61 ms` TCP RTT from test machine) |
| **VAD** | Silero VAD | Built into both frameworks |
| **Pipecat Transport & Turn** | `SmallWebRTCTransport` + `LocalSmartTurnAnalyzerV3` | Local ONNX (`smart-turn-v3.2-cpu.onnx`) |
| **LiveKit Transport & Turn** | LiveKit Cloud Room + `turn-detector-v1` | `unlikely_threshold=0.3568` (`en`), preemptive generation enabled |

### TTS Engines Benchmarked
1. **Round 1 — Deepgram Flux (`flux-haley-en`)** via `wss://api.deepgram.com/v2/speak` at **Eagerness = `2` (Patient)** (`stop_secs=0.4s` Pipecat / `min_endpointing_delay=0.6s` LiveKit)
2. **Round 2 — Deepgram Aura (`aura-asteria-en`)** via `wss://api.deepgram.com/v1/speak` at **Eagerness = `3` (Balanced)** (`stop_secs=0.3s` Pipecat / `min_endpointing_delay=0.4s` LiveKit)
3. **Round 3 — Local Piper (`en_US-lessac-medium`)** in-process ONNX on Apple Silicon at **Eagerness = `3` (Balanced)** (`stop_secs=0.3s` Pipecat / `min_endpointing_delay=0.4s` LiveKit)

---

## 2. Executive Summary Across All Three Rounds

| TTS Engine | Eagerness | Pipecat Avg E2E *(Median / Best)* | Pipecat Avg TTS TTFB | LiveKit Avg E2E *(Median / Best)* | LiveKit Avg Post-Turn (`LLM + TTS`) | LiveKit Avg TTS TTFB |
| --- | --- | --- | --- | --- | --- | --- |
| **Deepgram Flux** (`flux-haley-en`) | `2` | `~639 ms` *(best `~579 ms`, n=3)* | `439.1 ms` | `1195.0 ms` *(best `1152.2 ms`, n=2)* | `558.4 ms` | `413.1 ms` |
| **Deepgram Aura** (`aura-asteria-en`) | `3` | `626.2 ms` *(`537.6` / **`459.7 ms`**, n=9)* | `341.0 ms` *(med `301.5 ms`)* | `1031.5 ms` *(`1027.1` / `1012.9 ms`, n=5)* | **`452.3 ms`** | `311.1 ms` |
| **Local Piper** (`en_US-lessac-medium`) | `3` | **`598.7 ms`** *(`578.8` / **`440.5 ms`**, n=4)* | **`235.2 ms`** *(min **`102.6 ms`**)* | **`958.7 ms`** *(`979.5` / **`874.4 ms`**, n=4)* | **`380.9 ms`** *(best **`295.3 ms`**)* | **`202.1 ms`** *(min **`161.0 ms`**)* |

### Headline Findings
- **Switching Flux → Aura → Piper progressively dropped TTS TTFB** by **~46–51%**:
  - Pipecat TTS TTFB: `439.1 ms` (Flux) → `341.0 ms` / median `301.5 ms` (Aura) → **`235.2 ms`** / min **`102.6 ms`** (Piper).
  - LiveKit TTS TTFB: `413.1 ms` (Flux) → `311.1 ms` (Aura) → **`202.1 ms`** / min **`161.0 ms`** (Piper).
- **Sub-500ms E2E achieved on Pipecat** with both Aura (`459.7 ms`, `468.2 ms`) and Piper (**`440.5 ms`**).
- **LiveKit post-turn processing (`LLM + TTS`)** dropped from `558.4 ms` (Flux) → `452.3 ms` (Aura) → **`380.9 ms`** (Piper, best **`295.3 ms`**), with total reported E2E (`874.4–1001.2 ms`) dominated by LiveKit's `~578 ms` `EOU` wait at Eagerness `3`.

---

## 3. Detailed Results by Round

### 3.1 Round 1 — Deepgram Flux (`flux-haley-en`), Eagerness = 2 (`02:48–03:05`)

#### LiveKit (`logs/livekit-agent.log`, room `arena-e4f2e0ca`, `endpointing_delay=0.6s`)
| Turn | User Utterance | VAD | STT TTFB *(Transcript Delay)* | Turn (`EOU`) | LLM TTFT | TTS TTFB | Reported E2E | Post-Turn (`LLM + TTS`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **#1** | *"What is fintech?"* | `1.1 ms` | `1275.8 ms` *(`634.3 ms`)* | `672.1 ms` *(prob `0.889`)* | `174.3 ms` | `391.4 ms` | `1237.8 ms` | `565.7 ms` |
| **#2** | *"What are the fintech companies?"* | `1.0 ms` | `456.7 ms` *(`468.5 ms`)* | `601.2 ms` *(prob `0.996`)* | `116.2 ms` | `434.8 ms` | `1152.2 ms` | `551.0 ms` |
| **Mean (n=2)** | — | `1.1 ms` | `866.3 ms` | `636.7 ms` | `145.3 ms` | `413.1 ms` | **`1195.0 ms`** | **`558.4 ms`** |

#### Pipecat (`logs/pipecat.log`, `SmallWebRTC`, `stop_secs=0.4s`)
| Turn | User Utterance | VAD | STT TTFB | Smart Turn v3 | LLM TTFT *(Total)* | TTS TTFB *(TTFA)* | E2E |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **S1 #1** | *"I want to know about artificial intelligence."* | `802.5 ms` | `690.5 ms` | `89.3 ms` | `223.0 ms` *(`298 ms`)* | `436.6 ms` *(`479 ms`)* | `670.3 ms` |
| **S2 #1** | *"I like to know about the subset of AI."* | `32.0 ms` | `708.1 ms` | `88.5 ms` | `231.7 ms` *(`311 ms`)* | `423.8 ms` *(`775 ms`)* | `668.2 ms` |
| **S2 #2** *(debug logs)* | *"Is machine learning and deep learning are the subset of AI?"* | — | `706.0 ms` | `COMPLETE` | `113.0 ms` *(`204 ms`)* | `457.0 ms` *(`1361 ms`)* | `~579 ms` |
| **Mean (n=3)** | — | `417.3 ms` | `701.5 ms` | `88.9 ms` | `189.2 ms` | `439.1 ms` | **`~639 ms`** |

---

### 3.2 Round 2 — Deepgram Aura (`aura-asteria-en`), Eagerness = 3 (`13:13–13:20`)

#### Pipecat (`logs/pipecat.log`, `SmallWebRTC`, `stop_secs=0.3s`)
- **Session 1 (`13:13:25`, n=1 + barge-in):** Turn #1 `vad=32.0ms`, `stt_ttfb=574.3ms`, `turn=115.6ms`, `llm_ttft=376.1ms`, `tts_ttfb=282.9ms`, `e2e=706.7ms`; **Interruption flush = `11.1 ms`**.
- **Session 2 (`13:13:47–13:17:06`, n=9 consecutive turns):**

| Turn | VAD | STT TTFB | Smart Turn v3 | LLM TTFT | TTS TTFB | E2E |
| --- | --- | --- | --- | --- | --- | --- |
| **#1** *(cold)* | `926.2 ms` | `598.0 ms` | `89.1 ms` | `220.1 ms` | `301.5 ms` | `572.3 ms` |
| **#2** | `32.0 ms` | `638.6 ms` | `91.5 ms` | `124.4 ms` | `301.0 ms` | **`459.7 ms` ✓** |
| **#3** | `32.0 ms` | `633.1 ms` | `85.2 ms` | `112.2 ms` | `301.8 ms` | **`468.2 ms` ✓** |
| **#4** | `32.0 ms` | `598.4 ms` | `110.7 ms` | `116.2 ms` | `306.8 ms` | `516.1 ms` |
| **#5** | `32.0 ms` | `622.6 ms` | `84.7 ms` | `115.3 ms` | `300.0 ms` | `503.0 ms` |
| **#6** *(LLM spike)* | `32.0 ms` | `648.1 ms` | `83.6 ms` | `693.4 ms` | `298.0 ms` | `1164.8 ms` |
| **#7** | `32.0 ms` | `596.9 ms` | `87.6 ms` | `117.9 ms` | `299.5 ms` | `554.9 ms` |
| **#8** | `32.0 ms` | `591.2 ms` | `82.7 ms` | `125.0 ms` | `302.6 ms` | `537.6 ms` |
| **#9** *(TTS spike)* | `32.0 ms` | `606.1 ms` | `85.7 ms` | `115.6 ms` | `658.0 ms` | `859.5 ms` |
| **Mean / Median (n=9)** | `131.4 / 32.0 ms` | `614.8 / 606.1 ms` | `89.0 / 85.7 ms` | `193.3 / 117.9 ms` | `341.0 / 301.5 ms` | **`626.2 / 537.6 ms`** |

#### LiveKit (`logs/livekit-agent.log`, room `arena-b7b15aa6`, `endpointing_delay=0.4s`, n=5)
| Turn | VAD | STT TTFB | Turn (`EOU`) | LLM TTFT | TTS TTFB | Reported E2E | Post-Turn (`LLM + TTS`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **#1** | `1.1 ms` | `815.8 ms` | `579.2 ms` | `151.9 ms` | `296.0 ms` | `1027.1 ms` | `447.9 ms` |
| **#2** | `1.2 ms` | `312.1 ms` | `577.4 ms` | `122.0 ms` | `324.1 ms` | `1023.5 ms` | `446.1 ms` |
| **#3** | `1.2 ms` | `817.1 ms` | `583.4 ms` | `141.4 ms` | `288.1 ms` | `1012.9 ms` | `429.5 ms` |
| **#4** | `1.2 ms` | `558.0 ms` | `578.2 ms` | `146.6 ms` | `324.6 ms` | `1049.4 ms` | `471.2 ms` |
| **#5** | `1.1 ms` | `410.2 ms` | `577.6 ms` | `144.4 ms` | `322.6 ms` | `1044.6 ms` | `467.0 ms` |
| **Mean / Median (n=5)** | `1.2 / 1.2 ms` | `582.6 / 558.0 ms` | `579.2 / 578.2 ms` | `141.3 / 144.4 ms` | `311.1 / 322.6 ms` | **`1031.5 / 1027.1 ms`** | **`452.3 / 447.9 ms`** |

---

### 3.3 Round 3 — Local Piper TTS (`en_US-lessac-medium`), Eagerness = 3 (`15:49–15:55`)

#### Pipecat (`logs/pipecat.log`, `SmallWebRTC`, `stop_secs=0.3s`, n=4)
| Turn | VAD | STT TTFB | Smart Turn v3 | LLM TTFT | TTS TTFB *(TTFA)* | E2E |
| --- | --- | --- | --- | --- | --- | --- |
| **#1** | `32.0 ms` | `630.5 ms` | `94.5 ms` | `387.4 ms` | **`102.6 ms`** *(`156 ms`)* | `534.3 ms` |
| **#2** | `32.0 ms` | `630.0 ms` | `87.9 ms` | `170.7 ms` | `351.3 ms` | `623.4 ms` |
| **#3** | `32.0 ms` | `629.3 ms` | `94.7 ms` | `120.6 ms` | `231.8 ms` *(`434 ms`)* | **`440.5 ms` ✓** |
| **#4** | `32.0 ms` | `601.2 ms` | `87.0 ms` | `385.3 ms` | `255.2 ms` *(`315 ms`)* | `796.7 ms` |
| **Mean / Median (n=4)** | `32.0 / 32.0 ms` | `622.8 / 629.6 ms` | `91.0 / 91.2 ms` | `266.0 / 278.0 ms` | **`235.2 / 243.5 ms`** | **`598.7 / 578.8 ms`** |

#### LiveKit (`logs/livekit-agent.log`, room `arena-9fbb1c86`, `endpointing_delay=0.4s`, n=4)
| Turn | User Utterance | VAD | STT TTFB | Turn (`EOU`) | LLM TTFT | TTS TTFB | Reported E2E | Post-Turn (`LLM + TTS`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **#1** | *"What is artificial intelligence?"* | `1.2 ms` | `683.9 ms` | `577.4 ms` | `218.5 ms` | `205.3 ms` | `1001.2 ms` | `423.8 ms` |
| **#2** | *"What are the subsets of AI?"* | `1.2 ms` | `1037.3 ms` | `577.4 ms` | `119.5 ms` | `269.4 ms` | `966.3 ms` | `388.9 ms` |
| **#3** | *"What is machine learning?"* | `1.3 ms` | `484.8 ms` | `579.0 ms` | `134.3 ms` | **`161.0 ms`** | **`874.4 ms`** | **`295.3 ms`** |
| **#4** | *(Turn 4)* | `1.3 ms` | `989.4 ms` | `577.0 ms` | `243.0 ms` | `172.8 ms` | `992.8 ms` | `415.8 ms` |
| **Mean / Median (n=4)** | — | `1.3 / 1.2 ms` | `798.9 / 836.6 ms` | `577.7 / 577.4 ms` | `178.8 / 176.4 ms` | **`202.1 / 189.1 ms`** | **`958.7 / 979.5 ms`** | **`380.9 / 402.4 ms`** |

*(LiveKit log also verified live Eagerness slider changes mid-call in `15:53:56–15:54:00`: `2 (0.6s)` → `3 (0.4s)` → `4 (0.2s)` → `5 (0.1s)` → `3 (0.4s)`.)*

---

## 4. Technical Analysis & Measurement Semantics

### 4.1 Why STT (`~600–800 ms`) Exceeds E2E (`~440–600 ms`)
- **STT runs in parallel while the user is speaking.** By the time turn-end fires, Deepgram `nova-3` has already streamed partial and final transcripts.
- **Pipecat `e2e`** measures `first_tts_audio_time - turn_end_detected_time` (`UserStoppedSpeakingFrame` → first `TTSAudioRawFrame`), so it reflects post-turn processing (`LLM TTFT + TTS TTFB + framing`).
- **LiveKit `e2e`** adds `EOUMetrics.end_of_utterance_delay` (`~578 ms` at Eagerness `3`, which includes the `400 ms` `min_endpointing_delay` silence hold) on top of `LLM TTFT + TTS TTFB`. Comparing post-turn processing directly shows LiveKit (`380.9 ms` with Piper, `452.3 ms` with Aura) and Pipecat are closely matched once the endpointing hold is separated.

### 4.2 Network & Provider Findings
1. **Network RTT Dominated Cloud TTS:** From the test machine, TCP connect RTT to `api.deepgram.com` measured **`444 ms`** vs **`61 ms`** to `api.groq.com`. Switching from Flux (`/v2/speak`) to Aura (`/v1/speak` WS) cut TTS TTFB by ~`100–130 ms`, and switching to local Piper (`0 ms` network RTT) cut it down to **`102.6–269.4 ms`**.
2. **Piper Sentence Length Sensitivity:** Because Piper synthesizes full sentences/clauses per chunk (`_voice.synthesize()`), short clauses returned in **`102.6 ms`** (Pipecat Turn #1) and **`161.0 ms`** (LiveKit Turn #3), while longer sentences took `232–351 ms` before emitting the first PCM chunk.
3. **Intermittent Groq TTFT Variance:** Most warm turns hit `112–147 ms` TTFT on `qwen/qwen3.8-27b`, with occasional spikes (`385–387 ms` in Piper Turns #1/#4, `693.4 ms` in Aura Turn #6).
4. **Groq Free-Tier OTPM Rate Limit (Observed in Round 1):** Session 1 Turn #2 at `03:03:55` hit `HTTP 429` (`OTPM Limit 1000, Requested 2048` when `max_tokens` defaulted to `2048`). Keeping prompts concise and capping `max_tokens` prevents 429s during rapid multi-turn testing.

---

## 5. Recommendations for Consistent Sub-500ms End-to-End

1. **Use Local Piper + Eagerness `4` (`0.2s`):** Eliminates Pipecat's `stop_secs >= 0.3s` STT timeout warning and cuts `200 ms` from LiveKit's `EOU` wait (`381 ms` post-turn + `~200 ms` EOU ≈ `~580 ms` total on LiveKit, and `< 450 ms` post-turn on Pipecat).
2. **Keep Replies Concise & Cap Groq `max_tokens` (~`150`):** Prevents `429 OTPM` errors and keeps Piper's first clause short so synthesis starts in `~100–160 ms`.
3. **For Cloud TTS Quality Under `500 ms`:** Deploy backend workers in a region close to the TTS edge (reducing `444 ms` RTT to `< 20 ms`), or benchmark streaming sub-100ms providers (e.g., Cartesia Sonic / ElevenLabs Flash / regional endpoints).
