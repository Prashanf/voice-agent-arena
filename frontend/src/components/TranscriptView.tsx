import { useEffect, useRef } from 'react';
import type { TranscriptMessage } from '../types/metrics';

interface TranscriptViewProps {
  messages: TranscriptMessage[];
  onClear?: () => void;
}

function formatTime(unixSeconds: number): string {
  const ms = unixSeconds > 1e12 ? unixSeconds : unixSeconds * 1000;
  return new Date(ms).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function TranscriptView({ messages, onClear }: TranscriptViewProps) {
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, messages[messages.length - 1]?.text]);

  return (
    <div className="flex flex-col rounded-xl border border-gray-800 bg-gray-950/60">
      <div className="flex items-center justify-between border-b border-gray-800 px-4 py-2.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">
          Live Transcript
        </h3>
        {messages.length > 0 && onClear && (
          <button
            type="button"
            onClick={onClear}
            className="rounded px-2 py-1 text-xs text-gray-400 transition hover:bg-gray-800 hover:text-gray-200"
          >
            Clear
          </button>
        )}
      </div>

      <div
        className="scroller h-64 space-y-3 overflow-y-auto p-4"
        aria-live="polite"
        aria-relevant="additions text"
      >
        {messages.length === 0 ? (
          <p className="py-16 text-center text-sm text-gray-500">
            Start a voice session and speak to see real-time STT and LLM transcripts here.
          </p>
        ) : (
          messages.map((msg) => {
            const isUser = msg.speaker === 'user';
            const aiBubbleClass =
              msg.framework === 'pipecat'
                ? 'border-blue-500/30 bg-blue-500/15 text-blue-50'
                : 'border-violet-500/30 bg-violet-500/15 text-violet-50';

            return (
              <div
                key={msg.id}
                className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
              >
                <div className="mb-1 flex items-center gap-2 text-[11px] text-gray-400">
                  <span className="font-medium">
                    {isUser ? 'You' : msg.framework === 'pipecat' ? 'Pipecat AI' : 'LiveKit AI'}
                  </span>
                  <span>{formatTime(msg.timestamp)}</span>
                  {!msg.isFinal && (
                    <span className="rounded bg-gray-800 px-1.5 py-0.5 text-[10px] text-amber-300">
                      streaming
                    </span>
                  )}
                </div>
                <div
                  className={`max-w-[85%] rounded-2xl border px-3.5 py-2 text-sm leading-relaxed ${
                    isUser ? 'border-gray-700 bg-gray-800 text-gray-100' : aiBubbleClass
                  } ${!msg.isFinal ? 'opacity-80' : ''}`}
                >
                  {msg.text}
                </div>
              </div>
            );
          })
        )}
        <div ref={endRef} />
      </div>
    </div>
  );
}
