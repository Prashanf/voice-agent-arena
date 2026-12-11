import type { ConnectionState, Framework, TranscriptMessage, TtsProvider } from '../types/metrics';
import { StatusIndicator } from './StatusIndicator';
import { TranscriptView } from './TranscriptView';
import { TTS_LABELS } from './TtsSelector';

interface VoiceAgentProps {
  framework: Framework;
  ttsProvider: TtsProvider;
  status: ConnectionState;
  isMuted: boolean;
  error: string | null;
  transcript: TranscriptMessage[];
  onConnect: () => void;
  onDisconnect: () => void;
  onToggleMute: () => void;
  onClearTranscript: () => void;
}

export function VoiceAgent({
  framework,
  ttsProvider,
  status,
  isMuted,
  error,
  transcript,
  onConnect,
  onDisconnect,
  onToggleMute,
  onClearTranscript,
}: VoiceAgentProps) {
  const isActive = status !== 'disconnected' && status !== 'error';
  const isListening = status === 'listening';
  const accentRing =
    framework === 'pipecat'
      ? 'bg-blue-600 hover:bg-blue-500 shadow-blue-500/25'
      : 'bg-violet-600 hover:bg-violet-500 shadow-violet-500/25';

  return (
    <section
      aria-labelledby="voice-panel-heading"
      className="flex flex-col gap-5 rounded-2xl border border-gray-800 bg-gray-900 p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="voice-panel-heading" className="text-lg font-semibold text-white">
            Voice Session
          </h2>
          <p className="text-xs text-gray-400">
            Deepgram Nova-3 STT → Groq LLM → {TTS_LABELS[ttsProvider].name}
          </p>
        </div>
        <StatusIndicator status={status} framework={framework} isMuted={isMuted} />
      </div>

      <div className="flex flex-col items-center justify-center gap-4 rounded-xl border border-gray-800/80 bg-gray-950/60 py-8">
        <button
          type="button"
          onClick={isActive ? onDisconnect : onConnect}
          aria-pressed={isActive}
          aria-label={isActive ? 'Disconnect voice session' : `Start ${framework} voice session`}
          className={`relative flex h-24 w-24 items-center justify-center rounded-full text-white shadow-lg transition focus-visible:outline-blue-400 ${
            isActive
              ? isListening
                ? 'bg-red-600 hover:bg-red-500 shadow-red-500/30 ring-4 ring-red-500/30 animate-pulse'
                : 'bg-red-600/90 hover:bg-red-500 shadow-red-500/20'
              : accentRing
          }`}
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            className="h-9 w-9"
          >
            {isActive ? (
              <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
            ) : (
              <>
                <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                <line x1="12" x2="12" y1="19" y2="22" />
              </>
            )}
          </svg>
        </button>

        <div className="flex items-center gap-3">
          <span className="text-sm font-medium text-gray-200">
            {isActive ? 'Click to End Call' : `Click to Talk (${framework === 'pipecat' ? 'Pipecat' : 'LiveKit'})`}
          </span>

          {isActive && (
            <button
              type="button"
              onClick={onToggleMute}
              aria-pressed={isMuted}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                isMuted
                  ? 'border-amber-500/50 bg-amber-500/20 text-amber-200'
                  : 'border-gray-700 bg-gray-800 text-gray-200 hover:bg-gray-700'
              }`}
            >
              {isMuted ? 'Unmute Mic' : 'Mute Mic'}
            </button>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="mx-4 flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-950/60 px-3 py-2 text-xs text-red-200"
          >
            <span aria-hidden="true">⚠</span>
            <span>{error}</span>
          </div>
        )}
      </div>

      <TranscriptView messages={transcript} onClear={onClearTranscript} />
    </section>
  );
}
