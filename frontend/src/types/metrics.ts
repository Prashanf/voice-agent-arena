export type Framework = 'pipecat' | 'livekit';

export type TtsProvider = 'piper' | 'deepgram-aura' | 'deepgram-flux';

export type ConnectionState =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'error';

export interface TurnMetrics {
  turn_id: number;
  framework: Framework;
  eagerness: number;
  timestamp: number;

  // Timing breakdown (all in milliseconds)
  vad_latency_ms: number;
  stt_ttfb_ms: number;
  stt_final_ms: number;
  turn_detection_ms: number;
  eou_wait_ms?: number;
  llm_ttft_ms: number;
  llm_total_ms: number;
  tts_ttfb_ms: number;
  llm_plus_tts_ms?: number;
  end_to_end_ms: number;
  interruption_ms: number | null;

  // Content
  user_text: string;
  assistant_text: string;

  // Metadata
  model_llm?: string;
  model_tts?: string;
  turn_detector?: string;
}

export interface TranscriptMessage {
  id: string;
  speaker: 'user' | 'assistant';
  text: string;
  isFinal: boolean;
  timestamp: number;
  framework: Framework;
}

export interface MetricsWsEnvelope {
  event: 'turn_complete' | 'stage_metric' | 'transcript' | 'status' | 'interruption' | 'error';
  data: Record<string, unknown>;
}
