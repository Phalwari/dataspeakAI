import { h } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';

export interface VoiceCallModalProps {
  apiBase: string;
  sessionToken: string;
  greetingText?: string | null;
  initialEscalationId?: number | null;
  onEscalationChange?: (escalationId: number | null) => void;
  onClose: () => void;
}

export type VoiceCallStatus = 'connecting' | 'connected' | 'mic_error' | 'escalated' | 'ended' | 'error';
export type AgentState = 'idle' | 'thinking' | 'searching';

interface CaptionLine {
  id: string;
  role: string;
  text: string;
}

interface EscalationMsg {
  id: number;
  sender_role: string;
  content_masked: string;
  created_at: string;
}

export function downsamplePcm(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate: number = 24000
): ArrayBuffer {
  if (inputSampleRate <= 0 || targetSampleRate <= 0) {
    return new ArrayBuffer(0);
  }
  const ratio = inputSampleRate / targetSampleRate;
  const outLength = Math.max(1, Math.floor(input.length / ratio));
  const buffer = new ArrayBuffer(outLength * 2);
  const view = new DataView(buffer);

  for (let i = 0; i < outLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    const sample = count > 0 ? sum / count : input[start] || 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return buffer;
}

export function downsampleTo16kPcm(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  return downsamplePcm(input, inputSampleRate, 16000);
}

export function computeFloatRms(input: Float32Array): number {
  if (!input.length) return 0;
  let sumSq = 0;
  for (let i = 0; i < input.length; i++) {
    sumSq += input[i] * input[i];
  }
  return Math.sqrt(sumSq / input.length);
}

export function getVoiceActivityLabel(opts: {
  status: VoiceCallStatus;
  isMuted: boolean;
  isAgentSpeaking: boolean;
  agentState: AgentState;
}): string {
  const { status, isMuted, isAgentSpeaking, agentState } = opts;
  if (status === 'connecting') return 'Connecting...';
  if (status === 'mic_error') return 'Microphone blocked';
  if (status === 'error') return 'Connection error';
  if (status === 'ended') return 'Call ended';
  if (status === 'escalated') return 'Human support';
  if (isAgentSpeaking) return 'Speaking';
  if (agentState === 'searching') return 'Searching...';
  if (agentState === 'thinking') return 'Thinking...';
  if (isMuted) return 'Muted';
  return 'Listening';
}

const WORKLET_CODE = `
class DataSpeakPcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buf = new Float32Array(1024);
    this._idx = 0;
  }
  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input) return true;
    for (let i = 0; i < input.length; i++) {
      this._buf[this._idx++] = input[i];
      if (this._idx >= this._buf.length) {
        this.port.postMessage(this._buf.slice(0));
        this._idx = 0;
      }
    }
    return true;
  }
}
registerProcessor('dataspeak-pcm-capture', DataSpeakPcmProcessor);
`;

export function VoiceCallModal({
  apiBase,
  sessionToken,
  initialEscalationId = null,
  onEscalationChange,
  onClose,
}: VoiceCallModalProps) {
  const [status, setStatus] = useState<VoiceCallStatus>(
    initialEscalationId ? 'escalated' : 'connecting'
  );
  const [agentState, setAgentState] = useState<AgentState>('idle');
  const [isMuted, setIsMuted] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [captions, setCaptions] = useState<CaptionLine[]>([]);
  const [streamingCaption, setStreamingCaption] = useState('');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [isAgentSpeaking, setIsAgentSpeaking] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [escalationId, setEscalationId] = useState<number | null>(initialEscalationId);
  const [takeoverMsgs, setTakeoverMsgs] = useState<EscalationMsg[]>([]);
  const [replyInput, setReplyInput] = useState('');
  const [retryCounter, setRetryCounter] = useState(0);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const nextPlayTimeRef = useRef<number>(0);
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const bargeInFramesRef = useRef(0);
  const isMutedRef = useRef(false);
  const sampleRateRef = useRef<number>(24000);
  const statusRef = useRef<VoiceCallStatus>(status);
  const intentionalHangupRef = useRef(false);

  useEffect(() => {
    isMutedRef.current = isMuted;
  }, [isMuted]);

  useEffect(() => {
    statusRef.current = status;
  }, [status]);

  useEffect(() => {
    if (status !== 'connected') return;
    const timer = setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [status]);

  const stopPlayback = () => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // ignore already-stopped sources
      }
    }
    activeSourcesRef.current = [];
    setIsAgentSpeaking(false);
    if (audioCtxRef.current) {
      nextPlayTimeRef.current = audioCtxRef.current.currentTime;
    }
  };

  const playPcm16 = (arrayBuffer: ArrayBuffer) => {
    const ctx = audioCtxRef.current;
    if (!ctx || arrayBuffer.byteLength < 2) return;
    const view = new DataView(arrayBuffer);
    const len = Math.floor(arrayBuffer.byteLength / 2);
    const rate = sampleRateRef.current || 24000;
    const audioBuf = ctx.createBuffer(1, len, rate);
    const channel = audioBuf.getChannelData(0);
    for (let i = 0; i < len; i++) {
      channel[i] = view.getInt16(i * 2, true) / 32768.0;
    }
    const src = ctx.createBufferSource();
    src.buffer = audioBuf;
    src.connect(ctx.destination);
    const leadIn = activeSourcesRef.current.length === 0 ? 0.025 : 0;
    const startAt = Math.max(ctx.currentTime + leadIn, nextPlayTimeRef.current);
    src.start(startAt);
    nextPlayTimeRef.current = startAt + audioBuf.duration;
    activeSourcesRef.current.push(src);
    setIsAgentSpeaking(true);
    setAgentState('idle');
    src.onended = () => {
      activeSourcesRef.current = activeSourcesRef.current.filter((s) => s !== src);
      if (activeSourcesRef.current.length === 0) {
        setIsAgentSpeaking(false);
      }
    };
  };

  const cleanupMedia = () => {
    stopPlayback();
    if (workletNodeRef.current) {
      try {
        workletNodeRef.current.port.onmessage = null;
        workletNodeRef.current.disconnect();
      } catch {
        // ignore
      }
      workletNodeRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setMicLevel(0);
  };

  // Start WebSocket voice call & microphone capture in parallel
  useEffect(() => {
    if (initialEscalationId) return;

    let cancelled = false;
    intentionalHangupRef.current = false;
    setStatus('connecting');
    setAgentState('idle');
    setErrorText(null);
    setElapsedSec(0);
    setStreamingCaption('');

    const base = apiBase.replace(/\/$/, '');
    const wsBase = base.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://');
    const ws = new WebSocket(`${wsBase}/api/voice/web/ws?token=${encodeURIComponent(sessionToken)}`);
    ws.binaryType = 'arraybuffer';
    wsRef.current = ws;

    const handleSamples = (samples: Float32Array, inputSampleRate: number) => {
      if (cancelled || isMutedRef.current || ws.readyState !== WebSocket.OPEN) {
        setMicLevel(0);
        return;
      }
      const rms = computeFloatRms(samples);
      setMicLevel(Math.min(1, rms * 6));
      if (activeSourcesRef.current.length > 0 && rms >= 0.08) {
        bargeInFramesRef.current += 1;
        if (bargeInFramesRef.current >= 2) {
          bargeInFramesRef.current = 0;
          stopPlayback();
          ws.send(JSON.stringify({ type: 'barge_in' }));
        }
      } else {
        bargeInFramesRef.current = 0;
      }
      const pcm = downsamplePcm(samples, inputSampleRate, sampleRateRef.current || 24000);
      ws.send(pcm);
    };

    const startAudioCapture = async () => {
      try {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          throw new Error('Microphone API unavailable');
        }
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const ctx = new AudioCtx();
        if (ctx.state === 'suspended') {
          await ctx.resume();
        }
        if (cancelled) {
          ctx.close().catch(() => {});
          return;
        }
        audioCtxRef.current = ctx;

        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        mediaStreamRef.current = stream;
        const source = ctx.createMediaStreamSource(sourceStreamOrFallback(stream));

        let usedWorklet = false;
        if (ctx.audioWorklet && typeof Blob !== 'undefined' && typeof URL !== 'undefined') {
          try {
            const blob = new Blob([WORKLET_CODE], { type: 'application/javascript' });
            const workletUrl = URL.createObjectURL(blob);
            try {
              await ctx.audioWorklet.addModule(workletUrl);
            } finally {
              URL.revokeObjectURL(workletUrl);
            }
            if (!cancelled) {
              const workletNode = new AudioWorkletNode(ctx, 'dataspeak-pcm-capture');
              workletNode.port.onmessage = (ev) => {
                if (ev.data instanceof Float32Array) {
                  handleSamples(ev.data, ctx.sampleRate);
                }
              };
              source.connect(workletNode);
              workletNode.connect(ctx.destination);
              workletNodeRef.current = workletNode;
              usedWorklet = true;
            }
          } catch {
            usedWorklet = false;
          }
        }

        if (!usedWorklet && !cancelled) {
          const processor = ctx.createScriptProcessor(2048, 1, 1);
          processorRef.current = processor;
          processor.onaudioprocess = (ev) => {
            handleSamples(ev.inputBuffer.getChannelData(0), ctx.sampleRate);
          };
          source.connect(processor);
          processor.connect(ctx.destination);
        }
      } catch {
        if (cancelled) return;
        setStatus('mic_error');
        setErrorText('Microphone permission denied or unavailable.');
        cleanupMedia();
        try {
          if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
            ws.close(1000, 'Microphone unavailable');
          }
        } catch {
          // ignore
        }
      }
    };

    startAudioCapture();

    ws.onopen = () => {
      if (cancelled || statusRef.current === 'mic_error') return;
    };

    ws.onmessage = (ev) => {
      if (cancelled) return;
      if (typeof ev.data === 'string') {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'session_status') {
            if (msg.status === 'connecting' && statusRef.current !== 'mic_error') {
              setStatus('connecting');
            }
          } else if (msg.type === 'session_ready') {
            if (msg.sample_rate) {
              sampleRateRef.current = Number(msg.sample_rate) || 24000;
            }
            if (statusRef.current !== 'mic_error') {
              setStatus('connected');
            }
          } else if (msg.type === 'agent_state') {
            if (msg.state === 'searching' || msg.state === 'thinking' || msg.state === 'idle') {
              setAgentState(msg.state);
            }
          } else if (msg.type === 'clear_audio') {
            stopPlayback();
            setStreamingCaption('');
          } else if (msg.type === 'transcript_delta' && msg.text && msg.role !== 'user') {
            setAgentState('idle');
            setStreamingCaption((prev) => prev + String(msg.text));
          } else if (msg.type === 'transcript_final' && msg.text) {
            if ((msg.role || 'assistant') !== 'user') {
              setStreamingCaption('');
              setAgentState('idle');
            }
            setCaptions((prev) => [
              ...prev.slice(-12),
              { id: `c-${Date.now()}-${Math.random()}`, role: msg.role || 'assistant', text: msg.text },
            ]);
          } else if (msg.type === 'turn_complete') {
            setStreamingCaption('');
            setAgentState('idle');
          } else if (msg.type === 'escalation_started' && msg.escalation_id) {
            const escId = Number(msg.escalation_id);
            setEscalationId(escId);
            onEscalationChange?.(escId);
            setStatus('escalated');
            setStreamingCaption('');
            setAgentState('idle');
            cleanupMedia();
          } else if (msg.type === 'error') {
            setErrorText(msg.message || 'Voice service error');
            setAgentState('idle');
            if (msg.code === 'provider_unavailable') {
              setStatus('error');
            }
          }
        } catch {
          // ignore malformed JSON
        }
      } else if (ev.data instanceof ArrayBuffer) {
        playPcm16(ev.data);
      }
    };

    ws.onerror = () => {
      if (!cancelled && statusRef.current !== 'mic_error') {
        setStatus('error');
        setErrorText('Unable to connect to voice support.');
      }
    };

    ws.onclose = (ev) => {
      cleanupMedia();
      if (cancelled) return;
      if (statusRef.current === 'mic_error' || statusRef.current === 'escalated') return;
      if (!intentionalHangupRef.current && (ev.reason || (ev.code && ev.code !== 1000 && ev.code !== 1005))) {
        setErrorText((prev) => prev || ev.reason || `Call disconnected (code ${ev.code}).`);
      }
      setStatus((prev) => (prev === 'escalated' || prev === 'mic_error' ? prev : 'ended'));
    };

    return () => {
      cancelled = true;
      try {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'stop' }));
        }
        ws.close();
      } catch {
        // ignore
      }
      cleanupMedia();
    };
  }, [apiBase, sessionToken, initialEscalationId, retryCounter]);

  // DB-backed short-poll (~2s) during human takeover
  useEffect(() => {
    if (!escalationId) return;
    let active = true;
    const base = apiBase.replace(/\/$/, '');

    const poll = async () => {
      try {
        const res = await fetch(`${base}/api/voice/widget/escalations/${escalationId}/messages`, {
          headers: { Authorization: `Bearer ${sessionToken}` },
        });
        if (res.ok && active) {
          const data = (await res.json()) as EscalationMsg[];
          setTakeoverMsgs(data);
        }
      } catch {
        // ignore transient poll error
      }
    };

    poll();
    const timer = setInterval(poll, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [apiBase, sessionToken, escalationId]);

  const handleHangup = () => {
    intentionalHangupRef.current = true;
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'stop' }));
      wsRef.current.close();
    }
    cleanupMedia();
    if (escalationId) {
      onEscalationChange?.(null);
    }
    onClose();
  };

  const handleRetry = () => {
    setCaptions([]);
    setRetryCounter((c) => c + 1);
  };

  const handleSendTakeoverReply = async () => {
    const content = replyInput.trim();
    if (!content || !escalationId) return;
    setReplyInput('');
    const base = apiBase.replace(/\/$/, '');
    const res = await fetch(`${base}/api/voice/widget/escalations/${escalationId}/messages`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${sessionToken}`,
      },
      body: JSON.stringify({ content }),
    });
    if (res.ok) {
      const created = (await res.json()) as EscalationMsg;
      setTakeoverMsgs((prev) => [...prev, created]);
    }
  };

  const formattedDuration = `${String(Math.floor(elapsedSec / 60)).padStart(2, '0')}:${String(elapsedSec % 60).padStart(2, '0')}`;
  const activityLabel = getVoiceActivityLabel({ status, isMuted, isAgentSpeaking, agentState });

  const badgeBg =
    status === 'mic_error' || status === 'error'
      ? 'rgba(239,68,68,0.2)'
      : isAgentSpeaking
        ? 'rgba(59,130,246,0.2)'
        : agentState !== 'idle'
          ? 'rgba(139,92,246,0.22)'
          : isMuted
            ? 'rgba(245,158,11,0.18)'
            : status === 'connected'
              ? 'rgba(16,185,129,0.18)'
              : 'rgba(148,163,184,0.16)';

  const badgeColor =
    status === 'mic_error' || status === 'error'
      ? '#fca5a5'
      : isAgentSpeaking
        ? '#93c5fd'
        : agentState !== 'idle'
          ? '#c4b5fd'
          : isMuted
            ? '#fcd34d'
            : status === 'connected'
              ? '#6ee7b7'
              : '#cbd5e1';

  return h(
    'div',
    {
      class: 'dataspeak-voice-modal',
      style:
        'position:absolute;inset:0;z-index:20;background:#0f172a;color:#f8fafc;display:flex;flex-direction:column;padding:16px;border-radius:inherit;',
    },
    [
      h('div', { style: 'display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;' }, [
        h('div', { style: 'font-weight:600;font-size:14px;' }, status === 'escalated' ? 'Human Support Takeover' : 'AI Voice Support'),
        h(
          'button',
          {
            onClick: handleHangup,
            style: 'background:#ef4444;color:#fff;border:none;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;',
            'aria-label': 'Hang up call',
          },
          escalationId ? 'End Chat' : status === 'mic_error' || status === 'ended' || status === 'error' ? 'Close' : 'Hang Up'
        ),
      ]),
      errorText &&
        h(
          'div',
          { style: 'background:rgba(239,68,68,0.2);border:1px solid rgba(239,68,68,0.5);padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:8px;' },
          errorText
        ),
      status !== 'escalated'
        ? h('div', { style: 'flex:1;display:flex;flex-direction:column;gap:8px;overflow-y:auto;' }, [
            h('div', { style: 'display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#94a3b8;padding-bottom:6px;border-bottom:1px solid rgba(148,163,184,0.16);' }, [
              h('div', { style: 'display:flex;align-items:center;gap:8px;' }, [
                h(
                  'span',
                  {
                    'data-testid': 'voice-activity-badge',
                    style: `display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border-radius:9999px;font-size:11px;font-weight:500;background:${badgeBg};color:${badgeColor};`,
                  },
                  activityLabel
                ),
                status === 'connected' &&
                  !isMuted &&
                  h('div', {
                    title: 'Microphone level',
                    style: 'width:36px;height:6px;background:rgba(148,163,184,0.2);border-radius:9999px;overflow:hidden;',
                  }, [
                    h('div', {
                      style: `height:100%;width:${Math.round(micLevel * 100)}%;background:#34d399;transition:width 60ms linear;`,
                    }),
                  ]),
              ]),
              h('span', { style: 'font-variant-numeric:tabular-nums;' }, formattedDuration),
            ]),
            status === 'connecting' &&
              captions.length === 0 &&
              h(
                'div',
                { style: 'font-size:12px;color:#94a3b8;padding:12px 4px;' },
                'Connecting to voice agent...'
              ),
            ...captions.map((c) =>
              h(
                'div',
                {
                  key: c.id,
                  style: `padding:8px 10px;border-radius:8px;font-size:12px;background:${
                    c.role === 'user' ? 'rgba(59,130,246,0.25)' : 'rgba(255,255,255,0.08)'
                  };`,
                },
                `${c.role === 'user' ? 'You: ' : 'Agent: '}${c.text}`
              )
            ),
            streamingCaption &&
              h(
                'div',
                {
                  key: 'streaming-agent',
                  style: 'padding:8px 10px;border-radius:8px;font-size:12px;background:rgba(255,255,255,0.12);border:1px solid rgba(148,163,184,0.25);',
                },
                `Agent: ${streamingCaption}`
              ),
          ])
        : h('div', { style: 'flex:1;display:flex;flex-direction:column;gap:8px;overflow:hidden;' }, [
            h(
              'div',
              { style: 'background:rgba(16,185,129,0.2);border:1px solid rgba(16,185,129,0.4);padding:8px;border-radius:6px;font-size:12px;' },
              'Connected to human support inbox. Replies appear automatically.'
            ),
            h(
              'div',
              { style: 'flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:6px;' },
              takeoverMsgs.map((m) =>
                h(
                  'div',
                  {
                    key: m.id,
                    style: `padding:8px;border-radius:8px;font-size:12px;background:${
                      m.sender_role === 'visitor' ? 'rgba(59,130,246,0.25)' : 'rgba(255,255,255,0.1)'
                    };`,
                  },
                  `${m.sender_role === 'visitor' ? 'You' : m.sender_role === 'agent' ? 'Support' : 'System'}: ${m.content_masked}`
                )
              )
            ),
            h('div', { style: 'display:flex;gap:6px;' }, [
              h('input', {
                type: 'text',
                value: replyInput,
                onInput: (e: Event) => setReplyInput((e.target as HTMLInputElement).value),
                placeholder: 'Message support...',
                style: 'flex:1;padding:6px 8px;border-radius:6px;border:1px solid #334155;background:#0f172a;color:#fff;font-size:12px;',
              }),
              h(
                'button',
                {
                  onClick: handleSendTakeoverReply,
                  style: 'background:var(--ds-primary,#3b82f6);color:#fff;border:none;border-radius:6px;padding:6px 12px;font-size:12px;cursor:pointer;',
                },
                'Send'
              ),
            ]),
          ]),
      status !== 'escalated' &&
        h('div', { style: 'display:flex;justify-content:center;gap:10px;margin-top:12px;flex-wrap:wrap;' }, [
          (status === 'connecting' || status === 'connected') &&
            h(
              'button',
              {
                onClick: () => setIsMuted((m) => !m),
                style: 'background:#334155;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;',
              },
              isMuted ? 'Unmute Mic' : 'Mute Mic'
            ),
          (status === 'mic_error' || status === 'ended' || status === 'error') &&
            h(
              'button',
              {
                onClick: handleRetry,
                style: 'background:var(--ds-primary,#2563eb);color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;',
              },
              status === 'mic_error' ? 'Retry Microphone' : 'Retry Call'
            ),
          (status === 'mic_error' || status === 'ended' || status === 'error') &&
            h(
              'button',
              {
                onClick: handleHangup,
                style: 'background:#334155;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;',
              },
              'Switch to Text Chat'
            ),
        ]),
    ]
  );
}

function sourceStreamOrFallback(stream: MediaStream): MediaStream {
  return stream;
}
