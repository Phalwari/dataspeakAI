import { useRef } from 'react';
import { motion, useScroll, useTransform } from 'motion/react';
import { CheckCircle2, Database, FileText, TrendingUp } from 'lucide-react';

const BARS = [
  { label: 'Q1', val: 48, height: '42%' },
  { label: 'Q2', val: 64, height: '58%' },
  { label: 'Q3', val: 88, height: '82%' },
  { label: 'Q4', val: 96, height: '94%' },
] as const;

/**
 * Scroll-choreographed 3D workspace stage for #insights.
 * Pitches smoothly from isometric 3D depth into crisp alignment as the user
 * scrolls, while floating Z-layers (verified SQL, RAG citation, live KPIs)
 * separate cleanly. Renders flat and static when `still` is true.
 */
export function ProductStage3D({ still }: { still: boolean }) {
  const stageRef = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({
    target: stageRef,
    offset: ['start end', 'center center'],
  });

  const rotateX = useTransform(scrollYProgress, [0, 1], [15, 0]);
  const rotateY = useTransform(scrollYProgress, [0, 1], [-10, 0]);
  const scale = useTransform(scrollYProgress, [0, 1], [0.94, 1]);
  const layerOffset = useTransform(scrollYProgress, [0, 1], [26, 0]);

  return (
    <div ref={stageRef} className="lx-stage3d-wrap">
      <motion.div
        className="lx-stage3d-board"
        style={
          still
            ? undefined
            : {
                rotateX,
                rotateY,
                scale,
              }
        }
      >
        <div className="lx-stage3d-chrome">
          <span className="lx-stage3d-dots" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          <span className="lx-mono">workspace://prod-analytics · insights-v2</span>
          <span className="lx-stage3d-badge lx-mono">
            <CheckCircle2 size={12} aria-hidden="true" />
            GROUNDED
          </span>
        </div>

        <div className="lx-stage3d-grid">
          <motion.div
            className="lx-stage3d-card lx-stage3d-sql"
            style={still ? undefined : { y: layerOffset }}
          >
            <div className="lx-stage3d-card-head lx-mono">
              <Database size={13} aria-hidden="true" />
              <span>VERIFIED SQL · 412 MS</span>
            </div>
            <pre className="lx-mono">
              {`SELECT region,
  ROUND(SUM(total - refunds), 2) AS net_rev
FROM orders
WHERE quarter = 'Q3'
GROUP BY region
ORDER BY net_rev DESC;`}
            </pre>
          </motion.div>

          <div className="lx-stage3d-card lx-stage3d-chart">
            <div className="lx-stage3d-card-head lx-mono">
              <TrendingUp size={13} aria-hidden="true" />
              <span>NET REVENUE BY QUARTER</span>
            </div>
            <div className="lx-stage3d-bars" aria-hidden="true">
              {BARS.map((b) => (
                <div key={b.label} className="lx-stage3d-bar-col">
                  <div className="lx-stage3d-bar-track">
                    <span
                      className="lx-stage3d-bar-fill"
                      style={{ height: b.height }}
                    />
                  </div>
                  <span className="lx-mono">{b.label}</span>
                </div>
              ))}
            </div>
            <div className="lx-stage3d-stat-row">
              <span className="lx-mono">Q3→Q4 DELTA</span>
              <strong className="lx-tabular">+22.7%</strong>
            </div>
          </div>

          <motion.div
            className="lx-stage3d-card lx-stage3d-cite"
            style={still ? undefined : { y: layerOffset }}
          >
            <div className="lx-stage3d-card-head lx-mono">
              <FileText size={13} aria-hidden="true" />
              <span>DUAL-GROUNDING EVIDENCE</span>
            </div>
            <p>
              North region repeat orders rose 23% following the September
              loyalty rollout.
            </p>
            <div className="lx-stage3d-pills lx-mono">
              <span>orders · 4 rows</span>
              <span>Loyalty brief.pdf · p.2</span>
            </div>
          </motion.div>
        </div>
      </motion.div>
    </div>
  );
}
