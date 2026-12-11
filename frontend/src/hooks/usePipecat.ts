import { useCallback, useEffect, useRef, useState } from 'react';
import Daily, { DailyCall } from '@daily-co/daily-js';
import type { ConnectionState, MetricsWsEnvelope, TranscriptMessage, TtsProvider, TurnMetrics } from '../types/metrics';

const PIPECAT_HTTP = import.meta.env.VITE_PIPECAT_URL || 'http://localhost:8001';
const PIPECAT_WS = PIPECAT_HTTP.replace(/^http/, 'ws');

interface UsePipecatOptions {
  eagerness: number;
  ttsProvider: TtsProvider;
  onTurnMetrics?: (metrics: TurnMetrics) => void;
  onTranscript?: (msg: TranscriptMessage) => void;
  onInterruption?: (ms: number) => void;
}

export function usePipecat({ eagerness, ttsProvider, onTurnMetrics, onTranscript, onInterruption }: UsePipecatOptions) {
  const [status, setStatus] = useState<ConnectionState>('disconnected');
  const [isMuted, setIsMuted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [liveStages, setLiveStages] = useState<Record<string, number>>({});

  const pcRef = useRef<RTCPeerConnection | null>(null);
  const localStreamRef = useRef<MediaStream | null>(null);
  const remoteAudioRef = useRef<HTMLAudioElement | null>(null);
  const dailyCallRef = useRef<DailyCall | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const pcIdRef = useRef<string | null>(null);

  const onTurnMetricsRef = useRef(onTurnMetrics);
  const onTranscriptRef = useRef(onTranscript);
  const onInterruptionRef = useRef(onInterruption);
  onTurnMetricsRef.current = onTurnMetrics;
  onTranscriptRef.current = onTranscript;
  onInterruptionRef.current = onInterruption;

  const handleWsMessage = useCallback((raw: string) => {
    try {
      const payload = JSON.parse(raw) as MetricsWsEnvelope;
      const { event, data } = payload;

      if (event === 'turn_complete') {
        onTurnMetricsRef.current?.(data as unknown as TurnMetrics);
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
            id: `pipecat-${speaker}-${isFinal ? 'final' : 'interim'}`,
            speaker,
            text,
            isFinal,
            timestamp,
            framework: 'pipecat',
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
        setError(String(data.message || 'Pipecat pipeline error'));
        setStatus('error');
      }
    } catch {
      // Ignore malformed WS packets
    }
  }, []);

  const connectWebSocket = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      return;
    }
    const ws = new WebSocket(`${PIPECAT_WS}/ws/metrics`);
    ws.onmessage = (evt) => handleWsMessage(evt.data);
    ws.onerror = () => {
      // Connection error handled via state on active session
    };
    wsRef.current = ws;
  }, [handleWsMessage]);

  const disconnect = useCallback(async () => {
    if (pcRef.current) {
      pcRef.current.close();
      pcRef.current = null;
    }
    if (localStreamRef.current) {
      localStreamRef.current.getTracks().forEach((t) => t.stop());
      localStreamRef.current = null;
    }
    if (remoteAudioRef.current) {
      remoteAudioRef.current.srcObject = null;
      remoteAudioRef.current = null;
    }
    if (dailyCallRef.current) {
      try {
        await dailyCallRef.current.leave();
        await dailyCallRef.current.destroy();
      } catch {
        // Ignore cleanup errors
      }
      dailyCallRef.current = null;
    }
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    pcIdRef.current = null;
    setIsMuted(false);
    setLiveStages({});
    setStatus('disconnected');

    try {
      await fetch(`${PIPECAT_HTTP}/stop`, { method: 'POST' });
    } catch {
      // Server may already be offline
    }
  }, []);

  const connect = useCallback(async (overrideTts?: TtsProvider) => {
    const activeTts = overrideTts || ttsProvider;
    setError(null);
    setStatus('connecting');
    connectWebSocket();

    try {
      const startRes = await fetch(`${PIPECAT_HTTP}/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eagerness, tts_provider: activeTts }),
      });
      if (!startRes.ok) {
        const msg = await startRes.text();
        throw new Error(msg || `Pipecat /start failed (${startRes.status})`);
      }
      const startData = await startRes.json();

      if (startData.transport === 'daily' && startData.room_url) {
        const call = Daily.createCallObject({ audioSource: true, videoSource: false });
        dailyCallRef.current = call;
        call.on('joined-meeting', () => setStatus('connected'));
        call.on('left-meeting', () => setStatus('disconnected'));
        call.on('error', (ev) => {
          setError(ev?.errorMsg || 'Daily transport error');
          setStatus('error');
        });
        await call.join({ url: startData.room_url, token: startData.token });
        return;
      }

      // SmallWebRTC signaling
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
      localStreamRef.current = stream;

      const pc = new RTCPeerConnection({
        iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
      });
      pc.createDataChannel('rtvi', { ordered: true });
      pcRef.current = pc;

      stream.getAudioTracks().forEach((track) => {
        pc.addTrack(track, stream);
      });

      const audioEl = new Audio();
      audioEl.autoplay = true;
      remoteAudioRef.current = audioEl;

      pc.ontrack = (event) => {
        if (event.streams && event.streams[0]) {
          audioEl.srcObject = event.streams[0];
          void audioEl.play().catch(() => {});
        }
      };

      const pendingCandidates: RTCIceCandidateInit[] = [];
      pc.onicecandidate = async (event) => {
        if (!event.candidate) return;
        const candidateInit = event.candidate.toJSON();
        if (!pcIdRef.current) {
          pendingCandidates.push(candidateInit);
          return;
        }
        await fetch(`${PIPECAT_HTTP}/offer`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            pc_id: pcIdRef.current,
            candidates: [
              {
                candidate: candidateInit.candidate || '',
                sdpMid: candidateInit.sdpMid || '0',
                sdpMLineIndex: candidateInit.sdpMLineIndex ?? 0,
              },
            ],
          }),
        }).catch(() => {});
      };

      pc.onconnectionstatechange = () => {
        if (pc.connectionState === 'connected') {
          setStatus('connected');
        } else if (pc.connectionState === 'failed' || pc.connectionState === 'closed') {
          setStatus('disconnected');
        }
      };

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);

      const offerRes = await fetch(`${PIPECAT_HTTP}/offer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sdp: offer.sdp,
          type: offer.type,
          eagerness,
          tts_provider: activeTts,
        }),
      });
      if (!offerRes.ok) {
        const msg = await offerRes.text();
        throw new Error(msg || `WebRTC /offer failed (${offerRes.status})`);
      }

      const answer = await offerRes.json();
      pcIdRef.current = answer.pc_id || null;
      await pc.setRemoteDescription(new RTCSessionDescription({ sdp: answer.sdp, type: answer.type }));

      if (pcIdRef.current && pendingCandidates.length > 0) {
        await fetch(`${PIPECAT_HTTP}/offer`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            pc_id: pcIdRef.current,
            candidates: pendingCandidates.map((c) => ({
              candidate: c.candidate || '',
              sdpMid: c.sdpMid || '0',
              sdpMLineIndex: c.sdpMLineIndex ?? 0,
            })),
          }),
        }).catch(() => {});
      }

      setStatus('connected');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to connect to Pipecat';
      setError(msg);
      setStatus('error');
      await disconnect();
      setError(msg);
      setStatus('error');
    }
  }, [connectWebSocket, disconnect, eagerness, ttsProvider]);

  const toggleMute = useCallback(() => {
    const nextMuted = !isMuted;
    if (localStreamRef.current) {
      localStreamRef.current.getAudioTracks().forEach((t) => {
        t.enabled = !nextMuted;
      });
    }
    if (dailyCallRef.current) {
      dailyCallRef.current.setLocalAudio(!nextMuted);
    }
    setIsMuted(nextMuted);
  }, [isMuted]);

  const updateEagerness = useCallback(async (nextValue: number) => {
    try {
      await fetch(`${PIPECAT_HTTP}/eagerness`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eagerness: nextValue }),
      });
    } catch {
      // Ignore if server offline
    }
  }, []);

  const updateTtsProvider = useCallback(async (nextTts: TtsProvider) => {
    try {
      await fetch(`${PIPECAT_HTTP}/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tts_provider: nextTts }),
      });
    } catch {
      // Ignore if server offline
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
