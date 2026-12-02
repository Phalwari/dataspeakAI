import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import {
  motion,
  MotionConfig,
  AnimatePresence,
  useMotionValue,
  useSpring,
  useTransform,
  useReducedMotion,
} from 'motion/react';
import {
  ArrowUpRight,
  Database,
  FileText,
  BarChart3,
  MessageSquareCode,
  ShieldCheck,
  Sparkles,
  Menu,
  X,
  CheckCircle2,
  Lock,
  Zap,
  Globe,
  Pause,
  Play,
  Terminal,
  Layers,
} from 'lucide-react';
import { toast } from 'sonner';
import { API_BASE_URL } from '../config/api';

type StageTab = 'sql' | 'rag' | 'erd' | 'widget';

const STAGE_TABS: { id: StageTab; label: string; icon: React.ReactNode }[] = [
  { id: 'sql', label: 'NL-to-SQL', icon: <Database className="w-4 h-4" /> },
  { id: 'rag', label: 'RAG Documents', icon: <FileText className="w-4 h-4" /> },
  { id: 'erd', label: 'Schema ERD', icon: <Layers className="w-4 h-4" /> },
  { id: 'widget', label: 'Embeddable Widget', icon: <MessageSquareCode className="w-4 h-4" /> },
];

function Hero3DStage({ stopMotion }: { stopMotion: boolean }) {
  const [activeTab, setActiveTab] = useState<StageTab>('sql');
  const stageRef = useRef<HTMLDivElement>(null);

  const mouseX = useMotionValue(0);
  const mouseY = useMotionValue(0);

  const springConfig = { stiffness: 180, damping: 24, mass: 0.6 };
  const rotateX = useSpring(useTransform(mouseY, [-0.5, 0.5], [7, -7]), springConfig);
  const rotateY = useSpring(useTransform(mouseX, [-0.5, 0.5], [-8, 8]), springConfig);

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (stopMotion || !stageRef.current) return;
    const rect = stageRef.current.getBoundingClientRect();
    const x = (e.clientX - rect.left) / rect.width - 0.5;
    const y = (e.clientY - rect.top) / rect.height - 0.5;
    mouseX.set(x);
    mouseY.set(y);
  };

  const handleMouseLeave = () => {
    mouseX.set(0);
    mouseY.set(0);
  };

  return (
    <div
      ref={stageRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className="relative mx-auto mt-12 max-w-5xl"
      style={{ perspective: 1200 }}
    >
      {/* Subtle 3D ambient depth glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -inset-6 rounded-3xl bg-gradient-to-tr from-blue-600/15 via-indigo-500/10 to-cyan-400/15 blur-2xl"
      />

      <motion.div
        style={stopMotion ? undefined : { rotateX, rotateY, transformStyle: 'preserve-3d' }}
        initial={stopMotion ? false : { opacity: 0, y: 24, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
        className="relative rounded-2xl border border-slate-200/90 bg-white shadow-[0_24px_60px_-15px_rgba(15,23,42,0.14)] overflow-hidden"
      >
        {/* Window Chrome */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/80 bg-slate-50/90 px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="h-3 w-3 rounded-full bg-slate-300" />
            <span className="h-3 w-3 rounded-full bg-slate-300" />
            <span className="h-3 w-3 rounded-full bg-slate-300" />
            <span className="ml-3 text-xs font-medium text-slate-500">
              DataSpeakAI Workspace · Synthetic Preview
            </span>
          </div>

          {/* Interactive Stage Tabs */}
          <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-200/60 p-1">
            {STAGE_TABS.map((tab) => {
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`relative flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    isActive
                      ? 'text-slate-950'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {isActive && (
                    <motion.span
                      layoutId="stage-tab-pill"
                      transition={{ type: 'spring', stiffness: 380, damping: 30 }}
                      className="absolute inset-0 rounded-md bg-white shadow-sm"
                    />
                  )}
                  <span className="relative z-10 flex items-center gap-1.5">
                    {tab.icon}
                    {tab.label}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Stage Body */}
        <div className="p-5 sm:p-7 bg-white">
          <AnimatePresence mode="wait">
            {activeTab === 'sql' && (
              <motion.div
                key="sql"
                initial={stopMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={stopMotion ? undefined : { opacity: 0, y: -8 }}
                transition={{ duration: 0.25 }}
                className="grid gap-6 lg:grid-cols-12 items-start text-left"
              >
                <div className="lg:col-span-5 space-y-4">
                  <div className="rounded-xl border border-blue-100 bg-blue-50/60 p-4">
                    <div className="text-xs font-semibold uppercase tracking-wider text-blue-700 mb-1.5">
                      Natural Language Query
                    </div>
                    <p className="text-sm font-medium text-slate-900">
                      “Show Q3 revenue by region for active enterprise accounts, capped at 100 rows.”
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-950 p-4 text-slate-100">
                    <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
                      <span className="flex items-center gap-1.5 font-mono">
                        <Terminal className="w-3.5 h-3.5 text-blue-400" />
                        Verified PostgreSQL
                      </span>
                      <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
                        SELECT-only · 14ms
                      </span>
                    </div>
                    <pre className="overflow-x-auto font-mono text-xs leading-relaxed text-slate-200">
{`SELECT r.region_name,
       SUM(o.amount_usd) AS q3_revenue
FROM orders o
JOIN accounts a ON a.id = o.account_id
JOIN regions r ON r.id = a.region_id
WHERE o.quarter = :quarter
  AND a.tier = :tier
GROUP BY r.region_name
ORDER BY q3_revenue DESC
LIMIT 100;`}
                    </pre>
                  </div>
                </div>

                <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-slate-50/70 p-5">
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        Q3 Revenue by Region
                      </h3>
                      <p className="text-xs text-slate-500">
                        Parameterized execution · Read-only connection
                      </p>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-medium text-slate-700 border border-slate-200">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      4 regions
                    </span>
                  </div>

                  <div className="space-y-3">
                    {[
                      { region: 'North America', amount: '$482,400', pct: 88 },
                      { region: 'EMEA', amount: '$341,900', pct: 64 },
                      { region: 'APAC', amount: '$218,500', pct: 42 },
                      { region: 'LATAM', amount: '$114,200', pct: 24 },
                    ].map((row) => (
                      <div key={row.region} className="space-y-1">
                        <div className="flex justify-between text-xs font-medium">
                          <span className="text-slate-700">{row.region}</span>
                          <span className="tabular-nums text-slate-950">{row.amount}</span>
                        </div>
                        <div className="h-2.5 w-full rounded-full bg-slate-200/80 overflow-hidden">
                          <motion.div
                            initial={stopMotion ? false : { width: 0 }}
                            animate={{ width: `${row.pct}%` }}
                            transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
                            className="h-full rounded-full bg-gradient-to-r from-blue-600 to-indigo-500"
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </motion.div>
            )}

            {activeTab === 'rag' && (
              <motion.div
                key="rag"
                initial={stopMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={stopMotion ? undefined : { opacity: 0, y: -8 }}
                transition={{ duration: 0.25 }}
                className="grid gap-6 lg:grid-cols-12 text-left"
              >
                <div className="lg:col-span-5 space-y-3">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                    <div className="text-xs font-semibold text-slate-500 mb-2">
                      Indexed Knowledge Base (FAISS)
                    </div>
                    <div className="space-y-2">
                      {[
                        { name: 'Q3_Board_Deck.pdf', chunks: '42 chunks · Gemini Vision OCR' },
                        { name: 'Enterprise_SLA_2026.pdf', chunks: '18 chunks · pdfplumber' },
                        { name: 'Security_Whitepaper.pdf', chunks: '29 chunks · all-MiniLM-L6-v2' },
                      ].map((doc) => (
                        <div
                          key={doc.name}
                          className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs"
                        >
                          <span className="font-medium text-slate-900">{doc.name}</span>
                          <span className="text-slate-500">{doc.chunks}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
                <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wider text-blue-700 mb-2">
                    Cited Answer
                  </div>
                  <p className="text-sm leading-relaxed text-slate-700 mb-4">
                    Per <span className="font-semibold text-slate-950">Enterprise_SLA_2026.pdf (p. 4)</span>,
                    dedicated tenant clusters include a 99.95% uptime commitment and automated
                    10-second SQL statement timeouts to prevent runaway analytical queries.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <span className="rounded-md bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 border border-blue-100">
                      Source: Enterprise_SLA_2026.pdf · p.4
                    </span>
                    <span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                      Cosine similarity: 0.91
                    </span>
                  </div>
                </div>
              </motion.div>
            )}

            {activeTab === 'erd' && (
              <motion.div
                key="erd"
                initial={stopMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={stopMotion ? undefined : { opacity: 0, y: -8 }}
                transition={{ duration: 0.25 }}
                className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-left"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Catalog-First Schema Introspection
                    </h3>
                    <p className="text-xs text-slate-500">
                      SQLAlchemy 2.0 bulk reflection across PostgreSQL, MySQL, and SQLite
                    </p>
                  </div>
                  <span className="rounded-md bg-white px-2.5 py-1 text-xs font-medium text-slate-700 border border-slate-200">
                    3 tables · 2 foreign keys
                  </span>
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  {[
                    { table: 'accounts', cols: ['id (PK)', 'tenant_id', 'tier', 'region_id (FK)'] },
                    { table: 'orders', cols: ['id (PK)', 'account_id (FK)', 'amount_usd', 'quarter'] },
                    { table: 'regions', cols: ['id (PK)', 'region_name', 'currency'] },
                  ].map((t) => (
                    <div
                      key={t.table}
                      className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-sm"
                    >
                      <div className="border-b border-slate-100 pb-2 mb-2 text-xs font-bold text-slate-900 font-mono">
                        {t.table}
                      </div>
                      <ul className="space-y-1 text-xs font-mono text-slate-600">
                        {t.cols.map((c) => (
                          <li key={c}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </motion.div>
            )}

            {activeTab === 'widget' && (
              <motion.div
                key="widget"
                initial={stopMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={stopMotion ? undefined : { opacity: 0, y: -8 }}
                transition={{ duration: 0.25 }}
                className="grid gap-6 lg:grid-cols-12 items-center text-left"
              >
                <div className="lg:col-span-6 space-y-3">
                  <h3 className="text-base font-semibold text-slate-900">
                    Embeddable, Origin-Checked AI Assistant
                  </h3>
                  <p className="text-sm text-slate-600 leading-relaxed">
                    Drop a single script tag onto any site with a publishable{' '}
                    <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs font-mono text-slate-900">
                      pk_live_...
                    </code>{' '}
                    key. Sessions are signed with HMAC, rate-limited per IP, and streamed over SSE.
                  </p>
                  <div className="rounded-xl bg-slate-950 p-3.5 font-mono text-xs text-slate-200 overflow-x-auto">
                    {`<script src="https://app.dataspeak.ai/widget.js" data-key="pk_live_..." async></script>`}
                  </div>
                </div>
                <div className="lg:col-span-6 flex justify-center">
                  <div className="w-full max-w-xs rounded-2xl border border-slate-200 bg-white shadow-xl overflow-hidden">
                    <div className="bg-blue-600 px-4 py-3 text-white flex items-center justify-between">
                      <span className="text-sm font-semibold">DataSpeakAI Assistant</span>
                      <span className="h-2 w-2 rounded-full bg-emerald-300" />
                    </div>
                    <div className="p-4 space-y-3 bg-slate-50 text-xs">
                      <div className="rounded-lg bg-white p-2.5 border border-slate-200 text-slate-700">
                        Hi! Ask me anything about our docs or live product data.
                      </div>
                      <div className="ml-auto max-w-[85%] rounded-lg bg-blue-600 p-2.5 text-white">
                        What is our Q3 enterprise SLA uptime?
                      </div>
                      <div className="rounded-lg bg-white p-2.5 border border-slate-200 text-slate-700">
                        99.95% uptime commitment per Enterprise_SLA_2026.pdf.
                      </div>
                    </div>
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </motion.div>
    </div>
  );
}

export function LandingPage() {
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const [paused, setPaused] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hasScrolled, setHasScrolled] = useState(false);
  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const exchangeStarted = useRef(false);

  const stopMotion = paused || !!reduced;

  useEffect(() => {
    const updateHeader = () => setHasScrolled(window.scrollY > 8);
    updateHeader();
    window.addEventListener('scroll', updateHeader, { passive: true });
    return () => window.removeEventListener('scroll', updateHeader);
  }, []);

  // Preserve GitHub OAuth ?code= callback
  useEffect(() => {
    const code = new URLSearchParams(window.location.search).get('code');
    if (!code || exchangeStarted.current) return;
    exchangeStarted.current = true;

    const exchange = async () => {
      setIsLoggingIn(true);
      try {
        const response = await fetch(`${API_BASE_URL}/api/auth/github-login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ code }),
        });
        if (!response.ok) throw new Error('Login failed');
        const data = await response.json();
        if (!data.access_token) throw new Error('Missing token');
        localStorage.setItem('token', data.access_token);
        window.history.replaceState({}, document.title, window.location.pathname);
        navigate('/dashboard');
      } catch {
        toast.error('GitHub sign-in could not be completed. Please try again.');
      } finally {
        setIsLoggingIn(false);
      }
    };

    void exchange();
  }, [navigate]);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
        document.getElementById('landing-menu-toggle')?.focus();
      }
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [menuOpen]);

  return (
    <MotionConfig reducedMotion={stopMotion ? 'always' : 'user'}>
      <div className="min-h-screen bg-slate-50 text-slate-950 selection:bg-blue-600 selection:text-white">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:bg-blue-600 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
        >
          Skip to content
        </a>

        {isLoggingIn && (
          <div
            role="status"
            className="fixed inset-0 z-50 flex items-center justify-center gap-3 bg-white/90 backdrop-blur-sm text-sm font-medium text-slate-900"
          >
            <Sparkles className="w-5 h-5 text-blue-600 animate-spin" />
            Completing secure login…
          </div>
        )}

        {/* Sticky Navigation */}
        <header
          className={`sticky top-0 z-40 transition-all duration-200 ${
            hasScrolled
              ? 'border-b border-slate-200/80 bg-white/85 backdrop-blur-md shadow-sm'
              : 'bg-transparent'
          }`}
        >
          <div className="mx-auto flex max-w-6xl items-center justify-between px-4 sm:px-6 py-3.5">
            <Link
              to="/"
              className="flex items-center gap-2.5 text-lg font-bold tracking-tight text-slate-950"
              aria-label="DataSpeakAI home"
            >
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
                <MessageSquareCode className="w-5 h-5" />
              </span>
              <span>
                DataSpeak<span className="text-blue-600">AI</span>
              </span>
            </Link>

            <nav
              id="landing-navigation"
              aria-label="Main navigation"
              className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600"
            >
              <a href="#platform" className="hover:text-slate-950 transition-colors">
                Platform
              </a>
              <a href="#security" className="hover:text-slate-950 transition-colors">
                Security
              </a>
              <a href="#widget" className="hover:text-slate-950 transition-colors">
                Widget
              </a>
            </nav>

            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-pressed={paused}
                onClick={() => setPaused(!paused)}
                disabled={!!reduced}
                aria-label={paused ? 'Resume animations' : 'Pause animations'}
                className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:text-slate-950 disabled:opacity-50"
              >
                {stopMotion ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                <span>{reduced ? 'Reduced' : paused ? 'Resume' : 'Pause'}</span>
              </button>

              <Link
                to="/login"
                className="hidden sm:inline-flex text-sm font-medium text-slate-700 hover:text-slate-950 px-3 py-2"
              >
                Log in
              </Link>
              <Link
                to="/signup"
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 transition-colors"
              >
                Sign up
                <ArrowUpRight className="w-4 h-4" />
              </Link>

              <button
                id="landing-menu-toggle"
                type="button"
                className="md:hidden rounded-lg border border-slate-200 bg-white p-2 text-slate-700"
                aria-expanded={menuOpen}
                aria-controls="mobile-navigation"
                aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
                onClick={() => setMenuOpen(!menuOpen)}
              >
                {menuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
              </button>
            </div>
          </div>

          {/* Mobile Nav */}
          {menuOpen && (
            <div
              id="mobile-navigation"
              className="md:hidden border-t border-slate-200 bg-white px-4 py-4 space-y-3"
            >
              <a
                href="#platform"
                onClick={() => setMenuOpen(false)}
                className="block text-sm font-medium text-slate-700"
              >
                Platform
              </a>
              <a
                href="#security"
                onClick={() => setMenuOpen(false)}
                className="block text-sm font-medium text-slate-700"
              >
                Security
              </a>
              <a
                href="#widget"
                onClick={() => setMenuOpen(false)}
                className="block text-sm font-medium text-slate-700"
              >
                Widget
              </a>
              <Link
                to="/login"
                onClick={() => setMenuOpen(false)}
                className="block text-sm font-medium text-slate-700"
              >
                Log in
              </Link>
            </div>
          )}
        </header>

        <main id="main">
          {/* Hero Section */}
          <section className="relative overflow-hidden pt-14 pb-20 sm:pt-20 sm:pb-28 px-4 sm:px-6">
            <div className="mx-auto max-w-4xl text-center">
              <h1 className="text-4xl sm:text-6xl font-bold tracking-tight text-slate-950 leading-[1.08] text-balance">
                Query your databases and documents in plain English.
              </h1>
              <p className="mx-auto mt-5 max-w-2xl text-base sm:text-lg text-slate-600 leading-relaxed">
                DataSpeakAI connects PostgreSQL, MySQL, SQLite, and PDF knowledge bases into one
                tenant-isolated workspace—generating verified SQL, schema ERDs, and cited answers
                in seconds.
              </p>

              <div className="mt-8 flex flex-wrap items-center justify-center gap-3.5">
                <Link
                  to="/signup"
                  className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-6 py-3.5 text-sm font-semibold text-white shadow-md shadow-blue-600/20 hover:bg-blue-700 transition-all"
                >
                  Start free
                  <ArrowUpRight className="w-4 h-4" />
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-6 py-3.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 transition-colors"
                >
                  Log in to workspace
                </Link>
              </div>
            </div>

            <Hero3DStage stopMotion={stopMotion} />
          </section>

          {/* 4 Core Pillars */}
          <section id="platform" className="py-20 px-4 sm:px-6 bg-white border-y border-slate-200/80">
            <div className="mx-auto max-w-6xl">
              <div className="max-w-2xl mb-12">
                <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-950">
                  Built for analysts, operators, and engineering teams.
                </h2>
                <p className="mt-3 text-base text-slate-600">
                  Every capability is designed for deterministic accuracy and multi-tenant isolation.
                </p>
              </div>

              <div className="grid gap-6 md:grid-cols-2">
                {[
                  {
                    icon: <Database className="w-5 h-5 text-blue-600" />,
                    title: 'Natural Language to SQL',
                    desc: 'Connect PostgreSQL, MySQL, or SQLite. Automatic schema introspection and catalog-first ERD mapping turn plain-English questions into parameterized, read-only SQL.',
                  },
                  {
                    icon: <FileText className="w-5 h-5 text-indigo-600" />,
                    title: 'Multi-Modal RAG Knowledge Base',
                    desc: 'Upload PDFs and documents. LangChain chunking, FAISS vector search, pdfplumber table extraction, and Gemini Vision OCR deliver cited answers.',
                  },
                  {
                    icon: <BarChart3 className="w-5 h-5 text-cyan-600" />,
                    title: 'Interactive Schema & Insights',
                    desc: 'Explore table relationships visually with @xyflow/react ERDs, inspect 100-row previews safely, and stream token-level explanations.',
                  },
                  {
                    icon: <MessageSquareCode className="w-5 h-5 text-emerald-600" />,
                    title: 'Embeddable Chatbot Widget',
                    desc: 'Deploy a customizable assistant on any website with publishable pk_live_ keys, origin-checked HMAC sessions, and per-IP rate limiting.',
                  },
                ].map((pillar) => (
                  <motion.div
                    key={pillar.title}
                    whileHover={stopMotion ? undefined : { y: -4 }}
                    transition={{ type: 'spring', stiffness: 300, damping: 24 }}
                    className="rounded-2xl border border-slate-200 bg-slate-50/60 p-7 hover:bg-white hover:shadow-lg hover:shadow-slate-900/5 transition-all"
                  >
                    <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-white border border-slate-200 shadow-sm">
                      {pillar.icon}
                    </div>
                    <h3 className="text-lg font-semibold text-slate-950">{pillar.title}</h3>
                    <p className="mt-2 text-sm leading-relaxed text-slate-600">{pillar.desc}</p>
                  </motion.div>
                ))}
              </div>
            </div>
          </section>

          {/* Security & Guardrails */}
          <section id="security" className="py-20 px-4 sm:px-6 bg-slate-50">
            <div className="mx-auto max-w-6xl">
              <div className="rounded-3xl bg-slate-950 text-white p-8 sm:p-12 shadow-xl">
                <div className="max-w-2xl mb-10">
                  <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
                    Enterprise guardrails, enforced at every layer.
                  </h2>
                  <p className="mt-3 text-sm sm:text-base text-slate-300">
                    DataSpeakAI never exposes raw database credentials or runs unparameterized queries.
                  </p>
                </div>

                <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
                  {[
                    {
                      icon: <Lock className="w-5 h-5 text-blue-400" />,
                      title: 'Parameterized SQL',
                      text: 'Strict SELECT-only validation, identifier whitelisting, and 100-row preview caps.',
                    },
                    {
                      icon: <Zap className="w-5 h-5 text-amber-400" />,
                      title: 'Dual-Layer Timeouts',
                      text: '10s engine statement timeouts paired with a 12s watchdog ceiling.',
                    },
                    {
                      icon: <ShieldCheck className="w-5 h-5 text-emerald-400" />,
                      title: 'Tenant Isolation',
                      text: 'Every query, FAISS index, and API key is strictly scoped to its tenant.',
                    },
                    {
                      icon: <Globe className="w-5 h-5 text-cyan-400" />,
                      title: 'HMAC Widget Auth',
                      text: 'Origin-checked publishable keys with 60-minute signed session tokens.',
                    },
                  ].map((item) => (
                    <div key={item.title} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
                      <div className="mb-3">{item.icon}</div>
                      <h3 className="text-sm font-semibold text-white">{item.title}</h3>
                      <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{item.text}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </section>

          {/* Final CTA */}
          <section id="widget" className="py-20 px-4 sm:px-6 bg-white border-t border-slate-200/80">
            <div className="mx-auto max-w-3xl text-center">
              <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-950">
                Ready to make your data speak?
              </h2>
              <p className="mt-4 text-base text-slate-600">
                Create your workspace, connect a database or upload a PDF, and run your first
                natural-language query in minutes.
              </p>
              <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
                <Link
                  to="/signup"
                  className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-7 py-3.5 text-sm font-semibold text-white shadow-md shadow-blue-600/20 hover:bg-blue-700 transition-colors"
                >
                  Sign up free
                  <ArrowUpRight className="w-4 h-4" />
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-7 py-3.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 transition-colors"
                >
                  Log in
                </Link>
              </div>
            </div>
          </section>
        </main>

        <footer className="border-t border-slate-200 bg-slate-50 py-8 px-4 sm:px-6">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 text-xs text-slate-500">
            <div className="flex items-center gap-2 font-semibold text-slate-800">
              <MessageSquareCode className="w-4 h-4 text-blue-600" />
              DataSpeakAI
            </div>
            <div className="flex items-center gap-6">
              <Link to="/login" className="hover:text-slate-900">
                Log in
              </Link>
              <Link to="/signup" className="hover:text-slate-900">
                Sign up
              </Link>
            </div>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
