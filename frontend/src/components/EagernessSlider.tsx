import { useId } from 'react';
import type { Framework } from '../types/metrics';

interface EagernessSliderProps {
  value: number;
  framework: Framework;
  onChange: (next: number) => void;
}

const EAGERNESS_META: Record<
  number,
  { label: string; pipecatStopSecs: number; livekitDelaySecs: number }
> = {
  1: { label: 'Very Patient', pipecatStopSecs: 0.5, livekitDelaySecs: 0.8 },
  2: { label: 'Patient', pipecatStopSecs: 0.4, livekitDelaySecs: 0.6 },
  3: { label: 'Balanced', pipecatStopSecs: 0.3, livekitDelaySecs: 0.4 },
  4: { label: 'Eager', pipecatStopSecs: 0.2, livekitDelaySecs: 0.2 },
  5: { label: 'Very Eager', pipecatStopSecs: 0.1, livekitDelaySecs: 0.1 },
};

export function EagernessSlider({ value, framework, onChange }: EagernessSliderProps) {
  const sliderId = useId();
  const descId = useId();
  const clamped = Math.min(5, Math.max(1, value));
  const meta = EAGERNESS_META[clamped];
  const progressPct = ((clamped - 1) / 4) * 100;

  return (
    <div className="flex flex-col gap-1.5 rounded-xl border border-gray-800 bg-gray-900/90 px-4 py-2.5 sm:min-w-[300px]">
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={sliderId} className="text-xs font-semibold text-gray-200">
          Turn Eagerness
        </label>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
            framework === 'pipecat'
              ? 'bg-blue-500/15 text-blue-300'
              : 'bg-violet-500/15 text-violet-300'
          }`}
        >
          {clamped}/5 · {meta.label}
        </span>
      </div>

      <input
        id={sliderId}
        type="range"
        min={1}
        max={5}
        step={1}
        value={clamped}
        aria-describedby={descId}
        style={{ '--range-progress': `${progressPct}%` } as React.CSSProperties}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full cursor-pointer"
      />

      <div id={descId} className="flex items-center justify-between text-[11px] text-gray-400">
        <span>1 Patient</span>
        <span className="font-mono text-gray-300">
          {framework === 'pipecat'
            ? `Smart Turn stop_secs: ${meta.pipecatStopSecs}s`
            : `Endpointing delay: ${meta.livekitDelaySecs}s`}
        </span>
        <span>5 Eager</span>
      </div>
    </div>
  );
}
