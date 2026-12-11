import type { Framework, TtsProvider, TurnMetrics } from '../types/metrics';
import type { FrameworkSummary } from '../hooks/useMetrics';
import { TTS_LABELS } from './TtsSelector';

interface MetricsPanelProps {
  framework: Framework;
  ttsProvider: TtsProvider;
  eagerness: number;
  latestTurn: TurnMetrics | null;
  liveStages: Record<string, number>;
  summary: FrameworkSummary;
  lastInterruptionMs: number | null;
}

interface StageBarRow {
  key: string;
  label: string;
  valueMs: number;
  maxScaleMs: number;
  muted?: boolean;
  subLabel?: string;
}

function getStageTone(valueMs: number, isE2e = false): {
  bar: string;
  text: string;
  badge: string;
  tag: string;
} {
  if (isE2e) {
    if (valueMs <= 0) {
      return { bar: 'bg-gray-700', text: 'text-gray-400', badge: 'bg-gray-800 text-gray-400', tag: 'Waiting' };
    }
    if (valueMs < 500) {
      return {
        bar: 'bg-emerald-500',
        text: 'text-emerald-300',
        badge: 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/40',
        tag: '✓ Sub-500ms',
      };
    }
    return {
      bar: 'bg-red-500',
      text: 'text-red-300',
      badge: 'bg-red-500/15 text-red-300 border border-red-500/40',
      tag: '▲ >= 500ms',
    };
  }

  if (valueMs <= 0) {
    return { bar: 'bg-gray-700', text: 'text-gray-400', badge: '', tag: '—' };
  }
  if (valueMs < 100) {
    return { bar: 'bg-emerald-500', text: 'text-emerald-300', badge: '', tag: 'Fast' };
  }
  if (valueMs <= 200) {
    return { bar: 'bg-amber-400', text: 'text-amber-300', badge: '', tag: 'Moderate' };
  }
  return { bar: 'bg-red-500', text: 'text-red-300', badge: '', tag: 'Slow' };
}

export function MetricsPanel({
  framework,
  ttsProvider,
  eagerness,
  latestTurn,
  liveStages,
  summary,
  lastInterruptionMs,
}: MetricsPanelProps) {
  const isLiveKit = framework === 'livekit';
  const turnDetectorLabel =
    framework === 'pipecat'
      ? 'Smart Turn v3 (local, ~12ms inference)'
      : 'Built-in Turn Detector (endpointing)';

  const val = (field: keyof TurnMetrics): number => {
    const live = liveStages[field as string];
    if (typeof live === 'number' && live > 0) return Math.round(live);
    if (latestTurn && typeof latestTurn[field] === 'number') {
      return Math.round(latestTurn[field] as number);
    }
    return 0;
  };

  const vadMs = val('vad_latency_ms');
  const sttTtfbMs = val('stt_ttfb_ms');
  const llmTtftMs = val('llm_ttft_ms');
  const ttsTtfbMs = val('tts_ttfb_ms');
  const eouWaitMs = val('eou_wait_ms') || val('turn_detection_ms');
  const computedLlmPlusTts =
    val('llm_plus_tts_ms') || (llmTtftMs > 0 || ttsTtfbMs > 0 ? llmTtftMs + ttsTtfbMs : 0);

  const rows: StageBarRow[] = isLiveKit
    ? [
        { key: 'vad', label: 'VAD Onset', valueMs: vadMs, maxScaleMs: 250 },
        { key: 'stt', label: 'STT TTFB', valueMs: sttTtfbMs, maxScaleMs: 300 },
        {
          key: 'eou_wait',
          label: '⏳ EOU Wait',
          valueMs: eouWaitMs,
          maxScaleMs: 800,
          muted: true,
          subLabel: 'Turn detection patience (not slowness)',
        },
        { key: 'llm', label: 'LLM TTFT', valueMs: llmTtftMs, maxScaleMs: 350 },
        { key: 'tts', label: 'TTS TTFB', valueMs: ttsTtfbMs, maxScaleMs: 300 },
      ]
    : [
        { key: 'vad', label: 'VAD Onset', valueMs: vadMs, maxScaleMs: 250 },
        { key: 'stt', label: 'STT TTFB', valueMs: sttTtfbMs, maxScaleMs: 300 },
        { key: 'turn', label: 'Smart Turn', valueMs: val('turn_detection_ms'), maxScaleMs: 300 },
        { key: 'llm', label: 'LLM TTFT', valueMs: llmTtftMs, maxScaleMs: 350 },
        { key: 'tts', label: 'TTS TTFB', valueMs: ttsTtfbMs, maxScaleMs: 300 },
      ];

  const e2eMs = val('end_to_end_ms');
  const primaryMs = isLiveKit ? computedLlmPlusTts : e2eMs;
  const primaryTone = getStageTone(primaryMs, true);
  const interruptMs = lastInterruptionMs ?? latestTurn?.interruption_ms ?? null;
  const displayedEagerness = latestTurn?.eagerness ?? eagerness;
  const summaryPrimaryMs = isLiveKit ? summary.avgLlmPlusTts : summary.avgE2e;

  return (
    <section
      aria-labelledby="metrics-panel-heading"
      className="flex flex-col justify-between gap-5 rounded-2xl border border-gray-800 bg-gray-900 p-6"
    >
      <div>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 id="metrics-panel-heading" className="text-lg font-semibold text-white">
              Real-Time Pipeline Metrics
            </h2>
            <p className="text-xs text-gray-400">
              {framework === 'pipecat' ? 'Pipecat' : 'LiveKit'} · {turnDetectorLabel} · TTS:{' '}
              <span className="text-gray-300">{latestTurn?.model_tts || TTS_LABELS[ttsProvider].name}</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            {isLiveKit && (
              <span
                className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2.5 py-1 text-xs font-medium text-violet-200"
                title="Turn detection eagerness (1=Patient, 5=Aggressive)"
              >
                Eagerness: {displayedEagerness}/5
              </span>
            )}
            <span className="rounded-full border border-gray-700 bg-gray-800 px-2.5 py-1 text-xs font-medium text-gray-200">
              Turns: {summary.count}
            </span>
          </div>
        </div>

        <div className="mt-5 space-y-3.5">
          {rows.map((row) => {
            const tone = row.muted
              ? { bar: 'bg-gray-600', text: 'text-gray-400', badge: '', tag: 'Wait' }
              : getStageTone(row.valueMs);
            const widthPct =
              row.valueMs > 0 ? Math.min(100, Math.max(4, Math.round((row.valueMs / row.maxScaleMs) * 100))) : 0;
            return (
              <div key={row.key} className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-baseline gap-1.5">
                    <span className={`font-medium ${row.muted ? 'text-gray-400' : 'text-gray-300'}`}>
                      {row.label}
                    </span>
                    {row.subLabel && (
                      <span className="text-[11px] text-gray-500">{row.subLabel}</span>
                    )}
                  </div>
                  <span className={`font-mono font-semibold ${tone.text}`}>
                    {row.valueMs > 0 ? `${row.valueMs} ms` : '—'}
                  </span>
                </div>
                <div
                  className="h-2.5 w-full overflow-hidden rounded-full bg-gray-800"
                  role="progressbar"
                  aria-label={row.label}
                  aria-valuemin={0}
                  aria-valuemax={row.maxScaleMs}
                  aria-valuenow={row.valueMs}
                >
                  <div
                    className={`h-full rounded-full transition-all duration-200 ${tone.bar}`}
                    style={{ width: `${widthPct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        <div className="mt-5 border-t border-gray-800 pt-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-gray-400">
                {isLiveKit ? 'LLM + TTS (Pipeline Response)' : 'End-to-End (Turn End → First Audio)'}
              </p>
              <p className="text-[11px] text-gray-500">
                {isLiveKit
                  ? 'Target: < 500 ms (LLM TTFT + TTS TTFB)'
                  : 'Target: < 500 ms'}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className={`font-mono text-2xl font-bold ${primaryTone.text}`}>
                {primaryMs > 0 ? `${primaryMs} ms` : '—'}
              </span>
              {primaryMs > 0 && (
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${primaryTone.badge}`}>
                  {primaryTone.tag}
                </span>
              )}
            </div>
          </div>

          <div
            className="mt-2 h-3 w-full overflow-hidden rounded-full bg-gray-800"
            role="progressbar"
            aria-label={isLiveKit ? 'LLM + TTS Latency' : 'End-to-End Latency'}
            aria-valuemin={0}
            aria-valuemax={800}
            aria-valuenow={primaryMs}
          >
            <div
              className={`h-full rounded-full transition-all duration-200 ${primaryTone.bar}`}
              style={{ width: `${primaryMs > 0 ? Math.min(100, Math.round((primaryMs / 800) * 100)) : 0}%` }}
            />
          </div>

          {isLiveKit && (
            <p className="mt-2 text-xs text-gray-500">
              Total E2E:{' '}
              <span className="font-mono text-gray-400">
                {e2eMs > 0 ? `${e2eMs} ms` : '—'}
              </span>{' '}
              (includes EOU wait)
            </p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-3 rounded-xl border border-gray-800 bg-gray-950/60 p-3.5 text-center">
        <div>
          <p className="text-[11px] text-gray-400">{isLiveKit ? 'Avg LLM+TTS' : 'Avg E2E'}</p>
          <p
            className={`mt-0.5 font-mono text-sm font-bold ${
              summary.count === 0
                ? 'text-gray-400'
                : summaryPrimaryMs < 500
                  ? 'text-emerald-300'
                  : 'text-red-300'
            }`}
          >
            {summary.count > 0 ? `${summaryPrimaryMs} ms` : '—'}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-gray-400">Sub-500ms</p>
          <p className="mt-0.5 font-mono text-sm font-bold text-gray-200">
            {summary.count > 0 ? `${summary.sub500Rate}%` : '—'}
          </p>
        </div>
        <div>
          <p className="text-[11px] text-gray-400">Interrupt</p>
          <p className="mt-0.5 font-mono text-sm font-bold text-amber-300">
            {interruptMs !== null ? `${Math.round(interruptMs)} ms` : '—'}
          </p>
        </div>
      </div>
    </section>
  );
}
