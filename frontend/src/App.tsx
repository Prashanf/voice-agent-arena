import { useCallback, useState } from 'react';
import { FrameworkToggle } from './components/FrameworkToggle';
import { MetricsPanel } from './components/MetricsPanel';
import { VoiceAgent } from './components/VoiceAgent';
import { useLiveKit } from './hooks/useLiveKit';
import { useMetrics } from './hooks/useMetrics';
import { usePipecat } from './hooks/usePipecat';
import type { Framework, TranscriptMessage } from './types/metrics';

export function App() {
  const [framework, setFramework] = useState<Framework>('pipecat');
  const [eagerness] = useState<number>(3);
  const [transcript, setTranscript] = useState<TranscriptMessage[]>([]);

  const {
    turns,
    pipecatTurns,
    livekitTurns,
    pipecatSummary,
    livekitSummary,
    lastInterruptionMs,
    recordTurn,
    recordInterruption,
  } = useMetrics();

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

  const pipecat = usePipecat({
    eagerness,
    onTurnMetrics: recordTurn,
    onTranscript: handleTranscript,
    onInterruption: (ms) => recordInterruption('pipecat', ms),
  });

  const livekit = useLiveKit({
    eagerness,
    onTurnMetrics: recordTurn,
    onTranscript: handleTranscript,
    onInterruption: (ms) => recordInterruption('livekit', ms),
  });

  const activeClient = framework === 'pipecat' ? pipecat : livekit;
  const activeTurns = framework === 'pipecat' ? pipecatTurns : livekitTurns;
  const activeSummary = framework === 'pipecat' ? pipecatSummary : livekitSummary;
  const latestTurn = activeTurns.length > 0 ? activeTurns[activeTurns.length - 1] : null;

  const handleSwitchFramework = useCallback(
    async (next: Framework) => {
      if (next === framework) return;
      await activeClient.disconnect();
      setFramework(next);
    },
    [activeClient, framework],
  );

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

          <div className="flex flex-wrap items-center gap-3">
            <FrameworkToggle value={framework} onChange={(next) => void handleSwitchFramework(next)} />
            <span className="rounded-full border border-gray-700 bg-gray-800 px-3 py-1 text-xs font-medium text-gray-300">
              Total turns: {turns.length}
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl p-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <VoiceAgent
            framework={framework}
            status={activeClient.status}
            isMuted={activeClient.isMuted}
            error={activeClient.error}
            transcript={transcript}
            onConnect={() => void activeClient.connect()}
            onDisconnect={() => void activeClient.disconnect()}
            onToggleMute={activeClient.toggleMute}
            onClearTranscript={() => setTranscript([])}
          />
          <MetricsPanel
            framework={framework}
            latestTurn={latestTurn}
            liveStages={activeClient.liveStages}
            summary={activeSummary}
            lastInterruptionMs={lastInterruptionMs[framework]}
          />
        </div>
      </main>
    </div>
  );
}

export default App;
