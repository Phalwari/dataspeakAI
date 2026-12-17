import type { CSSProperties } from 'react';

/** Orbital data streams in #connect: [path, stroke]. All converge on the core at (620,340). */
const ORBIT_STREAMS: [string, string][] = [
  ['M90 120 C 370 120, 450 340, 620 340', '#38BDF8'],
  ['M55 310 C 320 310, 440 350, 620 340', '#0B7285'],
  ['M140 490 C 380 490, 460 350, 620 340', '#7DD3FC'],
  ['M1150 120 C 870 120, 790 340, 620 340', '#0B7285'],
  ['M1185 310 C 920 310, 800 350, 620 340', '#38BDF8'],
  ['M1100 490 C 860 490, 780 350, 620 340', '#7DD3FC'],
  ['M620 570 C 655 505, 585 420, 620 340', '#38BDF8'],
];

const PACKET_BEGIN = ['-0.0s', '-0.4s', '-0.7s', '-1.1s', '-1.5s', '-1.9s', '-2.2s'];

/** Source labels around the 3D orbital hub: [label, logo under /assets/landing/, position]. */
export const ORBIT_TAGS: [string, string, CSSProperties][] = [
  ['POSTGRESQL', 'postgresql.svg', { left: 30, top: 96 }],
  ['MYSQL', 'mysql.svg', { left: 8, top: 286 }],
  ['MONGODB', 'mongodb.svg', { left: 92, top: 468 }],
  ['PDF', 'pdf.svg', { right: 30, top: 96 }],
  ['CSV · EXCEL', 'microsoft-excel.svg', { right: 8, top: 286 }],
  ['SQLITE', 'sqlite.svg', { right: 74, top: 468 }],
  ['SHOPIFY', 'shopify.svg', { left: '50%', top: 572, transform: 'translateX(-50%)' }],
];

/**
 * Depth-sorted 3D orbital rings & travelling data packets for #connect,
 * replacing the flat 2D planet SVG. Preserves .lx-orbit-wrap label clearance
 * across desktop/tablet and renders a clean mobile source pill grid <= 720px.
 */
export function ConnectorOrbit3D({ still }: { still: boolean }) {
  return (
    <>
      <div className="lx-orbit-wrap">
        <div className="lx-orbit-stage" aria-hidden="true">
          <svg width="1240" height="620" viewBox="0 0 1240 620">
            <g fill="none" strokeWidth="1.5">
              {ORBIT_STREAMS.map(([d, stroke]) => (
                <path key={d} className="lx-stream" d={d} stroke={stroke} />
              ))}
            </g>
            {!still && (
              <g>
                {ORBIT_STREAMS.map(([d], i) => (
                  <circle
                    key={d}
                    r="3.5"
                    fill={i % 2 ? '#BAE6FD' : '#38BDF8'}
                    opacity="0.95"
                  >
                    <animateMotion
                      dur="2.4s"
                      begin={PACKET_BEGIN[i]}
                      repeatCount="indefinite"
                      path={d}
                    />
                  </circle>
                ))}
              </g>
            )}
          </svg>

          <div className="lx-planet-wrap">
            <div className="lx-sys">
              <div className="lx-rings" />
              <div className="lx-ringsheen" />
              <div className="lx-core-sphere">
                <div className="lx-core-lattice" />
                <div className="lx-core-light" />
                <div className="lx-core-rim" />
              </div>
              <div className="lx-orbit lx-oa">
                <div style={{ border: '1px solid rgba(56, 189, 248, 0.35)' }}>
                  <span
                    style={{
                      left: '50%',
                      top: -10,
                      width: 20,
                      height: 20,
                      background:
                        'radial-gradient(circle at 35% 30%, #E0F2FE, #38BDF8 55%, #0B7285)',
                    }}
                  />
                </div>
              </div>
              <div className="lx-orbit lx-oc">
                <div style={{ border: '1px solid rgba(148, 163, 184, 0.22)' }}>
                  <span
                    style={{
                      right: '12%',
                      top: '10%',
                      width: 12,
                      height: 12,
                      background:
                        'radial-gradient(circle at 35% 30%, #F1F5F9, #94A3B8 55%, #1E293B)',
                    }}
                  />
                </div>
              </div>
              <div className="lx-orbit lx-ob">
                <div style={{ border: '1px dashed rgba(125, 211, 252, 0.35)' }}>
                  <span
                    style={{
                      left: -8,
                      top: '50%',
                      width: 16,
                      height: 16,
                      background:
                        'radial-gradient(circle at 35% 30%, #BAE6FD, #0B7285 55%, #082F49)',
                    }}
                  />
                </div>
              </div>
            </div>
          </div>

          {ORBIT_TAGS.map(([label, logo, pos]) => (
            <span key={label} className="lx-source-tag lx-mono" style={pos}>
              <span className="lx-tag-logo">
                <img src={`/assets/landing/${logo}`} alt="" width={21} height={21} />
              </span>
              {label}
            </span>
          ))}
        </div>
      </div>

      {/* Mobile-only wrapped source pill list so tags remain visible <= 720px */}
      <div className="lx-mobile-sources" aria-hidden="true">
        {ORBIT_TAGS.map(([label, logo]) => (
          <span key={label} className="lx-source-tag lx-mono">
            <span className="lx-tag-logo">
              <img src={`/assets/landing/${logo}`} alt="" width={18} height={18} />
            </span>
            {label}
          </span>
        ))}
      </div>
    </>
  );
}
