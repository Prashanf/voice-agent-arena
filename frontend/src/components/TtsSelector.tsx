import { useId } from 'react';
import type { TtsProvider } from '../types/metrics';

interface TtsSelectorProps {
  value: TtsProvider;
  onChange: (next: TtsProvider) => void;
  disabled?: boolean;
}

export const TTS_LABELS: Record<TtsProvider, { name: string; detail: string }> = {
  piper: { name: 'Piper (Local)', detail: 'en_US-lessac-medium · ~90ms' },
  'deepgram-aura': { name: 'Deepgram Aura', detail: 'aura-asteria-en · ~300ms' },
  'deepgram-flux': { name: 'Deepgram Flux', detail: 'flux-haley-en · ~420ms' },
};

export function TtsSelector({ value, onChange, disabled = false }: TtsSelectorProps) {
  const selectId = useId();
  const hintId = useId();

  return (
    <div className="flex flex-col gap-1 rounded-xl border border-gray-800 bg-gray-900/90 px-3.5 py-2">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={selectId} className="text-xs font-semibold text-gray-200">
          TTS Engine
        </label>
        <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
          Live Switch
        </span>
      </div>

      <select
        id={selectId}
        value={value}
        disabled={disabled}
        aria-describedby={hintId}
        onChange={(e) => onChange(e.target.value as TtsProvider)}
        className="rounded-lg border border-gray-700 bg-gray-950 px-2.5 py-1.5 text-xs font-medium text-gray-100 transition hover:border-gray-600 disabled:cursor-not-allowed disabled:opacity-60"
      >
        <option value="piper">Piper (Local, Fast · ~90ms)</option>
        <option value="deepgram-aura">Deepgram Aura (WS · ~300ms)</option>
        <option value="deepgram-flux">Deepgram Flux (WS · ~420ms)</option>
      </select>

      <span id={hintId} className="font-mono text-[10px] text-gray-400">
        {TTS_LABELS[value].detail}
      </span>
    </div>
  );
}
