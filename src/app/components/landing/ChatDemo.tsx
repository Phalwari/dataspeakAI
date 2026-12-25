import { useEffect, useReducer, useRef } from 'react';
import { useInView } from './useInView';

type Mode = 'sql' | 'docs' | 'hybrid';

const ORDER: Mode[] = ['sql', 'docs', 'hybrid'];
const LABELS: Record<Mode, string> = { sql: 'SQL', docs: 'DOCUMENTS', hybrid: 'HYBRID' };

/** Sample conversations — illustrative copy, labelled "SAMPLE DATA" in the UI. */
const CHATS: Record<Mode, { q: string; steps: string[]; a: string; cites: string[] }> = {
  sql: {
    q: 'Which region grew fastest in Q3?',
    steps: ['Mapped “revenue” to orders.total − refunds', 'Ran a read-only query · 4 rows · 412 ms'],
    a: 'The North grew fastest: +22.7% quarter over quarter, from $410K to $503K.',
    cites: ['orders · prod-analytics'],
  },
  docs: {
    q: 'What does our refund policy say about late returns?',
    steps: ['Searched 12 indexed documents', 'Found 2 matching passages'],
    a: 'Returns are accepted within 30 days of delivery. After that, only store credit is offered, at a manager’s discretion.',
    cites: ['Refund Policy v3.pdf · p.4', 'Ops memo · Nov 14'],
  },
  hybrid: {
    q: 'What’s driving our revenue?',
    steps: ['Mapped “revenue” to the business glossary', 'Queried orders by region · 412 ms', 'Searched documents for related launches'],
    a: 'Repeat orders in the North grew 23% after the September loyalty launch — most of this quarter’s growth.',
    cites: ['orders · SQL', 'Loyalty brief.pdf · p.2'],
  },
};

const TICK_MS = 65;
const CHARS_PER_TICK = 3;
const THINK_TICKS = -18;
const ROTATE_AFTER_TICKS = 92;
const DONE = 9999;

/**
 * SQL / Documents / Hybrid demo. Types each answer out and auto-rotates
 * through the modes until the visitor picks one. In still mode the full
 * answer renders immediately. The typed text is hidden from assistive tech;
 * a visually hidden copy carries the full answer instead.
 */
interface DemoState { mode: Mode; ch: number; wait: number; picked: boolean }
type DemoAction = { type: 'tick' } | { type: 'pick'; mode: Mode; still: boolean } | { type: 'still' };

function demoReducer(state: DemoState, action: DemoAction): DemoState {
  switch (action.type) {
    case 'still':
      return { ...state, ch: DONE };
    case 'pick':
      return { mode: action.mode, ch: action.still ? DONE : -24, wait: 0, picked: true };
    case 'tick': {
      if (state.ch < CHATS[state.mode].a.length) return { ...state, ch: state.ch + CHARS_PER_TICK };
      if (state.picked) return state;
      if (state.wait + 1 > ROTATE_AFTER_TICKS) {
        return { ...state, mode: ORDER[(ORDER.indexOf(state.mode) + 1) % ORDER.length], ch: THINK_TICKS, wait: 0 };
      }
      return { ...state, wait: state.wait + 1 };
    }
  }
}

export function ChatDemo({ still }: { still: boolean }) {
  const [{ mode, ch, picked }, dispatch] = useReducer(demoReducer, {
    mode: 'sql', ch: still ? DONE : THINK_TICKS, wait: 0, picked: false,
  });

  // The typewriter ticks every 40 ms, so it only runs while the demo is on screen.
  const rootRef = useRef<HTMLDivElement>(null);
  const inView = useInView(rootRef);

  useEffect(() => {
    if (still) {
      dispatch({ type: 'still' });
      return;
    }
    if (!inView) return;
    const id = window.setInterval(() => {
      if (typeof window === 'undefined') {
        clearInterval(id);
        return;
      }
      dispatch({ type: 'tick' });
    }, TICK_MS);
    return () => window.clearInterval(id);
  }, [still, inView]);

  const pick = (next: Mode) => dispatch({ type: 'pick', mode: next, still });

  const chat = CHATS[mode];
  const shown = Math.max(0, Math.min(chat.a.length, ch));
  const thinking = ch < 0;
  const typing = ch >= 0 && ch < chat.a.length;
  const done = ch >= chat.a.length;
  const status = thinking ? 'THINKING' : typing ? 'ANSWERING' : picked || still ? 'DONE' : 'AUTO-DEMO';

  return (
    <div ref={rootRef} className="lx-chat">
      <div className="lx-chat-bar" role="group" aria-label="Answer mode">
        {ORDER.map((m) => (
          <button key={m} type="button" className="lx-chat-tab lx-mono" aria-pressed={m === mode} onClick={() => pick(m)}>
            {LABELS[m]}
          </button>
        ))}
        <span className="lx-chat-status lx-mono" aria-hidden="true">{status} · SAMPLE DATA</span>
      </div>
      <div className="lx-chat-body">
        <span className="lx-chat-q">{chat.q}</span>
        {chat.steps.map((s, i) => (
          <div key={`${mode}-${s}`} className="lx-chat-step lx-mono lx-line-in" style={{ animationDelay: `${(i * 0.35).toFixed(2)}s` }}>
            <b>✓</b> {s}
          </div>
        ))}
        {thinking && (
          <div className="lx-dots" aria-hidden="true"><span /><span /><span /></div>
        )}
        {!thinking && (
          <div className="lx-chat-a" aria-hidden="true">
            {chat.a.slice(0, shown)}
            {typing && <span className="lx-caret">▍</span>}
          </div>
        )}
        <p className="lx-sr" aria-live="polite">{done ? chat.a : ''}</p>
        {done && (
          <div className="lx-cites lx-line-in">
            {chat.cites.map((c) => <span key={c} className="lx-cite lx-mono">{c}</span>)}
          </div>
        )}
      </div>
    </div>
  );
}
