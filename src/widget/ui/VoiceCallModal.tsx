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
  const captionsRef = useRef<HTMLDivElement | null>(null);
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

  // Keep the newest caption in view.
  useEffect(() => {
    const el = captionsRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [captions, streamingCaption, takeoverMsgs]);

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

  // The call screen follows the widget's look: every color, font and radius comes from the
  // widget's CSS variables (see voiceCallCss in styles.ts), so it matches each brand.
  const badgeState =
    status === 'mic_error' || status === 'error'
      ? 'error'
      : isAgentSpeaking
        ? 'speaking'
        : agentState !== 'idle'
          ? 'thinking'
          : isMuted
            ? 'muted'
            : status === 'connected'
              ? 'listening'
              : 'idle';
  const isLive = status === 'connecting' || status === 'connected';
  const isOver = status === 'mic_error' || status === 'ended' || status === 'error';
  // The ring around the orb grows with the caller's voice while the mic is live.
  const ringScale = status === 'connected' && !isMuted ? 1 + Math.min(micLevel, 1) * 0.35 : 1;

  const icon = (d: string) =>
    h(
      'svg',
      { viewBox: '0 0 24 24', width: 20, height: 20, fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' },
      h('path', { d })
    );
  const MIC = 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3';
  const MIC_OFF = 'M2 2l20 20M9 9v3a3 3 0 0 0 5.1 2.1M15 9.3V5a3 3 0 0 0-5.9-.7M17 16.9A7 7 0 0 1 5 12v-2m14 0v2c0 .8-.1 1.5-.4 2.2M12 19v3';
  const HANG_UP =
    'M10.7 13.3a16 16 0 0 0 3.4 2.6l1.3-1.3a2 2 0 0 1 2.1-.4c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2v3a2 2 0 0 1-2.2 2A19.8 19.8 0 0 1 3 5.2 2 2 0 0 1 5 3h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.4 2.1L8.9 10.7M22 2 2 22';

  return h(
    'div',
    { class: 'dataspeak-voice-modal', 'data-state': badgeState },
    [
      h('div', { class: 'dataspeak-header dataspeak-voice-head' }, [
        h('div', { class: 'dataspeak-voice-title' }, status === 'escalated' ? 'Human support' : 'Voice support'),
        h('span', { class: 'dataspeak-voice-timer' }, formattedDuration),
      ]),
      errorText && h('div', { class: 'dataspeak-voice-error', role: 'alert' }, errorText),
      status !== 'escalated'
        ? h('div', { class: 'dataspeak-voice-body' }, [
            h('div', { class: 'dataspeak-voice-stage' }, [
              h('div', { class: 'dataspeak-voice-orb-wrap' }, [
                h('div', { class: 'dataspeak-voice-ring', style: `transform:scale(${ringScale.toFixed(3)});` }),
                h('div', { class: 'dataspeak-voice-orb' }, icon(isMuted ? MIC_OFF : MIC)),
              ]),
              h(
                'span',
                { class: 'dataspeak-voice-badge', 'data-testid': 'voice-activity-badge', 'aria-live': 'polite' },
                activityLabel
              ),
            ]),
            h('div', { class: 'dataspeak-voice-captions', ref: captionsRef }, [
              status === 'connecting' &&
                captions.length === 0 &&
                h('div', { class: 'dataspeak-voice-hint' }, 'Connecting to the voice assistant…'),
              ...captions.map((c) =>
                h('div', { key: c.id, class: `dataspeak-voice-line ${c.role === 'user' ? 'user' : 'agent'}` }, [
                  h('span', { class: 'dataspeak-sr' }, c.role === 'user' ? 'You: ' : 'Assistant: '),
                  c.text,
                ])
              ),
              streamingCaption &&
                h('div', { key: 'streaming-agent', class: 'dataspeak-voice-line agent streaming' }, [
                  h('span', { class: 'dataspeak-sr' }, 'Assistant: '),
                  streamingCaption,
                ]),
            ]),
          ])
        : h('div', { class: 'dataspeak-voice-body' }, [
            h('div', { class: 'dataspeak-voice-note' }, 'Connected to a support specialist. Replies appear here automatically.'),
            h(
              'div',
              { class: 'dataspeak-voice-captions', ref: captionsRef },
              takeoverMsgs.map((m) =>
                h(
                  'div',
                  { key: m.id, class: `dataspeak-voice-line ${m.sender_role === 'visitor' ? 'user' : 'agent'}` },
                  [
                    m.sender_role !== 'visitor' &&
                      h('span', { class: 'dataspeak-voice-sender' }, m.sender_role === 'agent' ? 'Support' : 'System'),
                    m.content_masked,
                  ]
                )
              )
            ),
            h('div', { class: 'dataspeak-voice-reply' }, [
              h('input', {
                type: 'text',
                class: 'dataspeak-voice-input',
                value: replyInput,
                onInput: (e: Event) => setReplyInput((e.target as HTMLInputElement).value),
                onKeyDown: (e: KeyboardEvent) => {
                  if (e.key === 'Enter') handleSendTakeoverReply();
                },
                placeholder: 'Message support…',
                'aria-label': 'Message support',
              }),
              h('button', { class: 'dataspeak-voice-btn primary', onClick: handleSendTakeoverReply }, 'Send'),
            ]),
          ]),
      h('div', { class: 'dataspeak-voice-actions' }, [
        isLive &&
          h(
            'button',
            {
              class: `dataspeak-voice-round ${isMuted ? 'active' : ''}`,
              onClick: () => setIsMuted((m) => !m),
              'aria-pressed': isMuted ? 'true' : 'false',
              'aria-label': isMuted ? 'Unmute microphone' : 'Mute microphone',
              title: isMuted ? 'Unmute' : 'Mute',
            },
            icon(isMuted ? MIC_OFF : MIC)
          ),
        isOver &&
          h(
            'button',
            { class: 'dataspeak-voice-btn primary', onClick: handleRetry },
            status === 'mic_error' ? 'Retry microphone' : 'Call again'
          ),
        isOver
          ? h('button', { class: 'dataspeak-voice-btn', onClick: handleHangup, 'aria-label': 'Hang up call' }, 'Back to chat')
          : h(
              'button',
              {
                class: 'dataspeak-voice-round hangup',
                onClick: handleHangup,
                'aria-label': 'Hang up call',
                title: escalationId ? 'End chat' : 'Hang up',
              },
              icon(HANG_UP)
            ),
      ]),
    ]
  );
}

function sourceStreamOrFallback(stream: MediaStream): MediaStream {
  return stream;
}
