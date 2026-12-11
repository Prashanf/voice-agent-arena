import { useCallback, useEffect, useRef, useState } from 'react';
import { Room, RoomEvent, Track, type RemoteTrack } from 'livekit-client';
import type { ConnectionState, MetricsWsEnvelope, TranscriptMessage, TtsProvider, TurnMetrics } from '../types/metrics';

const LIVEKIT_HTTP = import.meta.env.VITE_LIVEKIT_SERVER_URL || 'http://localhost:8002';
const LIVEKIT_WS = LIVEKIT_HTTP.replace(/^http/, 'ws');

interface UseLiveKitOptions {
  eagerness: number;
  ttsProvider: TtsProvider;
  onTurnMetrics?: (metrics: TurnMetrics) => void;
  onTranscript?: (msg: TranscriptMessage) => void;
  onInterruption?: (ms: number) => void;
}

export function useLiveKit({ eagerness, ttsProvider, onTurnMetrics, onTranscript, onInterruption }: UseLiveKitOptions) {
  const [status, setStatus] = useState<ConnectionState>('disconnected');
  const [isMuted, setIsMuted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [liveStages, setLiveStages] = useState<Record<string, number>>({});

  const roomRef = useRef<Room | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const audioElsRef = useRef<HTMLAudioElement[]>([]);
  const activeRoomNameRef = useRef<string | null>(null);
  const seenTurnIdsRef = useRef<Set<number>>(new Set());

  const onTurnMetricsRef = useRef(onTurnMetrics);
  const onTranscriptRef = useRef(onTranscript);
  const onInterruptionRef = useRef(onInterruption);
  onTurnMetricsRef.current = onTurnMetrics;
  onTranscriptRef.current = onTranscript;
  onInterruptionRef.current = onInterruption;

  const handleEnvelope = useCallback((envelope: MetricsWsEnvelope) => {
    const { event, data } = envelope;
    if (event === 'turn_complete') {
      const turn = data as unknown as TurnMetrics;
      if (seenTurnIdsRef.current.has(turn.turn_id)) {
        return;
      }
      seenTurnIdsRef.current.add(turn.turn_id);
      onTurnMetricsRef.current?.(turn);
      setLiveStages({});
    } else if (event === 'stage_metric') {
      const stage = String(data.stage || '');
      const value = Number(data.value_ms || 0);
      if (stage) {
        setLiveStages((prev) => ({ ...prev, [stage]: value }));
      }
    } else if (event === 'transcript') {
      const speaker = data.speaker === 'assistant' ? 'assistant' : 'user';
      const text = String(data.text || '');
      const isFinal = Boolean(data.is_final);
      const timestamp = Number(data.timestamp || Date.now() / 1000);
      if (text.trim()) {
        onTranscriptRef.current?.({
          id: `livekit-${speaker}-${isFinal ? 'final' : 'interim'}`,
          speaker,
          text,
          isFinal,
          timestamp,
          framework: 'livekit',
        });
      }
    } else if (event === 'status') {
      const nextStatus = String(data.status || '');
      if (
        nextStatus === 'connected' ||
        nextStatus === 'listening' ||
        nextStatus === 'thinking' ||
        nextStatus === 'speaking' ||
        nextStatus === 'disconnected'
      ) {
        setStatus(nextStatus);
      }
    } else if (event === 'interruption') {
      const ms = Number(data.interruption_ms || 0);
      if (ms > 0) {
        onInterruptionRef.current?.(ms);
      }
    } else if (event === 'error') {
      setError(String(data.message || 'LiveKit agent error'));
      setStatus('error');
    }
  }, []);

  const connectWebSocket = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      return;
    }
    const ws = new WebSocket(`${LIVEKIT_WS}/ws/metrics`);
    ws.onmessage = (evt) => {
      try {
        handleEnvelope(JSON.parse(evt.data) as MetricsWsEnvelope);
      } catch {
        // Ignore malformed WS message
      }
    };
    wsRef.current = ws;
  }, [handleEnvelope]);

  const disconnect = useCallback(async () => {
    if (roomRef.current) {
      try {
        await roomRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      roomRef.current = null;
    }
    audioElsRef.current.forEach((el) => {
      el.pause();
      el.srcObject = null;
      el.remove();
    });
    audioElsRef.current = [];
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    activeRoomNameRef.current = null;
    setIsMuted(false);
    setLiveStages({});
    setStatus('disconnected');
  }, []);

  const connect = useCallback(async (overrideTts?: TtsProvider) => {
    const activeTts = overrideTts || ttsProvider;
    setError(null);
    setStatus('connecting');
    seenTurnIdsRef.current.clear();
    connectWebSocket();

    try {
      const res = await fetch(`${LIVEKIT_HTTP}/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eagerness, tts_provider: activeTts }),
      });

      if (!res.ok) {
        let message = `LiveKit /token failed (${res.status})`;
        try {
          const errJson = await res.json();
          if (errJson.detail) message = String(errJson.detail);
        } catch {
          // keep default message
        }
        throw new Error(message);
      }

      const { token, url, room_name } = await res.json();
      activeRoomNameRef.current = room_name;

      const room = new Room({
        adaptiveStream: true,
        dynacast: true,
      });
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind === Track.Kind.Audio) {
          const el = track.attach() as HTMLAudioElement;
          el.autoplay = true;
          document.body.appendChild(el);
          audioElsRef.current.push(el);
          void el.play().catch(() => {});
        }
      });

      room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
        try {
          const decoded = new TextDecoder().decode(payload);
          handleEnvelope(JSON.parse(decoded) as MetricsWsEnvelope);
        } catch {
          // Ignore non-JSON data messages
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        setStatus('disconnected');
      });

      await room.connect(url, token);
      await room.localParticipant.setMicrophoneEnabled(true);
      setStatus('connected');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to connect to LiveKit';
      await disconnect();
      setError(msg);
      setStatus('error');
    }
  }, [connectWebSocket, disconnect, eagerness, handleEnvelope, ttsProvider]);

  const toggleMute = useCallback(() => {
    if (!roomRef.current) return;
    const nextMuted = !isMuted;
    void roomRef.current.localParticipant.setMicrophoneEnabled(!nextMuted);
    setIsMuted(nextMuted);
  }, [isMuted]);

  const updateEagerness = useCallback(async (nextValue: number) => {
    try {
      await fetch(`${LIVEKIT_HTTP}/eagerness`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          eagerness: nextValue,
          room_name: activeRoomNameRef.current,
        }),
      });
    } catch {
      // Ignore if offline
    }

    if (roomRef.current?.localParticipant) {
      try {
        const bytes = new TextEncoder().encode(
          JSON.stringify({ type: 'set_eagerness', eagerness: nextValue }),
        );
        await roomRef.current.localParticipant.publishData(bytes, { reliable: true });
      } catch {
        // Ignore if room disconnected
      }
    }
  }, []);

  const updateTtsProvider = useCallback(async (nextTts: TtsProvider) => {
    try {
      await fetch(`${LIVEKIT_HTTP}/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tts_provider: nextTts }),
      });
    } catch {
      // Ignore if offline
    }
  }, []);

  useEffect(() => {
    return () => {
      void disconnect();
    };
  }, [disconnect]);

  return {
    status,
    isMuted,
    error,
    liveStages,
    connect,
    disconnect,
    toggleMute,
    updateEagerness,
    updateTtsProvider,
  };
}
