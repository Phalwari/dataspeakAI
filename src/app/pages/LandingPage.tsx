import { Link, useNavigate } from 'react-router';
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { MotionConfig, useReducedMotion } from 'motion/react';
import { Loader2, Menu, Pause, Play, X } from 'lucide-react';
import { toast } from 'sonner';
import { API_BASE_URL } from '../config/api';
import { getAppHref, getMarketingRedirectForAppRoute } from '../config/domains';
import { canAccessPlatformConsole, setStoredUser, type PermissionUser } from '../utils/permissions';
import { HyperspaceCanvas, createPointerState } from '../components/landing/HyperspaceCanvas';
import { ChatDemo } from '../components/landing/ChatDemo';
import { InsightKpis, InsightsCity } from '../components/landing/InsightsCity';
import { WidgetPreview } from '../components/landing/WidgetPreview';
import '../components/landing/landing.css';

const NAV = [
  ['Platform', 'connect'],
  ['AI insights', 'insights'],
  ['AI chat', 'chat'],
  ['For your website', 'widget'],
  ['FAQ', 'faq'],
] as const;

const SOURCE_TICKER = ['POSTGRESQL', 'MYSQL', 'SQLITE', 'MONGODB', 'FIREBASE', 'SHOPIFY', 'CSV', 'EXCEL', 'PDF'];
const CAPABILITY_TICKER = ['PLAIN WORDS → SQL', 'DOCUMENT SEARCH', 'HYBRID ANSWERS', 'ERD MAPS', 'BUSINESS GLOSSARY', 'ALERTS', 'VOICE', 'WEBSITE WIDGET'];

const EMBED_TEMPLATE = '<script src="https://[YOUR-HOST]/widget.js"\n  data-key="pk_live_[YOUR-KEY]"></script>';

const faqs = [
  ['What can I connect?', 'PostgreSQL, MySQL, SQLite, MongoDB or Firebase, plus CSV and Excel datasets and documents. What you can analyze depends on the source.'],
  ['Does DataSpeakAI build a whole dashboard?', 'Business Insights analyzes the database and tables you pick to produce the KPIs, charts, comparisons and summaries it can support. Missing metrics are marked unavailable rather than invented.'],
  ['How is it different from a general AI chat?', 'It answers from the databases and documents you select. SQL mode queries data, document mode searches files, and Hybrid combines both — with sources you can inspect.'],
  ['Can I use it on my own website?', 'Yes. Configure the widget’s title, greeting, colour and sources, then embed it with the script and publishable key from your dashboard. Approved website origins control access.'],
  ['Can I verify the AI’s answers?', 'Review the generated query, the underlying rows and document citations where available. Important decisions still deserve your review.'],
] as const;

/** Planet data streams in the #connect section: [path, stroke]. All converge on the planet at (620,360). */
const ORBIT_STREAMS: [string, string][] = [
  ['M70 130 C 380 130, 440 360, 620 360', '#3DF5FF'],
  ['M40 320 C 320 320, 440 370, 620 360', '#9D5CFF'],
  ['M130 500 C 380 500, 460 370, 620 360', '#3DF5FF'],
  ['M1170 130 C 860 130, 800 360, 620 360', '#9D5CFF'],
  ['M1200 320 C 920 320, 800 370, 620 360', '#3DF5FF'],
  ['M1110 500 C 860 500, 780 370, 620 360', '#9D5CFF'],
  ['M620 600 C 660 530, 580 440, 620 360', '#3DF5FF'],
];
const PACKET_BEGIN = ['-0.0s', '-0.4s', '-0.7s', '-1.1s', '-1.5s', '-1.9s'];

/** Source labels around the planet: [label, logo under /assets/landing/, position]. */
const ORBIT_TAGS: [string, string, React.CSSProperties][] = [
  ['POSTGRESQL', 'postgresql.svg', { left: 30, top: 108 }],
  ['MYSQL', 'mysql.svg', { left: 0, top: 298 }],
  ['MONGODB', 'mongodb.svg', { left: 90, top: 478 }],
  ['PDF', 'pdf.svg', { right: 30, top: 108 }],
  ['CSV · EXCEL', 'microsoft-excel.svg', { right: 0, top: 298 }],
  ['SQLITE', 'sqlite.svg', { right: 70, top: 478 }],
  ['SHOPIFY', 'shopify.svg', { left: '50%', top: 600, transform: 'translateX(-50%)' }],
];

const ICON = { fill: 'none', strokeWidth: 1.6, viewBox: '0 0 24 24', 'aria-hidden': true } as const;

const FEATURES: { title: string; body: string; stroke: string; icon: ReactNode }[] = [
  { title: 'Plain words to SQL', body: 'Ask naturally. Get a safe, read-only query with timeouts and preview limits built in.', stroke: '#3DF5FF', icon: <><path d="M4 6h16M4 12h10M4 18h7" /><path d="M17 15l4 3-4 3" /></> },
  { title: 'Documents that answer back', body: 'Upload PDFs and notes. Text, tables and even charts inside them become searchable.', stroke: '#C39BFF', icon: <><path d="M6 3h9l4 4v14H6z" /><path d="M9 17v-3M12 17v-6M15 17v-4" /></> },
  { title: 'Glossary & governed joins', body: 'Teach it what “revenue” means for your business, and which tables belong together.', stroke: '#3DF5FF', icon: <><path d="M4 5h7v14H4zM13 5h7v14h-7z" /><path d="M11 12h2" /></> },
  { title: 'Evidence for every answer', body: 'Inspect the query, the rows and the document passages behind each response.', stroke: '#C39BFF', icon: <><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5M9 11l1.5 1.5L13 10" /></> },
  { title: 'Alerts & monitoring', body: 'Get told when a number moves, and keep an eye on usage and answer quality.', stroke: '#3DF5FF', icon: <path d="M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4" /> },
  { title: 'Voice support', body: 'Let customers ask out loud, answered from the same trusted sources.', stroke: '#C39BFF', icon: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0014 0M12 18v3" /></> },
];

const TRUST = [
  ['Tenant-scoped access', 'Each workspace sees only its own data.'],
  ['Safe query controls', 'Read-only, with timeouts and row caps.'],
  ['Origin-checked widget', 'Answers only on sites you approve.'],
  ['SSO & personal data masking', 'Enterprise sign-in, sensitive fields hidden.'],
] as const;

const STEPS = [
  ['01', 'Connect.', 'Add a database, dataset or document.'],
  ['02', 'Explore.', 'Ask a question. Generate insights. Follow the evidence.'],
  ['03', 'Share.', 'Bring your team in, or put your assistant on your website.'],
] as const;

function AppNavLink({
  to,
  className,
  children,
}: {
  to: string;
  className?: string;
  children: React.ReactNode;
}) {
  const href = getAppHref(to);
  if (/^https?:\/\//i.test(href)) {
    return (
      <a className={className} href={href}>
        {children}
      </a>
    );
  }
  return (
    <Link className={className} to={to}>
      {children}
    </Link>
  );
}

/** SVG data streams with travelling packets (packets omitted in still mode). */
function Streams({ paths, className, dur, still }: { paths: [string, string][]; className: string; dur: string; still: boolean }) {
  return (
    <>
      <g fill="none" strokeWidth="1.5">
        {paths.map(([d, stroke]) => <path key={d} className={className} d={d} stroke={stroke} />)}
      </g>
      {!still && (
        <g style={{ filter: 'drop-shadow(0 0 6px #3DF5FF)' }}>
          {paths.map(([d], i) => (
            <circle key={d} r="3.5" fill={i % 2 ? '#E6D9FF' : '#BFFBFF'} opacity=".95">
              <animateMotion dur={dur} begin={PACKET_BEGIN[i]} repeatCount="indefinite" path={d} />
            </circle>
          ))}
        </g>
      )}
    </>
  );
}

function Ticker({ items, star }: { items: string[]; star: string }) {
  const loop = [...items, ...items];
  return (
    <div className="lx-ticker">
      {loop.map((item, i) => (
        <span key={i} style={{ display: 'contents' }}>
          <span>{item}</span>
          <span style={{ color: star }}>✦</span>
        </span>
      ))}
    </div>
  );
}

export function LandingPage() {
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const [paused, setPaused] = useState(false);
  const [menu, setMenu] = useState(false);
  // The floating header widens and turns frosted once the page leaves the top.
  const [scrolled, setScrolled] = useState(false);
  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const exchangeStarted = useRef(false);
  const pointer = useRef(createPointerState());
  const rootRef = useRef<HTMLDivElement>(null);
  const stopMotion = paused || !!reduced;

  useEffect(() => {
    const code = new URLSearchParams(window.location.search).get('code');
    if (!code || exchangeStarted.current) return;
    const redirectTarget = getMarketingRedirectForAppRoute({
      hostname: window.location.hostname,
      origin: window.location.origin,
      pathname: window.location.pathname,
      search: window.location.search,
      hash: window.location.hash,
    });
    if (redirectTarget) {
      window.location.replace(redirectTarget);
      return;
    }
    exchangeStarted.current = true;
    const exchange = async () => {
      setIsLoggingIn(true);
      try {
        const response = await fetch(`${API_BASE_URL}/api/auth/github-login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code }) });
        if (!response.ok) throw new Error('Login failed');
        const data = await response.json();
        if (!data.access_token) throw new Error('Missing token');
        localStorage.setItem('token', data.access_token);
        let user: PermissionUser | null = data.user ?? null;
        if (!user) {
          try {
            const meRes = await fetch(`${API_BASE_URL}/api/auth/me`, {
              headers: { Authorization: `Bearer ${data.access_token}` },
            });
            if (meRes.ok) {
              user = await meRes.json();
            }
          } catch {
            // Fallback to /dashboard if /api/auth/me cannot be reached
          }
        }
        setStoredUser(user);
        window.history.replaceState({}, document.title, window.location.pathname);
        navigate(canAccessPlatformConsole(user) ? '/platform' : '/dashboard');
      } catch { toast.error('GitHub sign-in could not be completed. Please try again.'); }
      finally { setIsLoggingIn(false); }
    };
    void exchange();
  }, [navigate]);

  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 24);
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  }, []);

  // Pause every animation in a section while it is out of view (CSS via
  // data-off, SMIL packets via pauseAnimations), so scrolling only has to
  // animate what is on screen.
  useEffect(() => {
    const root = rootRef.current;
    if (!root || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const off = !entry.isIntersecting;
        entry.target.setAttribute('data-off', String(off));
        entry.target.querySelectorAll('svg').forEach((svg) => {
          if (off) svg.pauseAnimations?.();
          else svg.unpauseAnimations?.();
        });
      }
    }, { rootMargin: '200px 0px' });
    root.querySelectorAll('main > section, footer').forEach((el) => io.observe(el));

    // One-shot reveal: each section fades up the first time it comes into view.
    const reveal = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.setAttribute('data-in', 'true');
        reveal.unobserve(entry.target);
      }
    }, { rootMargin: '0px 0px -8% 0px' });
    root.querySelectorAll('.lx-reveal').forEach((el) => reveal.observe(el));
    root.setAttribute('data-reveal', 'on');

    return () => {
      io.disconnect();
      reveal.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!menu) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') { setMenu(false); document.getElementById('landing-menu-toggle')?.focus(); } };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [menu]);

  const onHeroMove = (e: MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left;
    const py = e.clientY - r.top;
    pointer.current = { x: px / r.width - 0.5, y: py / r.height - 0.5, px, py, moved: true };
  };

  return (
    <MotionConfig reducedMotion={stopMotion ? 'always' : 'user'}>
      <div ref={rootRef} className="lx dark cosmic" data-still={stopMotion}>
        <a className="lx-skip" href="#content">Skip to content</a>
        {isLoggingIn && (
          <div className="lx-login-overlay" role="status"><Loader2 className="animate-spin" size={18} /> Completing secure login…</div>
        )}

        <div aria-hidden="true">
          <div className="lx-stars" style={{ opacity: 0.55 }} />
          <div className="lx-stars lx-twinkle" style={{ backgroundPosition: '170px 120px' }} />
          <div className="lx-neb" style={{ left: -260, top: -200, width: 820, height: 620, background: 'radial-gradient(closest-side, rgba(90,50,200,.55), transparent)' }} />
          <div className="lx-neb" style={{ right: -300, top: 380, width: 900, height: 700, background: 'radial-gradient(closest-side, rgba(20,140,170,.45), transparent)', animationDelay: '-9s' }} />
          <div className="lx-neb" style={{ left: '20%', top: 2300, width: 1000, height: 700, background: 'radial-gradient(closest-side, rgba(150,40,140,.3), transparent)', animationDelay: '-15s' }} />
          <div className="lx-neb" style={{ right: -200, top: 4200, width: 900, height: 700, background: 'radial-gradient(closest-side, rgba(40,70,200,.35), transparent)', animationDelay: '-4s' }} />
          {[[1250, -2], [2050, -7], [3150, -4], [4300, -9], [5400, -1], [6400, -6]].map(([top, delay]) => (
            <span key={top} className="lx-comet" style={{ top, animationDelay: `${delay}s` }} />
          ))}
        </div>

        <main id="main">
        <section className="lx-hero" onMouseMove={stopMotion ? undefined : onHeroMove}>
          <HyperspaceCanvas still={stopMotion} pointer={pointer} />

          <header className={`lx-header${scrolled ? ' is-scrolled' : ''}${menu ? ' is-menu' : ''}`}>
            <Link to="/" className="lx-brand" aria-label="DataSpeakAI home"><span className="lx-orb" aria-hidden="true" />DataSpeakAI</Link>
            <nav id="landing-navigation" className={`lx-nav${menu ? ' is-open' : ''}`} aria-label="Main">
              {NAV.map(([label, id]) => <a key={id} href={`#${id}`} onClick={() => setMenu(false)}>{label}</a>)}
            </nav>
            <AppNavLink to="/login" className="lx-login">Log in</AppNavLink>
            <AppNavLink to="/signup" className="lx-signup lx-mono">SIGN UP_</AppNavLink>
            <button
              id="landing-menu-toggle"
              type="button"
              className="lx-menu-btn"
              aria-expanded={menu}
              aria-controls="landing-navigation"
              aria-label={menu ? 'Close navigation' : 'Open navigation'}
              onClick={() => setMenu(!menu)}
            >
              {menu ? <X size={20} /> : <Menu size={20} />}
            </button>
          </header>

          <div id="content" tabIndex={-1} style={{ outline: 'none' }}>
            <div className="lx-hero-copy">
              <span className="lx-eyebrow lx-eyebrow-cyan lx-rise">// INTELLIGENCE, IN YOUR ELEMENT</span>
              <h1 className="lx-glitch">
                <span className="lx-rise" style={{ animationDelay: '.15s' }}>Your</span>{' '}
                <span className="lx-rise" style={{ animationDelay: '.3s' }}>data.</span>
                <br />
                <span className="lx-rise lx-glow-word" style={{ animationDelay: '.5s' }}>Beyond</span>{' '}
                <span className="lx-rise lx-glow-word" style={{ animationDelay: '.65s' }}>limits.</span>
              </h1>
              <p className="lx-hero-lead lx-rise" style={{ animationDelay: '.85s' }}>
                Ask bigger questions. See the whole picture. One AI workspace that pulls your databases and documents into orbit — and answers in plain words.
              </p>
              <div className="lx-hero-actions">
                <AppNavLink to="/signup" className="lx-cta">Get started<span className="lx-sheen" aria-hidden="true" /></AppNavLink>
                <a href="#connect" className="lx-ghost lx-mono">EXPLORE THE EXPERIENCE ↓</a>
              </div>
            </div>
          </div>

        </section>

        <div className="lx-tickers lx-mono" aria-hidden="true">
          <Ticker items={SOURCE_TICKER} star="#3DF5FF" />
          <Ticker items={CAPABILITY_TICKER} star="#9D5CFF" />
        </div>

        <section id="connect" className="lx-section lx-connect lx-reveal">
          <div className="lx-stack" style={{ alignItems: 'center', gap: 16 }}>
            <span className="lx-eyebrow">// ALL YOUR SOURCES. ALL YOUR POSSIBILITIES.</span>
            <h2 className="lx-h2 lx-h2-xl">Everything connects.<br /><span className="lx-shim">Then everything clicks.</span></h2>
            <p className="lx-lead" style={{ maxWidth: 620 }}>From your first spreadsheet to your business database. Bring the knowledge — DataSpeakAI pulls it into one gravitational field and helps you find the answers.</p>
          </div>
          <p className="sr-only">Connects to PostgreSQL, MySQL, SQLite, MongoDB, Firebase, CSV and Excel files, PDFs and documents, and Shopify.</p>
          <div className="lx-orbit-wrap">
            <div className="lx-orbit-stage" aria-hidden="true">
              <svg width="1240" height="640" viewBox="0 0 1240 640">
                <Streams paths={ORBIT_STREAMS} className="lx-stream" dur="2.2s" still={stopMotion} />
              </svg>
              <div className="lx-planet-wrap">
                <div className="lx-sys">
                  <div className="lx-rings" />
                  <div className="lx-ringsheen" />
                  <div className="lx-planet">
                    <div className="lx-surface" />
                    <div className="lx-planet-light" />
                    <div className="lx-planet-rim" />
                  </div>
                  <div className="lx-orbit lx-oa">
                    <div style={{ border: '1px solid rgba(61,245,255,.25)' }}>
                      <span style={{ left: '50%', top: -11, width: 22, height: 22, background: 'radial-gradient(circle at 35% 30%, #F4F1E8, #9A968C 55%, #2A2825)' }} />
                    </div>
                  </div>
                  <div className="lx-orbit lx-oc">
                    <div style={{ border: '1px solid rgba(255,255,255,.08)' }}>
                      <span style={{ right: '12%', top: '10%', width: 12, height: 12, background: 'radial-gradient(circle at 35% 30%, #DDEBFF, #6F86B8 55%, #121A30)' }} />
                    </div>
                  </div>
                  <div className="lx-orbit lx-ob">
                    <div style={{ border: '1px dashed rgba(157,92,255,.35)' }}>
                      <span style={{ left: -8, top: '50%', width: 16, height: 16, background: 'radial-gradient(circle at 35% 30%, #FFE3C4, #C9734A 55%, #3A1A10)' }} />
                    </div>
                  </div>
                </div>
              </div>
              {ORBIT_TAGS.map(([label, logo, pos]) => (
                <span key={label} className="lx-source-tag lx-mono" style={pos}>
                  <span className="lx-tag-logo"><img src={`/assets/landing/${logo}`} alt="" width={21} height={21} /></span>
                  {label}
                </span>
              ))}
            </div>
          </div>
        </section>

        <section id="insights" className="lx-section lx-split lx-reveal" style={{ gap: 50 }}>
          <div className="lx-stack" style={{ flex: '1 1 400px', gap: 22 }}>
            <span className="lx-eyebrow">// FROM CONNECTED DATA TO A COMPLETE PICTURE</span>
            <h2 className="lx-h2">The dashboard.<br /><span className="lx-shim">Already thought through.</span></h2>
            <p className="lx-lead">Pick a database and a few tables. DataSpeakAI finds the KPIs, trends and comparisons worth watching — and marks missing metrics as unavailable instead of inventing them.</p>
            <InsightKpis still={stopMotion} />
            <span className="lx-note lx-mono">SAMPLE DATA · ILLUSTRATIVE</span>
          </div>
          <InsightsCity />
        </section>

        <section id="chat" className="lx-section lx-split lx-reveal">
          <div className="lx-stack" style={{ flex: '1 1 400px' }}>
            <span className="lx-eyebrow">// MEET YOUR DATA’S BETTER HALF</span>
            <h2 className="lx-h2">A conversation.<br /><span className="lx-shim">A world of answers.</span></h2>
            <p className="lx-lead">SQL mode queries your databases. Document mode searches your files. Hybrid brings both together. Switch modes to see how each answer is built.</p>
          </div>
          <ChatDemo still={stopMotion} />
        </section>

        <section className="lx-section lx-features lx-reveal">
          <div className="lx-stack" style={{ gap: 14, maxWidth: 700 }}>
            <span className="lx-eyebrow">// ONE WORKSPACE. EVERY ANSWER.</span>
            <h2 className="lx-h2">Built for analysts.<br /><span className="lx-shim">Simple for everyone.</span></h2>
          </div>
          <div className="lx-feature-grid">
            {FEATURES.map((f, i) => (
              <div key={f.title} className="lx-feat">
                <span className="lx-edge" aria-hidden="true" style={{ animationDelay: `${-0.7 * (i + 1)}s` }} />
                <svg width="30" height="30" stroke={f.stroke} {...ICON} strokeWidth={1.5}>{f.icon}</svg>
                <h3>{f.title}</h3>
                <p>{f.body}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="widget" className="lx-wsec lx-reveal">
          <div className="lx-wsec-heading">
            <span className="lx-wdemo-over">BUILT BY YOU. POWERED BY YOUR KNOWLEDGE.</span>
            <h2>Your website.<br /><span>Now with answers.</span></h2>
            <p>Make the assistant look at home. Give it your sources.<br />Take your AI from the workspace to your website.</p>
          </div>
          <WidgetPreview still={stopMotion} embedTemplate={EMBED_TEMPLATE} />
        </section>

        <section id="security" className="lx-section lx-split lx-reveal">
          <div className="lx-stack" style={{ flex: '1 1 460px' }}>
            <span className="lx-eyebrow">// OPEN POSSIBILITIES. DEFINED BOUNDARIES.</span>
            <h2 className="lx-h2">Curiosity.<br /><span className="lx-shim">With confidence.</span></h2>
            <p className="lx-lead">Keep conversations within your organization’s data access. Control roles, database permissions and the sources your website visitors can reach.</p>
          </div>
          <div className="lx-trust-grid">
            {TRUST.map(([title, body]) => (
              <div key={title} className="lx-trust">
                <span className="lx-scanv" aria-hidden="true" />
                <span className="lx-mono"><span className="lx-blink" aria-hidden="true">●</span> ACTIVE</span>
                <b>{title}</b>
                <p>{body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="lx-section lx-steps lx-reveal">
          <div className="lx-stack" style={{ gap: 14 }}>
            <span className="lx-eyebrow lx-eyebrow-cyan">// THREE STEPS. ONE BIG LEAP.</span>
            <h2 className="lx-h2">Make your next move.</h2>
          </div>
          <div className="lx-track" aria-hidden="true"><span className="lx-pulse-run" /></div>
          <div className="lx-step-grid">
            {STEPS.map(([n, title, body]) => (
              <div key={n} className="lx-step">
                <span className="lx-mono">{n}</span>
                <h3>{title}</h3>
                <p>{body}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="faq" className="lx-section lx-faq lx-reveal">
          <div className="lx-stack" style={{ flex: '1 1 320px', gap: 14 }}>
            <span className="lx-eyebrow">// A LITTLE MORE CLARITY</span>
            <h2 className="lx-h2">Good questions.</h2>
          </div>
          <div className="lx-faq-list">
            {faqs.map(([q, a]) => (
              <details key={q}>
                <summary>{q}<span className="lx-plus" aria-hidden="true">+</span></summary>
                <p>{a}</p>
              </details>
            ))}
          </div>
        </section>

        <section className="lx-final">
          <div className="lx-horizon" aria-hidden="true" />
          <div className="lx-flare" aria-hidden="true" style={{ left: '50%', bottom: 150, width: 900, height: 160, marginLeft: -450, borderRadius: '50%', background: 'radial-gradient(closest-side, rgba(220,250,255,.75), rgba(61,245,255,.25) 45%, transparent)', opacity: 0.7 }} />
          <span className="lx-flare" aria-hidden="true" style={{ left: '62%', bottom: 330, width: 60, height: 60, borderRadius: '50%', border: '1px solid rgba(195,155,255,.4)', opacity: 0.5 }} />
          <span className="lx-flare" aria-hidden="true" style={{ left: '70%', bottom: 420, width: 22, height: 22, borderRadius: '50%', background: 'rgba(61,245,255,.25)', opacity: 0.5, animationDelay: '-2s' }} />
          <span className="lx-eyebrow lx-eyebrow-cyan">// THE POSSIBILITIES ARE IN YOUR DATA</span>
          <h2 className="lx-glitch">Let’s find<br />what’s next.</h2>
          <AppNavLink to="/signup" className="lx-cta">Get started with DataSpeakAI<span className="lx-sheen" aria-hidden="true" /></AppNavLink>
        </section>
        </main>

        <footer className="lx-footer">
          <div className="lx-footer-top">
            <div className="lx-stack" style={{ flex: '2 1 280px', gap: 12 }}>
              <span style={{ fontWeight: 700, fontSize: 20 }}>DataSpeakAI</span>
              <span style={{ fontSize: 15, color: 'var(--lx-subtle)', maxWidth: 300, lineHeight: 1.5 }}>A whole new conversation with your business.</span>
            </div>
            <nav className="lx-footer-col" aria-label="Product">
              <span className="lx-mono">PRODUCT</span>
              <a href="#connect">Connections</a>
              <a href="#insights">Insights</a>
              <a href="#chat">AI chat</a>
              <a href="#widget">Widget</a>
            </nav>
            <nav className="lx-footer-col" aria-label="Company">
              <span className="lx-mono">COMPANY</span>
              <a href="#faq">FAQ</a>
              <a href="#security">Security</a>
            </nav>
            <nav className="lx-footer-col" aria-label="Account">
              <span className="lx-mono">ACCOUNT</span>
              <AppNavLink to="/login">Log in</AppNavLink>
              <AppNavLink to="/signup">Sign up</AppNavLink>
            </nav>
          </div>
          <div className="lx-footer-bottom lx-mono">
            <span>© {new Date().getFullYear()} DATASPEAKAI</span>
            <span>BUILT FOR CURIOUS MINDS</span>
          </div>
        </footer>

        <button
          type="button"
          className="lx-motion-toggle lx-mono"
          aria-pressed={paused}
          onClick={() => setPaused(!paused)}
          disabled={!!reduced}
          aria-label={reduced ? 'Animations reduced by your system setting' : paused ? 'Resume animations' : 'Pause animations'}
        >
          {stopMotion ? <Play size={14} /> : <Pause size={14} />}
          <span>{reduced ? 'REDUCED MOTION' : paused ? 'RESUME MOTION' : 'PAUSE MOTION'}</span>
        </button>
      </div>
    </MotionConfig>
  );
}
