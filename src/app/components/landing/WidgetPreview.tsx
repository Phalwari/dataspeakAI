import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { ArrowUpRight, FileText, Globe2, MessageSquareCode, ShieldCheck, Sparkles, X } from 'lucide-react';

/**
 * Landing #widget visual: a sample customer website with the DataSpeakAI widget installed.
 * Ported from the pre-redesign landing page (ProductScenes WidgetScene). The brands and
 * answers are illustrative; the real widget is configured in the dashboard.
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
] as const;

export function WidgetPreview({ still }: { still: boolean }) {
  const [brand, setBrand] = useState(0);
  const [open, setOpen] = useState(true);
  const [turns, setTurns] = useState<number[]>([0]);
  const messagesRef = useRef<HTMLDivElement>(null);
  const current = BRANDS[brand];

  // Rotate the sample brand, and play the conversation, unless motion is paused.
  useEffect(() => {
    if (still) return;
    const timer = window.setInterval(() => setBrand((b) => (b + 1) % BRANDS.length), 4200);
    return () => window.clearInterval(timer);
  }, [still]);

  useEffect(() => {
    if (still || !open) return;
    const timer = window.setInterval(() => {
      setTurns((list) => {
        const next = (list[list.length - 1] + 1) % TURNS.length;
        return next === 0 ? [0] : [...list, next];
      });
    }, 4600);
    return () => window.clearInterval(timer);
  }, [still, open]);

  // Scroll only the message list, never the page.
  useEffect(() => {
    const list = messagesRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: still ? 'auto' : 'smooth' });
  }, [turns, still]);

  const pickBrand = (index: number) => {
    setBrand(index);
    setTurns([0]);
    setOpen(true);
  };

  return (
    <div className="lx-site-stage" style={{ '--site-brand': current.color, '--site-tint': current.tint } as CSSProperties}>
      <div className="lx-site" role="group" aria-label="Sample website with the DataSpeakAI widget installed (illustrative)">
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
          <span className="lx-site-over">DESIGNED AROUND YOU</span>
          <h3>{current.subtitle}</h3>
          <div className="lx-site-art"><i /><i /><i /></div>
          <div className="lx-site-bottom"><span>Thoughtfully made.<br />Ready for what’s next.</span><span>01 — 03</span></div>
        </div>

        <div className={`lx-site-widget${open ? '' : ' is-closed'}`}>
          <div className="lx-site-whead">
            <span><Sparkles size={17} aria-hidden="true" /><b>{current.title}</b></span>
            <button type="button" aria-label="Close sample widget" onClick={() => setOpen(false)}><X size={16} /></button>
          </div>
          <div ref={messagesRef} className="lx-site-messages" aria-live="polite">
            <span className="lx-site-label">ILLUSTRATIVE EMBED PREVIEW</span>
            <p>Hi! I can help you explore our knowledge base. What would you like to know?</p>
            {turns.map((turn, index) => {
              const message = TURNS[turn];
              return (
                <div className="lx-site-turn" key={`${turn}-${index}`}>
                  <button type="button" onClick={() => setTurns((list) => [...list, turn].slice(-6))}>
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
        {!open && (
          <button type="button" className="lx-site-launcher" aria-label="Open sample widget" onClick={() => setOpen(true)}>
            <MessageSquareCode size={24} />
          </button>
        )}
      </div>

      <div className="lx-site-footer">
        <span><ShieldCheck size={16} aria-hidden="true" /> Your brand. Your sources. Approved website origins.</span>
        <div className="lx-site-brands" role="group" aria-label="Sample website brand">
          {BRANDS.map((b, index) => (
            <button key={b.name} type="button" aria-pressed={brand === index} onClick={() => pickBrand(index)}>{b.name}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
