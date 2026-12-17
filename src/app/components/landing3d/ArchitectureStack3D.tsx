import { useState } from 'react';
import { Database, Layers, ShieldCheck } from 'lucide-react';

const PLANES = [
  {
    id: 'sources',
    step: 'LAYER 01',
    title: 'Connected Sources',
    detail: 'PostgreSQL, MySQL, MongoDB, SQLite, Shopify, PDF & CSV/Excel',
    icon: Database,
  },
  {
    id: 'semantic',
    step: 'LAYER 02',
    title: 'Semantic Schema & Vector Graph',
    detail: 'ERD relationships, business glossary definitions & hybrid FAISS+BM25 index',
    icon: Layers,
  },
  {
    id: 'verified',
    step: 'LAYER 03',
    title: 'Verified Grounded Answers',
    detail: 'Read-only SQL with row caps + Dual-Grounding citation verification',
    icon: ShieldCheck,
  },
] as const;

/**
 * 3-plane isometric hybrid engine stack that expands along the Z/Y axis
 * on hover/focus, or sits cleanly separated in reduced-motion mode.
 */
export function ArchitectureStack3D({ still }: { still: boolean }) {
  const [active, setActive] = useState<string>('semantic');

  return (
    <div
      className={`lx-arch-stack${still ? ' is-still' : ''}`}
      role="region"
      aria-label="Hybrid architecture layers"
    >
      <div className="lx-arch-planes">
        {PLANES.map((plane, idx) => {
          const Icon = plane.icon;
          const isActive = active === plane.id;
          return (
            <button
              key={plane.id}
              type="button"
              className={`lx-arch-plane${isActive ? ' is-active' : ''}`}
              style={{ ['--plane-idx' as string]: idx }}
              onMouseEnter={() => setActive(plane.id)}
              onFocus={() => setActive(plane.id)}
              onClick={() => setActive(plane.id)}
              aria-pressed={isActive}
            >
              <span className="lx-arch-step lx-mono">{plane.step}</span>
              <span className="lx-arch-title">
                <Icon size={16} aria-hidden="true" />
                <span>{plane.title}</span>
              </span>
              <span className="lx-arch-detail">{plane.detail}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
