import { useCallback, useState } from 'react';
import { EagernessSlider } from './components/EagernessSlider';
import { FrameworkToggle } from './components/FrameworkToggle';
import { MetricsHistory } from './components/MetricsHistory';
import { MetricsPanel } from './components/MetricsPanel';
import { TtsSelector } from './components/TtsSelector';
import { VoiceAgent } from './components/VoiceAgent';
import { useLiveKit } from './hooks/useLiveKit';
import { useMetrics } from './hooks/useMetrics';
import { usePipecat } from './hooks/usePipecat';
import type { Framework, TranscriptMessage, TtsProvider } from './types/metrics';

export function App() {
  const [framework, setFramework] = useState<Framework>('pipecat');
  const [eagerness, setEagerness] = useState<number>(3);
  const [ttsProvider, setTtsProvider] = useState<TtsProvider>('piper');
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
    clearMetrics,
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
    ttsProvider,
    onTurnMetrics: recordTurn,
    onTranscript: handleTranscript,
    onInterruption: (ms) => recordInterruption('pipecat', ms),
  });

  const livekit = useLiveKit({
    eagerness,
    ttsProvider,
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

  const handleEagernessChange = useCallback(
    (next: number) => {
      setEagerness(next);
      void pipecat.updateEagerness(next);
      void livekit.updateEagerness(next);
    },
    [livekit, pipecat],
  );

  const handleTtsChange = useCallback(
    async (next: TtsProvider) => {
      if (next === ttsProvider) return;
      const wasActive =
        activeClient.status !== 'disconnected' && activeClient.status !== 'error';
      setTtsProvider(next);
      void pipecat.updateTtsProvider(next);
      void livekit.updateTtsProvider(next);

      if (wasActive) {
        await activeClient.disconnect();
        await activeClient.connect(next);
      }
    },
    [activeClient, livekit, pipecat, ttsProvider],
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
              Sub-500ms voice pipeline arena — Deepgram Nova-3 · Groq LLM · Switchable TTS
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <FrameworkToggle value={framework} onChange={(next) => void handleSwitchFramework(next)} />
            <TtsSelector value={ttsProvider} onChange={(next) => void handleTtsChange(next)} />
            <EagernessSlider
              value={eagerness}
              framework={framework}
              onChange={handleEagernessChange}
            />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl p-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <VoiceAgent
            framework={framework}
            ttsProvider={ttsProvider}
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
            ttsProvider={ttsProvider}
            eagerness={eagerness}
            latestTurn={latestTurn}
            liveStages={activeClient.liveStages}
            summary={activeSummary}
            lastInterruptionMs={lastInterruptionMs[framework]}
          />
        </div>

        <MetricsHistory
          turns={turns}
          pipecatSummary={pipecatSummary}
          livekitSummary={livekitSummary}
          onClear={clearMetrics}
        />
      </main>
    </div>
  );
}

export default App;
