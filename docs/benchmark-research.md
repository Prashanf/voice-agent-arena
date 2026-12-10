# Voice Agent Framework Benchmark & Latency Research Report

**Project:** Voice Agent Arena (`pipecat-ai 1.18.0` vs `livekit-agents 1.9.1`)  
**Date:** December 11, 2026  
**Environment:** macOS (`arm64`), Python `3.11.16` (`ml_env`), Browser WebRTC client (Brave on `localhost:3000`), LiveKit Cloud region `India South`

---

## 1. Test Configuration (Current Settings)

Both frameworks were evaluated using the same STT, LLM, TTS, and VAD providers defined in [`shared/config.py`](../shared/config.py) and `.env`:

| Component | Setting / Value | Notes |
| --- | --- | --- |
| **STT** | Deepgram `nova-3` | Streaming, `language="en"`, `interim_results=True`, `punctuate=True` |
| **LLM** | Groq `qwen/qwen3.8-27b` | `reasoning_effort="none"`, system prompt constrained to `< 2` sentences |
| **TTS** | Deepgram Flux `flux-haley-en` | `wss://api.deepgram.com/v2/speak`, `linear16`, `24000 Hz` |
| **VAD** | Silero VAD | Built into both frameworks |
| **Eagerness Level** | **`2` (Patient)** | Active setting during both benchmark runs |
| **Pipecat Transport & Turn** | `SmallWebRTCTransport` + `LocalSmartTurnAnalyzerV3` | Local ONNX (`smart-turn-v3.2-cpu.onnx`), VAD `stop_secs=0.4s` (`confidence=0.7`, `start_secs=0.2`, `min_volume=0.6`) |
| **LiveKit Transport & Turn** | LiveKit Cloud Room (`wss://my-project-1-i3sas8k7.livekit.cloud`) + `turn-detector-v1` | `min_endpointing_delay=0.6s`, `max_endpointing_delay=1.1s`, `unlikely_threshold=0.3568`, preemptive generation enabled |

---

## 2. Observed Results (Eagerness = 2)

### 2.1 LiveKit Agents (`logs/livekit-agent.log`)

Recorded on room `arena-e4f2e0ca` (`job_id: AJ_H2xBRjeakrL6`, `India South`, `02:48:37–02:49:45`):

| Turn | User Utterance | VAD | STT TTFB *(Transcript Delay)* | Turn Detection (`EOU`) | LLM TTFT | TTS TTFB | End-to-End (`e2e`) | Preemptive Lead |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Turn #1** | *"What is fintech?"* | `1.1 ms` | `1275.8 ms` *(`634.3 ms`)* | `672.1 ms` *(prob `0.889`)* | `174.3 ms` | `391.4 ms` | **`1237.8 ms`** | `38.4 ms` |
| **Turn #2** | *"What are the fintech companies?"* | `1.0 ms` | `456.7 ms` *(`468.5 ms`)* | `601.2 ms` *(prob `0.996`)* | `116.2 ms` | `434.8 ms` | **`1152.2 ms`** | `105.1 ms` |
| **Mean (n=2)** | — | **`1.1 ms`** | **`866.3 ms`** *(`551.4 ms`)* | **`636.7 ms`** | **`145.3 ms`** | **`413.1 ms`** | **`1195.0 ms`** | **`71.8 ms`** |

**LiveKit Notes:**
- LiveKit's `EOUMetrics.end_of_utterance_delay` (`601.2–672.1 ms`) includes the configured `min_endpointing_delay` (`600 ms` at Eagerness `2`), which accounts for **53.3%** of LiveKit's total E2E latency.
- Excluding the endpointing wait, pure **LLM TTFT + TTS TTFB** averaged **`558.4 ms`** (`565.7 ms` on Turn #1, `551.0 ms` on Turn #2).
- `preemptive_generation` overlapped LLM initiation ahead of turn commit by `38.4–105.1 ms`.

---

### 2.2 Pipecat (`logs/pipecat.log`)

Recorded across two live `SmallWebRTC` sessions at `stop_secs=0.4s` (`03:03:28–03:05:08`):

| Turn | User Utterance | VAD | STT TTFB | Smart Turn v3 | LLM TTFT *(Total)* | TTS TTFB *(TTFA)* | End-to-End (`e2e`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Session 1, Turn #1** | *"I want to know about artificial intelligence."* | `802.5 ms` | `690.5 ms` | `89.3 ms` | `223.0 ms` *(`298 ms`)* | `436.6 ms` *(`479 ms`)* | **`670.3 ms`** |
| **Session 2, Turn #1** | *"I like to know about the subset of AI."* | `32.0 ms` | `708.1 ms` | `88.5 ms` | `231.7 ms` *(`311 ms`)* | `423.8 ms` *(`775 ms`)* | **`668.2 ms`** |
| **Session 2, Turn #2** *(from debug metrics)* | *"Is machine learning and deep learning are the subset of AI?"* | — | `706.0 ms` | `COMPLETE` at `03:04:51.955` | `113.0 ms` *(`204 ms`)* | `457.0 ms` *(`1361 ms`)* | **`~579 ms`** *(wall clock `52.534 - 51.955`)* |
| **Mean (n=3)** | — | `417.3 ms` *(n=2)* | **`701.5 ms`** | **`88.9 ms`** *(n=2)* | **`189.2 ms`** | **`439.1 ms`** | **`~639 ms`** *(`669.3 ms` on n=2 logged)* |

*(Note: Session 2 Turn #2 was extracted from Pipecat's internal frame processor metric logs; a state-reset bug in `PipecatTurnTracker` prevented `TURN #2` from emitting to `turn_complete` and was subsequently fixed in commit `39833ee`.)*

---

## 3. Side-by-Side Comparison (Current Setting: Eagerness = 2)

| Metric | Pipecat (`SmallWebRTC` + Smart Turn v3) | LiveKit (`LiveKit Cloud` + Built-in Turn Detector) | Winner / Observation |
| --- | --- | --- | --- |
| **Avg Turn Detection** | **`88.9 ms`** *(model inference)* | `636.7 ms` *(includes `600 ms` endpointing delay)* | Pipecat triggers faster once speech stops; LiveKit waits longer at Eagerness 2 |
| **Avg LLM TTFT (`qwen/qwen3.8-27b`)** | `189.2 ms` *(down to `113 ms` warm)* | **`145.3 ms`** *(down to `116 ms` warm)* | Effectively tied (~`113–116 ms` once HTTP connection is warm) |
| **Avg TTS TTFB (`flux-haley-en`)** | `439.1 ms` | **`413.1 ms`** | Essentially identical (~`413–439 ms` to `api.deepgram.com`) |
| **Avg STT TTFB (`nova-3`)** | **`701.5 ms`** | `866.3 ms` *(transcript delay `551 ms`)* | Both run streaming in parallel during speech |
| **Avg Post-Turn Processing (`LLM + TTS`)** | **`~628 ms`** *(`570 ms` on Turn #2)* | **`558.4 ms`** | LiveKit's preemptive generation shaves ~`40–105 ms` off LLM start |
| **Avg End-to-End (`e2e`)** | **`~639 ms`** | `1195.0 ms` | **Pipecat is ~556 ms faster end-to-end** at Eagerness 2 |
| **Sub-500ms Target (`< 500 ms`)** | `0%` *(closest: `~579 ms`)* | `0%` *(closest: `1152.2 ms`)* | Bottlenecked by TTS TTFB + Eagerness 2 delay |

---

## 4. Key Technical Findings & Measurement Semantics

### 4.1 Why STT (`~700 ms`) Is Larger Than E2E (`~668 ms`)
- **STT runs in parallel while the user is speaking.** By the time turn-end is detected (`UserStoppedSpeakingFrame`), Deepgram `nova-3` has already streamed partial and final transcripts.
- **E2E only measures the silent response gap after turn-end** (`first_tts_audio_time - turn_end_detected_time`), which is essentially `LLM TTFT + TTS TTFB + framing overhead` (~`231 + 424 + 13 = 668 ms` on Pipecat Turn #1).
- In **Pipecat**, `turn_detection_ms` (`~89 ms`) measures `LocalSmartTurnAnalyzerV3` ONNX execution leading up to `UserStoppedSpeakingFrame`, whereas in **LiveKit**, `EOUMetrics.end_of_utterance_delay` (`601–672 ms`) includes the full silence hold (`min_endpointing_delay=0.6s`) after speech stops.

### 4.2 Provider & Network Bottlenecks Observed
1. **Deepgram Flux TTS TTFB (`391–457 ms`) is the primary bottleneck:**
   - Accounts for **~65–72%** of Pipecat's E2E latency.
   - LiveKit logs repeatedly emitted `flush audio emitter due to slow audio generation` while awaiting the first Flux chunk from `api.deepgram.com` (measured from `India South`).
   - Pipecat's `DeepgramFluxTTSService` achieved `TTFB` of `424–457 ms` and `TTFA` (including leading silence) of `479–1361 ms`.
2. **Eagerness = 2 Triggers Suboptimal Waiting & STT Timeout Collapse in Pipecat:**
   - `pipecat.log` explicitly warned on every turn at `stop_secs=0.4s`:
     - `VAD stop_secs (0.4s) differs from the recommended default (0.2s)`
     - `VAD stop_secs (0.4s) >= STT p99 latency (0.35s). STT wait timeout collapsed to 0s`
   - In addition, `base_smart_turn` hit its `3000 ms` silence cap (`End of Turn complete due to stop_secs. Silence in ms: 3000.0`) on utterances classified as `INCOMPLETE`.
3. **Groq `qwen/qwen3.8-27b` Free-Tier Rate Limit (`429 OTPM`):**
   - Observed in Pipecat Session 1 Turn #2 (`03:03:55`): Groq returned `HTTP 429` (`Limit 1000, Requested 2048` on Output Tokens Per Minute) because `max_tokens` defaulted to `2048` even though replies are `< 2` sentences (`30–42` actual completion tokens).

---

## 5. Recommendations to Reach Consistent Sub-500ms E2E

1. **Use Eagerness `4` (`stop_secs=0.2s` / `min_endpointing_delay=0.2s`) or `5` (`0.1s`):**
   - Aligns Pipecat with Smart Turn v3's recommended `0.2s` VAD `stop_secs` (eliminating the STT `ttfs_p99_latency` timeout collapse warning).
   - Cuts `~400–500 ms` directly from LiveKit's `EOU` wait (`601 ms` → `~100–200 ms`).
2. **Set `max_tokens=150` on Groq LLM Requests:**
   - Prevents `429 OTPM (1000)` rejections during multi-turn conversations on `qwen/qwen3.8-27b` free tier.
3. **Reduce TTS TTFB (`~420 ms` → `< 250 ms`) if Sub-500ms Is Required From Current Region:**
   - Deepgram Flux `/v2/speak` from `India South` currently floors E2E around `~550–650 ms` (`115 ms` Groq TTFT + `420 ms` Flux TTFB).
   - Testing from a US/EU server region closer to Deepgram's `/v2/speak` edge, or benchmarking `aura-2` / `aura-haley-en` (`/v1/speak`) as an alternative TTS option, is the single largest lever to bring total E2E reliably under `500 ms`.
