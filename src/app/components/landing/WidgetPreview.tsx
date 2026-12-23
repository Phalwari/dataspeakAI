import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { useInView } from './useInView';
import { ArrowRight, ArrowUpRight, Check, Code2, FileText, Globe2, MessageSquareCode, ShieldCheck, Sparkles, X } from 'lucide-react';

/**
 * Landing #widget demo, matching the main-branch landing page (ProductScenes WidgetScene):
 * brand switcher, a sample customer website with the widget installed or in design pose,
 * and the copyable embed template. Brands and answers are illustrative.
 */
const BRANDS = [
  { name: 'Atlas', subtitle: 'Spaces to do your best work.', title: 'Atlas assistant', color: '#4147a8', tint: '#ededff' },
  { name: 'Forma', subtitle: 'Everyday objects. Considered design.', title: 'Forma assistant', color: '#286859', tint: '#e4f0e8' },
  { name: 'Orbit', subtitle: 'The next chapter starts here.', title: 'Orbit assistant', color: '#9c4526', tint: '#f9ece4' },
] as const;

const TURNS = [
  { question: 'What is your returns policy?', answer: 'Unused items can be returned within 30 days, in their original packaging.', source: 'Returns policy · page 2' },
  { question: 'How long does delivery take?', answer: 'Standard delivery usually arrives within 3–5 business days. You can check tracking from your order email.', source: 'Delivery guide · page 1' },
  { question: 'Which payment methods do you accept?', answer: 'You can pay with major credit cards, debit cards and supported digital wallets at checkout.', source: 'Payment help · page 1' },
  { question: 'How can I reset my password?', answer: 'Choose “Forgot password” on the sign-in screen and follow the secure reset link sent to your email.', source: 'Account help · page 1' },
  { question: 'How do I contact your support team?', answer: 'Send us a message through the help center and our team will reply during support hours.', source: 'Contact support · page 1' },
  { question: 'How is my personal data protected?', answer: 'Your account data is protected with secure access controls and is used only to provide the requested service.', source: 'Privacy overview · page 2' },
] as const;

export function WidgetPreview({ still, embedTemplate }: { still: boolean; embedTemplate: string }) {
  const [brand, setBrand] = useState(0);
  const [installed, setInstalled] = useState(true);
  const [open, setOpen] = useState(true);
  const [turns, setTurns] = useState<number[]>([0]);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [userInteracted, setUserInteracted] = useState(false);
  const messagesRef = useRef<HTMLDivElement>(null);
  const current = BRANDS[brand];
  const rootRef = useRef<HTMLDivElement>(null);
  const inView = useInView(rootRef);

  // Rotate the sample brand, and play the conversation, unless motion is paused,
  // the user has interacted, or the demo is off screen.
  useEffect(() => {
    if (still || !inView || userInteracted) return;
    const timer = window.setInterval(() => setBrand((b) => (b + 1) % BRANDS.length), 4200);
    return () => window.clearInterval(timer);
  }, [still, inView, userInteracted]);

  useEffect(() => {
    if (still || !open || !inView || userInteracted) return;
    const timer = window.setInterval(() => {
      setTurns((list) => {
        const next = (list[list.length - 1] + 1) % TURNS.length;
        return next === 0 ? [0] : [...list, next];
      });
    }, 4600);
    return () => window.clearInterval(timer);
  }, [still, open, inView, userInteracted]);

  // Scroll only the message list, never the page.
  useEffect(() => {
    const list = messagesRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: still ? 'auto' : 'smooth' });
  }, [turns, still]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(embedTemplate);
      setCopied(true);
      setCopyError(false);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyError(true);
    }
  };

  return (
    <div ref={rootRef} className="lx-wdemo" style={{ '--site-brand': current.color, '--site-tint': current.tint } as CSSProperties}>
      <div className="lx-wdemo-controls">
        <span className="lx-wdemo-over">Sample website preview</span>
        <div role="group" aria-label="Sample website brand">
          {BRANDS.map((b, index) => (
            <button key={b.name} type="button" aria-pressed={brand === index} onClick={() => { setUserInteracted(true); setBrand(index); setTurns([0]); }}>{b.name}</button>
          ))}
        </div>
        <button type="button" className="lx-wdemo-toggle" onClick={() => { setUserInteracted(true); setInstalled(!installed); setOpen(true); }}>
          <Code2 size={16} aria-hidden="true" />
          {installed ? 'Edit widget design' : 'Preview on website'}
          <ArrowRight size={16} aria-hidden="true" />
        </button>
      </div>

      <div className={`lx-site${installed ? ' is-installed' : ''}`} role="group" aria-label="Sample website with the DataSpeakAI widget (illustrative)">
        <div className="lx-site-bar" aria-hidden="true">
          <i /><i /><i />
          <span><Globe2 size={12} /> {current.name.toLowerCase()}.example</span>
          <span>Website preview</span>
        </div>
        <div className="lx-site-nav" aria-hidden="true">
          <b>{current.name}<span>®</span></b>
          <span>Discover &nbsp; About &nbsp; Journal</span>
          <span>Explore ↗</span>
        </div>
        <div className="lx-site-body" aria-hidden="true">
          <span className="lx-wdemo-over">DESIGNED AROUND YOU</span>
          <h3>{current.subtitle}</h3>
          <div className="lx-site-art"><i /><i /><i /></div>
          <div className="lx-site-bottom"><span>Thoughtfully made.<br />Ready for what’s next.</span><span>01 — 03</span></div>
        </div>

        <div className={`lx-site-widget${installed ? ' installed' : ''}${open ? '' : ' is-closed'}`}>
          <div className="lx-site-whead">
            <span><Sparkles size={18} aria-hidden="true" /><b>{current.title}</b></span>
            <button type="button" aria-label="Close sample widget" onClick={() => { setUserInteracted(true); setOpen(false); }}><X size={17} /></button>
          </div>
          <div ref={messagesRef} className="lx-site-messages" aria-live="polite">
            <span className="lx-site-label">ILLUSTRATIVE EMBED PREVIEW</span>
            <p>Hi! I can help you explore our knowledge base. What would you like to know?</p>
            {turns.map((turn, index) => {
              const message = TURNS[turn];
              return (
                <div className="lx-site-turn" key={`${turn}-${index}`}>
                  <button type="button" onClick={() => { setUserInteracted(true); setTurns((list) => [...list, turn].slice(-6)); }}>
                    {message.question} <ArrowUpRight size={13} aria-hidden="true" />
                  </button>
                  <p>{message.answer}</p>
                  <small><FileText size={12} aria-hidden="true" /> {message.source}</small>
                </div>
              );
            })}
          </div>
          <div className="lx-site-credit">Powered by DataSpeakAI</div>
        </div>
        {(!installed || !open) && (
          <button
            type="button"
            className="lx-site-launcher"
            onClick={() => { setUserInteracted(true); setOpen(!open); }}
            aria-label={open ? 'Minimize sample widget' : 'Open sample widget'}
            aria-expanded={open}
          >
            <MessageSquareCode size={24} />
          </button>
        )}
      </div>

      <div className="lx-wdemo-footer">
        <span><ShieldCheck size={17} aria-hidden="true" /> Your brand. Your sources. Approved website origins.</span>
        <button type="button" onClick={copy}>
          {copied ? <Check size={15} aria-hidden="true" /> : <Code2 size={15} aria-hidden="true" />}
          {copied ? 'Template copied' : 'Copy embed template'}
        </button>
      </div>
      {copyError && <p role="alert" className="lx-wdemo-error">Clipboard access is unavailable. Your dashboard provides the embed code after setup.</p>}
      <p className="lx-wdemo-fine">The template uses placeholders. Get your actual host, publishable key and allowed origins from widget setup.</p>
    </div>
  );
}
