import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getTurnLlmPlusTtsMs, type FrameworkSummary } from '../hooks/useMetrics';
import type { TurnMetrics } from '../types/metrics';

interface MetricsHistoryProps {
  turns: TurnMetrics[];
  pipecatSummary: FrameworkSummary;
  livekitSummary: FrameworkSummary;
  onClear?: () => void;
}

const PIPECAT_BLUE = '#3B82F6';
const LIVEKIT_PURPLE = '#8B5CF6';

export function MetricsHistory({
  turns,
  pipecatSummary,
  livekitSummary,
  onClear,
}: MetricsHistoryProps) {
  const [showTotalE2e, setShowTotalE2e] = useState(false);

  const getChartLatency = (t: TurnMetrics): number => {
    if (t.framework === 'livekit' && !showTotalE2e) {
      return Math.round(getTurnLlmPlusTtsMs(t));
    }
    return Math.round(t.end_to_end_ms);
  };

  const recentTurns = turns.slice(-10);

  const barData = recentTurns.map((t, idx) => ({
    name: `T${turns.length - recentTurns.length + idx + 1}`,
    framework: t.framework,
    value: getChartLatency(t),
    e2e: Math.round(t.end_to_end_ms),
    llmPlusTts: Math.round(getTurnLlmPlusTtsMs(t)),
    llm: Math.round(t.llm_ttft_ms),
    tts: Math.round(t.tts_ttfb_ms),
    eagerness: t.eagerness,
    metricLabel:
      t.framework === 'livekit' && !showTotalE2e ? 'LLM + TTS' : 'Total E2E',
  }));

  // Build running average series per turn index for each framework
  let pSum = 0;
  let pCount = 0;
  let lSum = 0;
  let lCount = 0;
  const lineData = turns.map((t, idx) => {
    const val = getChartLatency(t);
    if (t.framework === 'pipecat') {
      pSum += val;
      pCount += 1;
    } else {
      lSum += val;
      lCount += 1;
    }
    return {
      turn: `T${idx + 1}`,
      pipecatAvg: pCount > 0 ? Math.round(pSum / pCount) : null,
      livekitAvg: lCount > 0 ? Math.round(lSum / lCount) : null,
    };
  });

  const comparisonRows: Array<{
    label: string;
    pipecat: string;
    livekit: string;
    highlight?: 'lower' | 'higher';
    pRaw?: number | null;
    lRaw?: number | null;
  }> = [
    {
      label: 'Turns Recorded',
      pipecat: String(pipecatSummary.count),
      livekit: String(livekitSummary.count),
    },
    {
      label: 'Avg VAD Onset',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgVad} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgVad} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.count ? pipecatSummary.avgVad : null,
      lRaw: livekitSummary.count ? livekitSummary.avgVad : null,
    },
    {
      label: 'Avg STT TTFB',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgSttTtfb} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgSttTtfb} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.count ? pipecatSummary.avgSttTtfb : null,
      lRaw: livekitSummary.count ? livekitSummary.avgSttTtfb : null,
    },
    {
      label: 'Avg Turn Detection / EOU Wait',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgTurnDetection} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgEouWait} ms (EOU wait)` : '—',
    },
    {
      label: 'Avg LLM TTFT',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgLlmTtft} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgLlmTtft} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.count ? pipecatSummary.avgLlmTtft : null,
      lRaw: livekitSummary.count ? livekitSummary.avgLlmTtft : null,
    },
    {
      label: 'Avg TTS TTFB',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgTtsTtfb} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgTtsTtfb} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.count ? pipecatSummary.avgTtsTtfb : null,
      lRaw: livekitSummary.count ? livekitSummary.avgTtsTtfb : null,
    },
    {
      label: 'Primary Comparison (Pipecat E2E vs LiveKit LLM+TTS)',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgE2e} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgLlmPlusTts} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.count ? pipecatSummary.avgE2e : null,
      lRaw: livekitSummary.count ? livekitSummary.avgLlmPlusTts : null,
    },
    {
      label: 'Sub-500ms Rate',
      pipecat: pipecatSummary.count ? `${pipecatSummary.sub500Rate}%` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.sub500Rate}%` : '—',
      highlight: 'higher',
      pRaw: pipecatSummary.count ? pipecatSummary.sub500Rate : null,
      lRaw: livekitSummary.count ? livekitSummary.sub500Rate : null,
    },
    {
      label: 'Total E2E (incl. EOU Wait)',
      pipecat: pipecatSummary.count ? `${pipecatSummary.avgE2e} ms` : '—',
      livekit: livekitSummary.count ? `${livekitSummary.avgE2e} ms` : '—',
    },
    {
      label: 'Avg Interruption',
      pipecat: pipecatSummary.avgInterruption !== null ? `${pipecatSummary.avgInterruption} ms` : '—',
      livekit: livekitSummary.avgInterruption !== null ? `${livekitSummary.avgInterruption} ms` : '—',
      highlight: 'lower',
      pRaw: pipecatSummary.avgInterruption,
      lRaw: livekitSummary.avgInterruption,
    },
  ];

  return (
    <section
      aria-labelledby="history-heading"
      className="mt-6 space-y-6 rounded-2xl border border-gray-800 bg-gray-900 p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="history-heading" className="text-lg font-semibold text-white">
            Latency History &amp; Side-by-Side Comparison
          </h2>
          <p className="text-xs text-gray-400">
            {showTotalE2e
              ? 'Last 10 turns Total E2E latency (includes LiveKit EOU wait), running averages, and breakdown'
              : 'Fair comparison: Pipecat End-to-End vs LiveKit LLM+TTS (excludes EOU wait)'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <label
            htmlFor="show-total-e2e-toggle"
            className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-gray-700 bg-gray-800/80 px-3 py-1.5 text-xs font-medium text-gray-200 transition hover:bg-gray-700/80"
          >
            <input
              id="show-total-e2e-toggle"
              type="checkbox"
              checked={showTotalE2e}
              onChange={(e) => setShowTotalE2e(e.target.checked)}
              className="h-3.5 w-3.5 cursor-pointer accent-violet-500"
            />
            <span>Show Total E2E</span>
          </label>

          <div className="flex items-center gap-3 text-xs text-gray-300">
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm bg-blue-500" />
              Pipecat (E2E)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm bg-violet-500" />
              LiveKit ({showTotalE2e ? 'Total E2E' : 'LLM+TTS'})
            </span>
          </div>

          {turns.length > 0 && onClear && (
            <button
              type="button"
              onClick={onClear}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs font-medium text-gray-300 transition hover:bg-gray-700 hover:text-white"
            >
              Reset Metrics
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-gray-800 bg-gray-950/60 p-4">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-gray-400">
            {showTotalE2e
              ? 'Total E2E Latency per Turn (Last 10)'
              : 'Fair Comparison Latency per Turn (Last 10)'}
          </h3>
          {!showTotalE2e && (
            <p className="mb-2 text-[11px] text-gray-500">
              LiveKit: LLM+TTS shown (excludes turn detection wait for fair comparison)
            </p>
          )}
          {barData.length === 0 ? (
            <p className="py-20 text-center text-sm text-gray-500">
              Complete voice turns on Pipecat or LiveKit to compare latency bars.
            </p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={barData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="name" stroke="#9ca3af" fontSize={12} />
                  <YAxis stroke="#9ca3af" fontSize={12} unit="ms" />
                  <Tooltip
                    content={({ active, payload, label }) => {
                      if (!active || !payload?.length) return null;
                      const entry = payload[0]?.payload;
                      return (
                        <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs text-gray-200 shadow-lg">
                          <p className="font-semibold text-white">
                            {label} · {entry?.framework}
                          </p>
                          <p className="mt-1 font-mono text-gray-100">
                            {entry?.metricLabel}: {entry?.value} ms
                          </p>
                          {entry?.framework === 'livekit' && !showTotalE2e && (
                            <p className="mt-1 text-[11px] text-violet-300">
                              LiveKit: LLM+TTS shown (excludes turn detection wait for fair comparison)
                            </p>
                          )}
                        </div>
                      );
                    }}
                  />
                  <ReferenceLine
                    y={500}
                    stroke="#ef4444"
                    strokeDasharray="4 4"
                    label={{ value: '500ms target', fill: '#fca5a5', fontSize: 11, position: 'insideTopRight' }}
                  />
                  <Bar dataKey="value" radius={[6, 6, 0, 0]}>
                    {barData.map((entry, idx) => (
                      <Cell
                        key={`cell-${idx}`}
                        fill={entry.framework === 'pipecat' ? PIPECAT_BLUE : LIVEKIT_PURPLE}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-gray-800 bg-gray-950/60 p-4">
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-gray-400">
            {showTotalE2e
              ? 'Running Average Total E2E Latency'
              : 'Running Average Latency (Pipecat E2E vs LiveKit LLM+TTS)'}
          </h3>
          {!showTotalE2e && (
            <p className="mb-2 text-[11px] text-gray-500">
              LiveKit: LLM+TTS shown (excludes turn detection wait for fair comparison)
            </p>
          )}
          {lineData.length === 0 ? (
            <p className="py-20 text-center text-sm text-gray-500">
              Running averages appear after the first completed turn.
            </p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={lineData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="turn" stroke="#9ca3af" fontSize={12} />
                  <YAxis stroke="#9ca3af" fontSize={12} unit="ms" />
                  <Tooltip
                    content={({ active, payload, label }) => {
                      if (!active || !payload?.length) return null;
                      return (
                        <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs text-gray-200 shadow-lg">
                          <p className="font-semibold text-white">{label}</p>
                          {payload.map((item) => (
                            <p key={String(item.dataKey)} className="mt-1 font-mono" style={{ color: item.color }}>
                              {item.name}: {item.value} ms
                            </p>
                          ))}
                          {!showTotalE2e && (
                            <p className="mt-1 text-[11px] text-violet-300">
                              LiveKit: LLM+TTS shown (excludes turn detection wait for fair comparison)
                            </p>
                          )}
                        </div>
                      );
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <ReferenceLine y={500} stroke="#ef4444" strokeDasharray="4 4" />
                  <Line
                    type="monotone"
                    dataKey="pipecatAvg"
                    name="Pipecat Avg E2E (ms)"
                    stroke={PIPECAT_BLUE}
                    strokeWidth={2.5}
                    dot={{ r: 3 }}
                    connectNulls
                  />
                  <Line
                    type="monotone"
                    dataKey="livekitAvg"
                    name={showTotalE2e ? 'LiveKit Avg Total E2E (ms)' : 'LiveKit Avg LLM+TTS (ms)'}
                    stroke={LIVEKIT_PURPLE}
                    strokeWidth={2.5}
                    dot={{ r: 3 }}
                    connectNulls
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="overflow-x-auto rounded-xl border border-gray-800 bg-gray-950/60">
        <table className="w-full text-left text-sm">
          <caption className="border-b border-gray-800 px-4 py-3 text-left text-xs font-semibold uppercase tracking-wider text-gray-400">
            Side-by-Side Average Metrics Comparison
          </caption>
          <thead className="border-b border-gray-800 bg-gray-900/80 text-xs uppercase text-gray-400">
            <tr>
              <th scope="col" className="px-4 py-3">
                Metric
              </th>
              <th scope="col" className="px-4 py-3 text-blue-300">
                Pipecat (Smart Turn v3)
              </th>
              <th scope="col" className="px-4 py-3 text-violet-300">
                LiveKit (Built-in Turn Detector)
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800/80">
            {comparisonRows.map((row) => {
              let pBetter = false;
              let lBetter = false;
              if (
                row.pRaw !== null &&
                row.pRaw !== undefined &&
                row.lRaw !== null &&
                row.lRaw !== undefined &&
                row.pRaw !== row.lRaw
              ) {
                if (row.highlight === 'lower') {
                  pBetter = row.pRaw < row.lRaw;
                  lBetter = row.lRaw < row.pRaw;
                } else if (row.highlight === 'higher') {
                  pBetter = row.pRaw > row.lRaw;
                  lBetter = row.lRaw > row.pRaw;
                }
              }

              return (
                <tr key={row.label} className="hover:bg-gray-900/40">
                  <th scope="row" className="px-4 py-2.5 font-medium text-gray-300">
                    {row.label}
                  </th>
                  <td
                    className={`px-4 py-2.5 font-mono ${
                      pBetter ? 'font-semibold text-emerald-300' : 'text-gray-200'
                    }`}
                  >
                    {row.pipecat}
                  </td>
                  <td
                    className={`px-4 py-2.5 font-mono ${
                      lBetter ? 'font-semibold text-emerald-300' : 'text-gray-200'
                    }`}
                  >
                    {row.livekit}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
