import { h, ComponentChild } from 'preact';
import { useState, useEffect, useRef } from 'preact/hooks';
import {
  WidgetConfig,
  SessionData,
  SourceCitation,
  getStoredSession,
  createWidgetSession,
  ensureActiveWidgetSession,
  isSessionNearingExpiry,
  clearStoredSession,
  streamWidgetChat,
} from '../api';
import { SafeMarkdown } from '../markdown';
import { VoiceCallModal } from './VoiceCallModal';
import { Teaser } from './Teaser';
import { defaultAppearance, resolveImageUrl, type LauncherIcon } from '../appearance';
import { canShowTeaser, markTeaserShown } from '../teaser';
import { playChime } from '../chime';

const LAUNCHER_ICON_PATHS: Record<Exclude<LauncherIcon, 'logo'>, string[]> = {
  chat: [
    'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z',
  ],
  sparkle: [
    'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z',
    'M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z',
  ],
  help: [
    'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z',
    'M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3',
    'M12 17h.01',
  ],
  headset: [
    'M3 18v-6a9 9 0 0 1 18 0v6',
    'M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z',
  ],
};

function launcherSvg(icon: Exclude<LauncherIcon, 'logo'>): ComponentChild {
  return h(
    'svg',
    { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' },
    LAUNCHER_ICON_PATHS[icon].map((d) => h('path', { d }))
  );
}

export interface MessageItem {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  sources?: SourceCitation[];
  isStreaming?: boolean;
}

/** One chip per document (name, case-insensitive) and page, keeping the first occurrence. */
export function dedupeCitations(sources: SourceCitation[] | undefined | null): SourceCitation[] {
  const seen = new Set<string>();
  const unique: SourceCitation[] = [];
  for (const src of sources || []) {
    if (!src) continue;
    const key = `${(src.document_name || '').trim().toLowerCase()}::${src.page_number ?? ''}`;
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(src);
  }
  return unique;
}

interface WidgetAppProps {
  initialConfig: WidgetConfig;
  /** The saved server config has arrived (the teaser waits for the saved behavior). */
  configReady?: boolean;
  /** Page rules hide the widget on this page. */
  hiddenOnPage?: boolean;
  /** Rendering inside the dashboard preview frame. */
  preview?: boolean;
  /** Dashboard preview: bump to show the teaser now. */
  teaserPreviewNonce?: number;
}

export function WidgetApp({
  initialConfig,
  configReady = false,
  hiddenOnPage = false,
  preview = false,
  teaserPreviewNonce = 0,
}: WidgetAppProps): ComponentChild {
  const [isOpen, setIsOpen] = useState(false);
  const [teaserVisible, setTeaserVisible] = useState(false);
  // Image URLs that failed to load (a moved logo, a site that blocks hotlinking): fall back to initials / icon.
  const [brokenImages, setBrokenImages] = useState<string[]>([]);
  const [config, setConfig] = useState<WidgetConfig>(initialConfig);
  const [session, setSession] = useState<SessionData | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [inputValue, setInputValue] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [retryCountdown, setRetryCountdown] = useState<number | null>(null);
  const [lastFailedQuery, setLastFailedQuery] = useState<string | null>(null);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [voiceGreeting, setVoiceGreeting] = useState<string | null>(null);
  const [voiceModalOpen, setVoiceModalOpen] = useState(false);
  const [activeEscalationId, setActiveEscalationId] = useState<number | null>(() => {
    try {
      const saved = sessionStorage.getItem(`ds_voice_esc_${initialConfig.publicKey}`);
      return saved ? Number(saved) : null;
    } catch {
      return null;
    }
  });

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const launcherRef = useRef<HTMLButtonElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Cleanup active stream on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  // Initialize session & greeting
  useEffect(() => {
    let stored = getStoredSession(config.publicKey);
    if (stored) {
      setSession(stored);
    }

    // Add greeting message
    const greetingText = config.greetingMessage || 'Hello! How can I help you today?';
    setMessages([
      {
        id: 'msg-greeting',
        role: 'assistant',
        text: greetingText,
      },
    ]);
  }, [config.publicKey]);

  // Saved server branding arrives after the first render: adopt it, and refresh
  // the greeting while the visitor has not started a conversation yet.
  useEffect(() => {
    setConfig(initialConfig);
    setMessages((prev) =>
      prev.length === 1 && prev[0].id === 'msg-greeting'
        ? [{ ...prev[0], text: initialConfig.greetingMessage || 'Hello! How can I help you today?' }]
        : prev
    );
  }, [initialConfig]);

  // Proactively renew session every 5 minutes if nearing 60-min expiry (at 50 min mark)
  useEffect(() => {
    const checkRenewal = async () => {
      if (session && isSessionNearingExpiry(session)) {
        try {
          const renewed = await ensureActiveWidgetSession(
            config.apiBase,
            config.publicKey,
            session
          );
          setSession(renewed);
        } catch {
          // Gracefully try again on next check
        }
      }
    };
    const interval = setInterval(checkRenewal, 5 * 60 * 1000);
    return () => clearInterval(interval);
  }, [config.apiBase, config.publicKey, session]);

  // Auto-scroll when messages change or stream updates. Scroll only the
  // message list: scrollIntoView would also scroll the host page (and any
  // scrollable ancestor) when the widget mounts.
  useEffect(() => {
    const list = messagesEndRef.current?.parentElement;
    if (!list) return;
    if (typeof list.scrollTo === 'function') {
      list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' });
    } else {
      list.scrollTop = list.scrollHeight;
    }
  }, [messages, isStreaming]);

  const handleEscalationChange = (escId: number | null) => {
    setActiveEscalationId(escId);
    try {
      const k = `ds_voice_esc_${config.publicKey}`;
      if (escId) {
        sessionStorage.setItem(k, String(escId));
      } else {
        sessionStorage.removeItem(k);
      }
    } catch {
      // ignore storage errors
    }
  };

  const voiceProbeKeyRef = useRef<string | null>(null);
  const sessionRef = useRef<SessionData | null>(session);
  sessionRef.current = session;

  useEffect(() => {
    const probeKey = `${config.apiBase}|${config.publicKey}`;
    // Pre-fetch on mount so "Call Support" is visible immediately on open; retry on open only if session failed earlier.
    if (voiceProbeKeyRef.current === probeKey && (!isOpen || sessionRef.current !== null)) {
      return;
    }
    voiceProbeKeyRef.current = probeKey;
    let active = true;
    (async () => {
      try {
        const currentSession = await ensureActiveWidgetSession(config.apiBase, config.publicKey, sessionRef.current);
        if (!active) return;
        setSession(currentSession);
        const res = await fetch(`${config.apiBase.replace(/\/$/, '')}/api/voice/widget/config`, {
          headers: { Authorization: `Bearer ${currentSession.sessionToken}` },
        });
        if (res.ok && active) {
          const data = await res.json();
          setVoiceEnabled(Boolean(data.voice_enabled && data.web_voice_enabled));
          setVoiceGreeting(data.greeting_text || null);
        }
      } catch {
        // voice remains disabled if config probe fails
      }
    })();
    return () => {
      active = false;
    };
  }, [isOpen, config.apiBase, config.publicKey]);

  const wasOpenRef = useRef(false);
  const everOpenedRef = useRef(false);
  const isOpenRef = useRef(false);
  isOpenRef.current = isOpen;
  if (isOpen) everOpenedRef.current = true;

  const behavior = (config.appearance ?? defaultAppearance(config.themeColor)).behavior;
  const soundRef = useRef(behavior.sound);
  soundRef.current = behavior.sound;
  const teaser = behavior.teaser;

  // Proactive greeting: after the delay, once per the chosen frequency, only while the
  // chat has never been opened. In the dashboard preview it shows only on request.
  useEffect(() => {
    if (preview || !configReady || hiddenOnPage || !teaser.enabled || isOpen || everOpenedRef.current) return;
    if (!canShowTeaser(config.publicKey, teaser.frequency)) return;
    const timer = window.setTimeout(() => {
      if (isOpenRef.current || everOpenedRef.current) return;
      markTeaserShown(config.publicKey, teaser.frequency);
      setTeaserVisible(true);
      if (soundRef.current) playChime();
    }, teaser.delay_seconds * 1000);
    return () => window.clearTimeout(timer);
  }, [preview, configReady, hiddenOnPage, teaser.enabled, teaser.delay_seconds, teaser.frequency, config.publicKey, isOpen]);

  useEffect(() => {
    if (teaserPreviewNonce > 0) {
      setIsOpen(false);
      setTeaserVisible(true);
    }
  }, [teaserPreviewNonce]);

  useEffect(() => {
    if (isOpen) setTeaserVisible(false);
  }, [isOpen]);

  // Page rules hide the widget: close everything so nothing lingers on a hidden page.
  useEffect(() => {
    if (hiddenOnPage) {
      setIsOpen(false);
      setTeaserVisible(false);
    }
  }, [hiddenOnPage]);

  // Focus input when opened; return focus to launcher only when closing
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 150);
    } else if (wasOpenRef.current) {
      // Return focus to the launcher only if focus is still inside the widget; when the
      // visitor closed it by clicking elsewhere on the page, leave their focus there.
      const root = launcherRef.current?.getRootNode() as ShadowRoot | Document | undefined;
      if (document.hasFocus() && root && 'activeElement' in root && root.activeElement) {
        launcherRef.current?.focus();
      }
    }
    wasOpenRef.current = isOpen;
  }, [isOpen]);

  // Close on Escape key
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) {
        setIsOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen]);

  // Retry countdown timer
  useEffect(() => {
    if (retryCountdown === null || retryCountdown <= 0) return;
    const timer = setTimeout(() => {
      setRetryCountdown((prev) => (prev && prev > 1 ? prev - 1 : null));
    }, 1000);
    return () => clearTimeout(timer);
  }, [retryCountdown]);

  const handleToggle = () => {
    setIsOpen(!isOpen);
    setErrorMessage(null);
  };

  const handleStopStreaming = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
    setMessages((prev) =>
      prev.map((m, idx) =>
        idx === prev.length - 1 && m.role === 'assistant'
          ? {
              ...m,
              isStreaming: false,
              text: m.text ? m.text + '\n\n*(Generation stopped)*' : '*(Generation cancelled)*',
            }
          : m
      )
    );
  };

  const handleNewChat = async () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
    clearStoredSession(config.publicKey);
    setSession(null);
    setMessages([
      {
        id: `msg-greeting-${Date.now()}`,
        role: 'assistant',
        text: config.greetingMessage || 'Hello! How can I help you today?',
      },
    ]);
    setErrorMessage(null);
  };

  const handleSendMessage = async (override?: unknown) => {
    const query = (typeof override === 'string' ? override : inputValue).trim();
    if (!query || isStreaming || retryCountdown !== null) return;

    setInputValue('');
    setErrorMessage(null);
    setLastFailedQuery(query);

    // 1. Add user message
    const userMsgId = `user-${Date.now()}`;
    const assistantMsgId = `asst-${Date.now()}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', text: query },
      { id: assistantMsgId, role: 'assistant', text: '', isStreaming: true },
    ]);
    setIsStreaming(true);

    const abortCtrl = new AbortController();
    abortControllerRef.current = abortCtrl;

    try {
      // 2. Ensure valid session token (proactively renews at 50 min mark before 60 min expiry)
      const currentSession = await ensureActiveWidgetSession(
        config.apiBase,
        config.publicKey,
        session
      );
      setSession(currentSession);

      // 3. Stream assistant response
      await streamWidgetChat(
        config.apiBase,
        currentSession.sessionToken,
        query,
        currentSession.conversationId,
        (chunk) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId ? { ...m, text: m.text + chunk } : m
            )
          );
        },
        (meta) => {
          abortControllerRef.current = null;
          setIsStreaming(false);
          setLastFailedQuery(null);
          // An answer finished while the visitor looked away: a soft chime, if enabled.
          if (soundRef.current && (!isOpenRef.current || document.hidden)) playChime();
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? {
                    ...m,
                    text: typeof meta.replacedAnswer === 'string' ? meta.replacedAnswer : m.text,
                    isStreaming: false,
                    sources: meta.sources,
                  }
                : m
            )
          );
        },
        (errMsg, retrySec) => {
          abortControllerRef.current = null;
          setIsStreaming(false);
          setErrorMessage(errMsg);
          if (retrySec) {
            setRetryCountdown(retrySec);
          }
          // Remove empty assistant placeholder if failed before stream started, or clear isStreaming if partial
          setMessages((prev) =>
            prev
              .filter((m) => !(m.id === assistantMsgId && !m.text))
              .map((m) => (m.id === assistantMsgId ? { ...m, isStreaming: false } : m))
          );
        },
        abortCtrl.signal
      );
    } catch (err: any) {
      abortControllerRef.current = null;
      setIsStreaming(false);
      if (err.name !== 'AbortError' && !abortCtrl.signal.aborted) {
        setErrorMessage(err.message || 'Unable to establish secure connection');
      }
      setMessages((prev) =>
        prev
          .filter((m) => !(m.id === assistantMsgId && !m.text))
          .map((m) => (m.id === assistantMsgId ? { ...m, isStreaming: false } : m))
      );
    }
  };

  const handleKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const look = config.appearance ?? defaultAppearance(config.themeColor);
  const usableImage = (url: string | null) => (url && !brokenImages.includes(url) ? url : null);
  const markBroken = (url: string) => () => setBrokenImages((prev) => (prev.includes(url) ? prev : [...prev, url]));
  const logoUrl = usableImage(resolveImageUrl(look.branding.logo_url, config.apiBase));
  const avatarUrl =
    look.branding.avatar.kind === 'image'
      ? usableImage(resolveImageUrl(look.branding.avatar.url, config.apiBase))
      : look.branding.avatar.kind === 'logo'
        ? logoUrl
        : null;
  const launcherIcon = look.shape.launcher_icon;
  const showStarters =
    look.branding.starter_questions.length > 0 && !messages.some((m) => m.role === 'user') && !isStreaming;

  const openFromTeaser = () => {
    setTeaserVisible(false);
    setIsOpen(true);
    setErrorMessage(null);
  };

  return (
    h('div', { class: `dataspeak-container${hiddenOnPage ? ' dataspeak-hidden' : ''}` }, [
      teaserVisible && !isOpen && !hiddenOnPage
        ? h(Teaser, {
            text: teaser.text || config.greetingMessage || 'Hello! How can I help you today?',
            onOpen: openFromTeaser,
            onDismiss: () => setTeaserVisible(false),
          })
        : null,
      // Launcher Button
      h(
        'button',
        {
          ref: launcherRef,
          class: 'dataspeak-launcher',
          onClick: handleToggle,
          'aria-label': isOpen ? 'Close chat assistant' : 'Open chat assistant',
          'aria-expanded': isOpen,
        },
        isOpen
          ? // Close (X) Icon
            h(
              'svg',
              { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2' },
              h('path', { d: 'M18 6L6 18M6 6l12 12' })
            )
          : [
              launcherIcon === 'logo' && logoUrl
                ? h('img', { class: 'dataspeak-launcher-logo', src: logoUrl, alt: '', onError: markBroken(logoUrl) })
                : launcherSvg(launcherIcon === 'logo' ? 'chat' : launcherIcon),
              look.shape.launcher_shape === 'pill' && look.shape.launcher_label
                ? h('span', { class: 'dataspeak-launcher-label' }, look.shape.launcher_label)
                : null,
            ]
      ),

      // Chat Window Panel
      h(
        'div',
        {
          class: `dataspeak-panel ${isOpen ? 'open' : ''}`,
          role: 'dialog',
          'aria-modal': 'true',
          'aria-label': config.widgetTitle || 'AI Assistant',
          'aria-hidden': !isOpen ? 'true' : 'false',
        },
        [
          // Header
          voiceModalOpen &&
            session &&
            h(VoiceCallModal, {
              apiBase: config.apiBase,
              sessionToken: session.sessionToken,
              greetingText: voiceGreeting,
              initialEscalationId: activeEscalationId,
              onEscalationChange: handleEscalationChange,
              onClose: () => setVoiceModalOpen(false),
            }),
          h('div', { class: 'dataspeak-header' }, [
            h('div', { class: 'dataspeak-header-left' }, [
              h(
                'div',
                { class: 'dataspeak-avatar', 'aria-hidden': 'true' },
                avatarUrl
                  ? h('img', {
                      src: avatarUrl,
                      alt: '',
                      onError: markBroken(avatarUrl),
                      class: look.branding.avatar.kind === 'logo' ? 'contain' : undefined,
                    })
                  : look.branding.avatar.initials || 'AI'
              ),
              h('div', null, [
                h('div', { class: 'dataspeak-header-title' }, config.widgetTitle || 'AI Assistant'),
                look.branding.subtitle
                  ? h('div', { class: 'dataspeak-header-status' }, [
                      h('span', { class: 'dataspeak-status-dot' }),
                      look.branding.subtitle,
                    ])
                  : null,
              ]),
            ]),
            h('div', { class: 'dataspeak-header-actions' }, [
              (voiceEnabled || activeEscalationId) &&
                h(
                  'button',
                  {
                    class: 'dataspeak-icon-btn',
                    onClick: () => setVoiceModalOpen(true),
                    title: 'Call Support',
                    'aria-label': 'Call Support',
                  },
                  h(
                    'svg',
                    { width: '18', height: '18', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2' },
                    h('path', { d: 'M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z' })
                  )
                ),
              // New Chat Button
              h(
                'button',
                {
                  class: 'dataspeak-icon-btn',
                  onClick: handleNewChat,
                  title: 'Start new chat',
                  'aria-label': 'Start new chat',
                },
                h(
                  'svg',
                  { width: '18', height: '18', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2' },
                  h('path', { d: 'M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M3 21v-5h5' })
                )
              ),
              // Close Panel Button
              h(
                'button',
                {
                  class: 'dataspeak-icon-btn',
                  onClick: () => setIsOpen(false),
                  title: 'Close chat',
                  'aria-label': 'Close chat',
                },
                h(
                  'svg',
                  { width: '18', height: '18', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2' },
                  h('path', { d: 'M18 6L6 18M6 6l12 12' })
                )
              ),
            ]),
          ]),

          // Messages View Area
          h(
            'div',
            { class: 'dataspeak-messages', 'aria-live': 'polite' },
            [
              // While the answer has no text yet, the typing indicator stands in for it.
              ...messages
                .filter((m) => !(isStreaming && m.role === 'assistant' && !m.text))
                .map((m) =>
                h(
                  'div',
                  { key: m.id, class: `dataspeak-msg-row ${m.role}` },
                  [
                    h(
                      'div',
                      { class: 'dataspeak-bubble' },
                      m.role === 'assistant'
                        ? h(SafeMarkdown, { content: m.text })
                        : m.text
                    ),
                    // Source citation badges
                    m.sources && m.sources.length > 0
                      ? h(
                          'div',
                          { class: 'dataspeak-sources' },
                          dedupeCitations(m.sources).map((src, i) =>
                            h(
                              'span',
                              {
                                key: `src-${i}`,
                                class: `dataspeak-source-badge ${src.grounding_status === 'unverified' ? 'unverified' : ''}`,
                                title: src.grounding_status === 'unverified' ? 'Evidence unverified' : undefined,
                              },
                              `${src.grounding_status === 'unverified' ? '⚠️' : '📄'} ${src.document_name}${src.page_number ? ` (p. ${src.page_number})` : ''}`
                            )
                          )
                        )
                      : null,
                  ]
                )
              ),

              // Typing indicator
              isStreaming && messages[messages.length - 1]?.text === ''
                ? h(
                    'div',
                    { class: 'dataspeak-typing', 'aria-label': 'Assistant is thinking' },
                    [
                      h('span', { class: 'dataspeak-dot' }),
                      h('span', { class: 'dataspeak-dot' }),
                      h('span', { class: 'dataspeak-dot' }),
                    ]
                  )
                : null,

              showStarters
                ? h(
                    'div',
                    { class: 'dataspeak-starters' },
                    look.branding.starter_questions.map((q) =>
                      h(
                        'button',
                        { type: 'button', class: 'dataspeak-chip', onClick: () => handleSendMessage(q) },
                        q
                      )
                    )
                  )
                : null,
              h('div', { ref: messagesEndRef }),
            ]
          ),

          // Error / Rate Limit Banner
          errorMessage
            ? h('div', { class: 'dataspeak-error-banner' }, [
                h('span', null, errorMessage),
                retryCountdown !== null
                  ? h('span', { class: 'dataspeak-countdown' }, ` (${retryCountdown}s)`)
                  : lastFailedQuery
                  ? h(
                      'button',
                      {
                        class: 'dataspeak-retry-btn',
                        onClick: () => {
                          const q = lastFailedQuery;
                          setErrorMessage(null);
                          if (q) {
                            setInputValue(q);
                            setTimeout(() => {
                              inputRef.current?.focus();
                            }, 50);
                          }
                        },
                        'aria-label': 'Retry previous message',
                      },
                      'Retry'
                    )
                  : null,
              ])
            : null,

          // Input Footer
          h('div', { class: 'dataspeak-footer' }, [
            h('div', { class: 'dataspeak-input-row' }, [
              h('textarea', {
                ref: inputRef,
                class: 'dataspeak-input',
                placeholder:
                  retryCountdown !== null
                    ? `Rate limit active... wait ${retryCountdown}s`
                    : look.branding.input_placeholder || 'Type a message...',
                value: inputValue,
                disabled: retryCountdown !== null,
                rows: 1,
                onInput: (e: any) => setInputValue(e.target.value),
                onKeyDown: handleKeyDown,
              }),
              isStreaming
                ? h(
                    'button',
                    {
                      class: 'dataspeak-stop-btn',
                      onClick: handleStopStreaming,
                      'aria-label': 'Stop generation',
                      title: 'Stop generation',
                    },
                    h(
                      'svg',
                      { width: '14', height: '14', viewBox: '0 0 24 24', fill: 'currentColor' },
                      h('rect', { x: '4', y: '4', width: '16', height: '16', rx: '2' })
                    )
                  )
                : h(
                    'button',
                    {
                      class: 'dataspeak-send-btn',
                      onClick: handleSendMessage,
                      disabled: !inputValue.trim() || retryCountdown !== null,
                      'aria-label': 'Send message',
                    },
                    h(
                      'svg',
                      { width: '16', height: '16', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '2.5' },
                      h('path', { d: 'M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z' })
                    )
                  ),
            ]),
            look.branding.show_branding
              ? h('div', { class: 'dataspeak-branding' }, [
                  'Powered by ',
                  h('a', { href: 'https://www.dataspeak.live/?utm_source=widget&utm_medium=powered_by', target: '_blank', rel: 'noopener noreferrer' }, 'DataSpeakAI'),
                ])
              : null,
          ]),
        ]
      ),
    ])
  );
}
