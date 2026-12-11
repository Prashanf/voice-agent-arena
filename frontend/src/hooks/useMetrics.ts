import { useCallback, useMemo, useState } from 'react';
import type { Framework, TurnMetrics } from '../types/metrics';

export interface FrameworkSummary {
  count: number;
  avgVad: number;
  avgSttTtfb: number;
  avgTurnDetection: number;
  avgEouWait: number;
  avgLlmTtft: number;
  avgTtsTtfb: number;
  avgLlmPlusTts: number;
  avgE2e: number;
  avgPrimaryLatency: number;
  avgInterruption: number | null;
  sub500Rate: number;
}

export function getTurnLlmPlusTtsMs(m: TurnMetrics): number {
  return m.llm_plus_tts_ms ?? Math.round((m.llm_ttft_ms + m.tts_ttfb_ms) * 10) / 10;
}

export function getTurnEouWaitMs(m: TurnMetrics): number {
  return m.eou_wait_ms ?? m.turn_detection_ms;
}

export function getTurnPrimaryLatencyMs(m: TurnMetrics, framework: Framework = m.framework): number {
  return framework === 'livekit' ? getTurnLlmPlusTtsMs(m) : m.end_to_end_ms;
}

export function isTurnSubTarget(m: TurnMetrics, framework: Framework = m.framework): boolean {
  return getTurnPrimaryLatencyMs(m, framework) < 500;
}

function summarize(items: TurnMetrics[], framework: Framework): FrameworkSummary {
  if (items.length === 0) {
    return {
      count: 0,
      avgVad: 0,
      avgSttTtfb: 0,
      avgTurnDetection: 0,
      avgEouWait: 0,
      avgLlmTtft: 0,
      avgTtsTtfb: 0,
      avgLlmPlusTts: 0,
      avgE2e: 0,
      avgPrimaryLatency: 0,
      avgInterruption: null,
      sub500Rate: 0,
    };
  }

  const avg = (fn: (m: TurnMetrics) => number) =>
    Math.round(items.reduce((acc, m) => acc + fn(m), 0) / items.length);

  const interruptions = items
    .map((m) => m.interruption_ms)
    .filter((v): v is number => v !== null && v !== undefined);

  const under500 = items.filter((m) => isTurnSubTarget(m, framework)).length;

  return {
    count: items.length,
    avgVad: avg((m) => m.vad_latency_ms),
    avgSttTtfb: avg((m) => m.stt_ttfb_ms),
    avgTurnDetection: avg((m) => m.turn_detection_ms),
    avgEouWait: avg((m) => getTurnEouWaitMs(m)),
    avgLlmTtft: avg((m) => m.llm_ttft_ms),
    avgTtsTtfb: avg((m) => m.tts_ttfb_ms),
    avgLlmPlusTts: avg((m) => getTurnLlmPlusTtsMs(m)),
    avgE2e: avg((m) => m.end_to_end_ms),
    avgPrimaryLatency: avg((m) => getTurnPrimaryLatencyMs(m, framework)),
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

  const pipecatSummary = useMemo(() => summarize(pipecatTurns, 'pipecat'), [pipecatTurns]);
  const livekitSummary = useMemo(() => summarize(livekitTurns, 'livekit'), [livekitTurns]);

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
