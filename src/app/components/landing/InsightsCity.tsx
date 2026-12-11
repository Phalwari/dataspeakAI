import { useEffect, useRef, useState } from 'react';

/** Illustrative KPI targets for the landing demo — labelled "Sample data · illustrative". */
const TARGET = { revenueM: 1.42, orders: 9814, growthPct: 12 };
const STEPS = 40;
const STEP_MS = 30;

const HEIGHTS = [80, 160, 60, 210, 130, 190, 70, 150, 180, 90, 230, 70, 140, 60, 170, 120];
const BARS = HEIGHTS.map((h, i) => ({
  x: 26 + (i % 4) * 88,
  y: 26 + Math.floor(i / 4) * 88,
  h,
  delay: -((i * 0.41) % 4.4),
  tone: (i * 7) % 3 === 0 ? 'lx-n2' : 'lx-n1',
}));

/** Count-up KPI row; starts when it scrolls into view, or settles at once in still mode. */
export function InsightKpis({ still }: { still: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState(still ? 1 : 0);

  useEffect(() => {
    if (still) {
      setProgress(1);
      return;
    }
    const el = ref.current;
    let timer: number | undefined;
    const run = () => {
      window.clearInterval(timer);
      let k = 0;
      timer = window.setInterval(() => {
        k += 1;
        setProgress(Math.min(1, k / STEPS));
        if (k >= STEPS) window.clearInterval(timer);
      }, STEP_MS);
    };
    if (!el || typeof IntersectionObserver === 'undefined') {
      run();
      return () => window.clearInterval(timer);
    }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        run();
        io.disconnect();
      }
    }, { threshold: 0.4 });
    io.observe(el);
    return () => {
      io.disconnect();
      window.clearInterval(timer);
    };
  }, [still]);

  const e = 1 - Math.pow(1 - progress, 3);
  const values = {
    revenue: `$${(TARGET.revenueM * e).toFixed(2)}M`,
    orders: Math.round(TARGET.orders * e).toLocaleString('en-US'),
    growth: `+${Math.round(TARGET.growthPct * e)}%`,
  };

  return (
    <div ref={ref} className="lx-kpis">
      <div className="lx-kpi"><span className="lx-mono">REVENUE</span><div>{values.revenue}</div></div>
      <div className="lx-kpi"><span className="lx-mono">ORDERS</span><div>{values.orders}</div></div>
      <div className="lx-kpi lx-kpi-hot"><span className="lx-mono">GROWTH</span><div>{values.growth}</div></div>
    </div>
  );
}

/** Decorative isometric "bar city". */
export function InsightsCity() {
  return (
    <div className="lx-city-stage" aria-hidden="true">
      <div className="lx-city">
        <div className="lx-laser" />
        {BARS.map((b, i) => (
          <div key={i} className={`lx-bar ${b.tone}`} style={{ left: b.x, top: b.y, animationDelay: `${b.delay.toFixed(2)}s` }}>
            <i className="lx-ft" style={{ transform: `translateZ(${b.h}px)` }} />
            <i className="lx-ff" style={{ height: b.h, transform: 'rotateX(90deg)' }} />
            <i className="lx-fr" style={{ width: b.h, transform: 'rotateY(-90deg)' }} />
          </div>
        ))}
      </div>
    </div>
  );
}
