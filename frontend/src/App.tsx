import { useCallback, useState } from 'react';
import { VoiceAgent } from './components/VoiceAgent';
import { usePipecat } from './hooks/usePipecat';
import type { Framework, TranscriptMessage, TurnMetrics } from './types/metrics';

export function App() {
  const [framework] = useState<Framework>('pipecat');
  const [eagerness] = useState<number>(3);
  const [metrics, setMetrics] = useState<TurnMetrics[]>([]);
  const [transcript, setTranscript] = useState<TranscriptMessage[]>([]);

  const handleTranscript = useCallback((msg: TranscriptMessage) => {
    setTranscript((prev) => {
      const interimIdx = prev.findIndex(
        (m) => !m.isFinal && m.speaker === msg.speaker && m.framework === msg.framework,
      );
      if (interimIdx !== -1) {
        const updated = [...prev];
        updated[interimIdx] = {
          ...msg,
          id: msg.isFinal ? `${msg.framework}-${msg.speaker}-${Date.now()}` : updated[interimIdx].id,
        };
        return updated;
      }
      return [
        ...prev,
        {
          ...msg,
          id: msg.isFinal ? `${msg.framework}-${msg.speaker}-${Date.now()}-${prev.length}` : msg.id,
        },
      ];
    });
  }, []);

  const handleTurnMetrics = useCallback((turn: TurnMetrics) => {
    setMetrics((prev) => [...prev, turn]);
  }, []);

  const pipecat = usePipecat({
    eagerness,
    onTurnMetrics: handleTurnMetrics,
    onTranscript: handleTranscript,
  });

  return (
    <div data-framework={framework} className="min-h-screen bg-gray-950 text-gray-100">
      <header className="border-b border-gray-800 bg-gray-900/70 px-6 py-4">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-white">
              Voice Agent Framework Comparison
            </h1>
            <p className="text-xs text-gray-400">
              Sub-500ms voice pipeline arena — Pipecat vs LiveKit
            </p>
          </div>
          <span className="rounded-full border border-blue-500/40 bg-blue-500/10 px-3 py-1 text-xs font-medium text-blue-300">
            Turns recorded: {metrics.length}
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl p-6">
        <VoiceAgent
          framework={framework}
          status={pipecat.status}
          isMuted={pipecat.isMuted}
          error={pipecat.error}
          transcript={transcript}
          onConnect={() => void pipecat.connect()}
          onDisconnect={() => void pipecat.disconnect()}
          onToggleMute={pipecat.toggleMute}
          onClearTranscript={() => setTranscript([])}
        />
      </main>
    </div>
  );
}

export default App;
