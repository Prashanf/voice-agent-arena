import { useCallback, useMemo, useState } from 'react';
import type { Framework, TurnMetrics } from '../types/metrics';

export interface FrameworkSummary {
  count: number;
  avgVad: number;
  avgSttTtfb: number;
  avgTurnDetection: number;
  avgLlmTtft: number;
  avgTtsTtfb: number;
  avgE2e: number;
  avgInterruption: number | null;
  sub500Rate: number;
}

function summarize(items: TurnMetrics[]): FrameworkSummary {
  if (items.length === 0) {
    return {
      count: 0,
      avgVad: 0,
      avgSttTtfb: 0,
      avgTurnDetection: 0,
      avgLlmTtft: 0,
      avgTtsTtfb: 0,
      avgE2e: 0,
      avgInterruption: null,
      sub500Rate: 0,
    };
  }

  const avg = (fn: (m: TurnMetrics) => number) =>
    Math.round(items.reduce((acc, m) => acc + fn(m), 0) / items.length);

  const interruptions = items
    .map((m) => m.interruption_ms)
    .filter((v): v is number => v !== null && v !== undefined);

  const under500 = items.filter((m) => m.end_to_end_ms < 500).length;

  return {
    count: items.length,
    avgVad: avg((m) => m.vad_latency_ms),
    avgSttTtfb: avg((m) => m.stt_ttfb_ms),
    avgTurnDetection: avg((m) => m.turn_detection_ms),
    avgLlmTtft: avg((m) => m.llm_ttft_ms),
    avgTtsTtfb: avg((m) => m.tts_ttfb_ms),
    avgE2e: avg((m) => m.end_to_end_ms),
    avgInterruption:
      interruptions.length > 0
        ? Math.round(interruptions.reduce((a, b) => a + b, 0) / interruptions.length)
        : null,
    sub500Rate: Math.round((under500 / items.length) * 100),
  };
}

export function useMetrics() {
  const [turns, setTurns] = useState<TurnMetrics[]>([]);
  const [lastInterruptionMs, setLastInterruptionMs] = useState<Record<Framework, number | null>>({
    pipecat: null,
    livekit: null,
  });

  const recordTurn = useCallback((turn: TurnMetrics) => {
    setTurns((prev) => [...prev, turn]);
    if (turn.interruption_ms !== null && turn.interruption_ms !== undefined) {
      setLastInterruptionMs((prev) => ({
        ...prev,
        [turn.framework]: turn.interruption_ms,
      }));
    }
  }, []);

  const recordInterruption = useCallback((framework: Framework, ms: number) => {
    setLastInterruptionMs((prev) => ({ ...prev, [framework]: ms }));
  }, []);

  const clearMetrics = useCallback(() => {
    setTurns([]);
    setLastInterruptionMs({ pipecat: null, livekit: null });
  }, []);

  const pipecatTurns = useMemo(() => turns.filter((t) => t.framework === 'pipecat'), [turns]);
  const livekitTurns = useMemo(() => turns.filter((t) => t.framework === 'livekit'), [turns]);

  const pipecatSummary = useMemo(() => summarize(pipecatTurns), [pipecatTurns]);
  const livekitSummary = useMemo(() => summarize(livekitTurns), [livekitTurns]);

  return {
    turns,
    pipecatTurns,
    livekitTurns,
    pipecatSummary,
    livekitSummary,
    lastInterruptionMs,
    recordTurn,
    recordInterruption,
    clearMetrics,
  };
}
