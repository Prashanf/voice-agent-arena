import type { ConnectionState, Framework } from '../types/metrics';

interface StatusIndicatorProps {
  status: ConnectionState;
  framework: Framework;
  isMuted: boolean;
}

const STATUS_META: Record<ConnectionState, { label: string; dotClass: string; badgeClass: string; symbol: string }> = {
  disconnected: {
    label: 'Disconnected',
    dotClass: 'bg-gray-500',
    badgeClass: 'border-gray-700 bg-gray-800/80 text-gray-300',
    symbol: '○',
  },
  connecting: {
    label: 'Connecting…',
    dotClass: 'bg-amber-400 animate-pulse',
    badgeClass: 'border-amber-500/40 bg-amber-500/10 text-amber-200',
    symbol: '◔',
  },
  connected: {
    label: 'Ready — Speak anytime',
    dotClass: 'bg-emerald-400',
    badgeClass: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200',
    symbol: '●',
  },
  listening: {
    label: 'Listening',
    dotClass: 'bg-red-400 animate-ping',
    badgeClass: 'border-red-500/50 bg-red-500/15 text-red-200',
    symbol: '◉',
  },
  thinking: {
    label: 'Thinking (LLM)',
    dotClass: 'bg-yellow-400 animate-pulse',
    badgeClass: 'border-yellow-500/40 bg-yellow-500/10 text-yellow-200',
    symbol: '◈',
  },
  speaking: {
    label: 'Speaking (TTS)',
    dotClass: 'bg-blue-400 animate-pulse',
    badgeClass: 'border-blue-500/40 bg-blue-500/10 text-blue-200',
    symbol: '▶',
  },
  error: {
    label: 'Connection Error',
    dotClass: 'bg-red-500',
    badgeClass: 'border-red-500/50 bg-red-950/60 text-red-200',
    symbol: '✕',
  },
};

export function StatusIndicator({ status, framework, isMuted }: StatusIndicatorProps) {
  const meta = STATUS_META[status];
  const fwLabel = framework === 'pipecat' ? 'Pipecat' : 'LiveKit';

  return (
    <div className="flex flex-wrap items-center gap-2" aria-live="polite" aria-atomic="true">
      <span
        className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${meta.badgeClass}`}
      >
        <span aria-hidden="true" className="relative flex h-2.5 w-2.5 items-center justify-center">
          <span className={`inline-block h-2 w-2 rounded-full ${meta.dotClass}`} />
        </span>
        <span aria-hidden="true">{meta.symbol}</span>
        <span>{meta.label}</span>
      </span>

      <span
        className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold ${
          framework === 'pipecat'
            ? 'border-blue-500/40 bg-blue-500/10 text-blue-300'
            : 'border-violet-500/40 bg-violet-500/10 text-violet-300'
        }`}
      >
        {fwLabel}
      </span>

      {isMuted && status !== 'disconnected' && (
        <span className="inline-flex items-center rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-xs font-medium text-amber-200">
          Mic Muted
        </span>
      )}
    </div>
  );
}
