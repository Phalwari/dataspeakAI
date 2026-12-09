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

export function downsampleTo16kPcm(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  const targetRate = 16000;
  const ratio = inputSampleRate / targetRate;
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

export function computeFloatRms(input: Float32Array): number {
  if (!input.length) return 0;
  let sumSq = 0;
  for (let i = 0; i < input.length; i++) {
    sumSq += input[i] * input[i];
  }
  return Math.sqrt(sumSq / input.length);
}

export function VoiceCallModal({
  apiBase,
  sessionToken,
  greetingText,
  initialEscalationId = null,
  onEscalationChange,
  onClose,
}: VoiceCallModalProps) {
  const [status, setStatus] = useState<'connecting' | 'connected' | 'escalated' | 'ended' | 'error'>(
    initialEscalationId ? 'escalated' : 'connecting'
  );
  const [isMuted, setIsMuted] = useState(false);
  const [captions, setCaptions] = useState<CaptionLine[]>(
    greetingText ? [{ id: 'greet', role: 'assistant', text: greetingText }] : []
  );
  const [errorText, setErrorText] = useState<string | null>(null);
  const [escalationId, setEscalationId] = useState<number | null>(initialEscalationId);
  const [takeoverMsgs, setTakeoverMsgs] = useState<EscalationMsg[]>([]);
  const [replyInput, setReplyInput] = useState('');

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const nextPlayTimeRef = useRef<number>(0);
  const activeSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const isMutedRef = useRef(false);

  useEffect(() => {
    isMutedRef.current = isMuted;
  }, [isMuted]);

  const stopPlayback = () => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // ignore already-stopped sources
      }
    }
    activeSourcesRef.current = [];
    if (audioCtxRef.current) {
      nextPlayTimeRef.current = audioCtxRef.current.currentTime;
    }
  };

  const playPcm16 = (arrayBuffer: ArrayBuffer) => {
    const ctx = audioCtxRef.current;
    if (!ctx || arrayBuffer.byteLength < 2) return;
    const view = new DataView(arrayBuffer);
    const len = Math.floor(arrayBuffer.byteLength / 2);
    const audioBuf = ctx.createBuffer(1, len, 16000);
    const channel = audioBuf.getChannelData(0);
    for (let i = 0; i < len; i++) {
      channel[i] = view.getInt16(i * 2, true) / 32768.0;
    }
    const src = ctx.createBufferSource();
    src.buffer = audioBuf;
    src.connect(ctx.destination);
    const startAt = Math.max(ctx.currentTime, nextPlayTimeRef.current);
    src.start(startAt);
    nextPlayTimeRef.current = startAt + audioBuf.duration;
    activeSourcesRef.current.push(src);
    src.onended = () => {
      activeSourcesRef.current = activeSourcesRef.current.filter((s) => s !== src);
    };
  };

  const cleanupMedia = () => {
    stopPlayback();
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
  };

  // Start WebSocket voice call unless resuming an already-escalated text takeover
  useEffect(() => {
    if (initialEscalationId) return;

    let cancelled = false;
    const base = apiBase.replace(/\/$/, '');
    const wsBase = base.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://');
    const ws = new WebSocket(`${wsBase}/api/voice/web/ws?token=${encodeURIComponent(sessionToken)}`);
    ws.binaryType = 'arraybuffer';
    wsRef.current = ws;

    ws.onopen = async () => {
      if (cancelled) return;
      setStatus('connected');
      try {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const ctx = new AudioCtx();
        audioCtxRef.current = ctx;
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        mediaStreamRef.current = stream;
        const source = ctx.createMediaStreamSource(sourceStreamOrFallback(stream));
        const processor = ctx.createScriptProcessor(2048, 1, 1);
        processorRef.current = processor;

        processor.onaudioprocess = (ev) => {
          if (isMutedRef.current || ws.readyState !== WebSocket.OPEN) return;
          const samples = ev.inputBuffer.getChannelData(0);
          if (activeSourcesRef.current.length > 0 && computeFloatRms(samples) >= 0.03) {
            stopPlayback();
            ws.send(JSON.stringify({ type: 'barge_in' }));
          }
          const pcm = downsampleTo16kPcm(samples, ctx.sampleRate);
          ws.send(pcm);
        };

        source.connect(processor);
        processor.connect(ctx.destination);
      } catch {
        setErrorText('Microphone permission denied or unavailable.');
      }
    };

    ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'clear_audio') {
            stopPlayback();
          } else if (msg.type === 'transcript_final' && msg.text) {
            setCaptions((prev) => [...prev.slice(-12), { id: `c-${Date.now()}-${Math.random()}`, role: msg.role || 'assistant', text: msg.text }]);
          } else if (msg.type === 'escalation_started' && msg.escalation_id) {
            const escId = Number(msg.escalation_id);
            setEscalationId(escId);
            onEscalationChange?.(escId);
            setStatus('escalated');
            cleanupMedia();
          } else if (msg.type === 'error') {
            setErrorText(msg.message || 'Voice service error');
          }
        } catch {
          // ignore malformed JSON
        }
      } else if (ev.data instanceof ArrayBuffer) {
        playPcm16(ev.data);
      }
    };

    ws.onerror = () => {
      if (!cancelled) {
        setStatus('error');
        setErrorText('Unable to connect to voice support.');
      }
    };

    ws.onclose = () => {
      cleanupMedia();
      if (!cancelled) {
        setStatus((prev) => (prev === 'escalated' ? 'escalated' : 'ended'));
      }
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
  }, [apiBase, sessionToken, initialEscalationId]);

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

  return h(
    'div',
    {
      class: 'dataspeak-voice-modal',
      style:
        'position:absolute;inset:0;z-index:20;background:rgba(15,23,42,0.96);color:#f8fafc;display:flex;flex-direction:column;padding:16px;border-radius:inherit;',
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
          escalationId ? 'End Chat' : 'Hang Up'
        ),
      ]),
      errorText &&
        h(
          'div',
          { style: 'background:rgba(239,68,68,0.2);border:1px solid rgba(239,68,68,0.5);padding:8px;border-radius:6px;font-size:12px;margin-bottom:8px;' },
          errorText
        ),
      status !== 'escalated'
        ? h('div', { style: 'flex:1;display:flex;flex-direction:column;gap:8px;overflow-y:auto;' }, [
            h('div', { style: 'font-size:12px;color:#94a3b8;' }, `Status: ${status}`),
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
                  style: 'background:#3b82f6;color:#fff;border:none;border-radius:6px;padding:6px 12px;font-size:12px;cursor:pointer;',
                },
                'Send'
              ),
            ]),
          ]),
      status !== 'escalated' &&
        h('div', { style: 'display:flex;justify-content:center;gap:12px;margin-top:12px;' }, [
          h(
            'button',
            {
              onClick: () => setIsMuted((m) => !m),
              style: 'background:#334155;color:#fff;border:none;border-radius:6px;padding:8px 14px;font-size:12px;cursor:pointer;',
            },
            isMuted ? 'Unmute Mic' : 'Mute Mic'
          ),
        ]),
    ]
  );
}

function sourceStreamOrFallback(stream: MediaStream): MediaStream {
  return stream;
}
