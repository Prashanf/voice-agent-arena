import type { Framework } from '../types/metrics';

interface FrameworkToggleProps {
  value: Framework;
  onChange: (next: Framework) => void;
  disabled?: boolean;
}

export function FrameworkToggle({ value, onChange, disabled = false }: FrameworkToggleProps) {
  return (
    <div
      role="group"
      aria-label="Voice framework selector"
      className="inline-flex items-center rounded-full border border-gray-800 bg-gray-900 p-1"
    >
      <button
        type="button"
        disabled={disabled}
        aria-pressed={value === 'pipecat'}
        onClick={() => onChange('pipecat')}
        className={`flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold transition ${
          value === 'pipecat'
            ? 'bg-blue-600 text-white shadow-sm shadow-blue-500/30'
            : 'text-gray-400 hover:text-gray-200'
        } disabled:cursor-not-allowed disabled:opacity-60`}
      >
        <span
          aria-hidden="true"
          className={`h-2 w-2 rounded-full ${value === 'pipecat' ? 'bg-white' : 'bg-blue-500/60'}`}
        />
        <span>Pipecat</span>
      </button>

      <button
        type="button"
        disabled={disabled}
        aria-pressed={value === 'livekit'}
        onClick={() => onChange('livekit')}
        className={`flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold transition ${
          value === 'livekit'
            ? 'bg-violet-600 text-white shadow-sm shadow-violet-500/30'
            : 'text-gray-400 hover:text-gray-200'
        } disabled:cursor-not-allowed disabled:opacity-60`}
      >
        <span
          aria-hidden="true"
          className={`h-2 w-2 rounded-full ${value === 'livekit' ? 'bg-white' : 'bg-violet-500/60'}`}
        />
        <span>LiveKit</span>
      </button>
    </div>
  );
}
