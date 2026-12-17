import {
  Component,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ErrorInfo,
  type ReactNode,
} from 'react';

export function isLanding3DEnabled(): boolean {
  return import.meta.env.VITE_LANDING_3D_ENABLED !== 'false';
}

export function canUseWebGL(): boolean {
  if (typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
    return Boolean(gl);
  } catch {
    return false;
  }
}

interface BoundaryProps {
  fallback: ReactNode;
  children: ReactNode;
}

interface BoundaryState {
  hasError: boolean;
}

class WebGLBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { hasError: false };

  static getDerivedStateFromError(): BoundaryState {
    return { hasError: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Degrade silently to static 3D architectural SVG fallback
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

export interface WebGLStageContext {
  visible: boolean;
  dpr: number;
  onContextLost: () => void;
}

interface WebGLStageGuardProps {
  still: boolean;
  className?: string;
  fallback: ReactNode;
  children: (ctx: WebGLStageContext) => ReactNode;
}

/**
 * Guards lazy-loaded Three.js WebGL scenes with:
 * - VITE_LANDING_3D_ENABLED kill switch
 * - prefers-reduced-motion / user Pause toggle (`still`)
 * - IntersectionObserver `data-off="true"` offscreen rAF pause
 * - Device pixel ratio cap (`<= 2`)
 * - jsdom / headless `getContext === null` static fallback
 * - Runtime WebGL context loss & error-boundary fallback
 */
export function WebGLStageGuard({
  still,
  className,
  fallback,
  children,
}: WebGLStageGuardProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(true);
  const [contextLost, setContextLost] = useState(false);
  const [webglSupported] = useState(() => canUseWebGL());

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      (entries) => {
        const isIntersecting = entries.some((entry) => entry.isIntersecting);
        setVisible(isIntersecting);
      },
      { rootMargin: '200px 0px' },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const onContextLost = useCallback(() => {
    setContextLost(true);
  }, []);

  const dpr =
    typeof window !== 'undefined' ? Math.min(window.devicePixelRatio || 1, 2) : 1;

  const shouldRenderWebGL =
    isLanding3DEnabled() && !still && webglSupported && !contextLost;

  return (
    <div
      ref={containerRef}
      className={className}
      data-off={String(!visible)}
      data-webgl={shouldRenderWebGL ? 'active' : 'fallback'}
      aria-hidden="true"
    >
      {shouldRenderWebGL ? (
        <WebGLBoundary fallback={fallback}>
          <Suspense fallback={fallback}>
            {children({ visible, dpr, onContextLost })}
          </Suspense>
        </WebGLBoundary>
      ) : (
        fallback
      )}
    </div>
  );
}

/**
 * Zero-Three.js static architectural SVG/CSS fallback for reduced motion,
 * paused motion, WebGL-unavailable browsers, and jsdom tests.
 */
export function HeroDataLatticeFallback() {
  return (
    <div className="lx-lattice-fallback" aria-hidden="true">
      <svg
        viewBox="0 0 1200 760"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="lx-lattice-svg"
        preserveAspectRatio="xMidYMid slice"
      >
        <defs>
          <radialGradient id="lxCoreGlow" cx="50%" cy="48%" r="48%">
            <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.22" />
            <stop offset="45%" stopColor="#0B7285" stopOpacity="0.12" />
            <stop offset="100%" stopColor="#060911" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect width="1200" height="760" fill="url(#lxCoreGlow)" />
        <g stroke="#1E293B" strokeWidth="1" opacity="0.75">
          <ellipse cx="600" cy="370" rx="390" ry="135" transform="rotate(-12 600 370)" />
          <ellipse cx="600" cy="370" rx="290" ry="96" transform="rotate(14 600 370)" />
          <ellipse cx="600" cy="370" rx="190" ry="64" transform="rotate(-4 600 370)" />
        </g>
        <g stroke="#38BDF8" strokeOpacity="0.24" strokeWidth="1.2">
          <line x1="250" y1="305" x2="600" y2="370" />
          <line x1="355" y1="470" x2="600" y2="370" />
          <line x1="890" y1="260" x2="600" y2="370" />
          <line x1="940" y1="445" x2="600" y2="370" />
          <line x1="600" y1="165" x2="600" y2="370" />
          <line x1="250" y1="305" x2="600" y2="165" />
          <line x1="890" y1="260" x2="600" y2="165" />
        </g>
        <g stroke="#7DD3FC" strokeOpacity="0.45" strokeWidth="1.2">
          <polygon points="600,255 696,315 696,425 600,485 504,425 504,315" fill="#0B7285" fillOpacity="0.14" />
          <polygon points="600,295 660,332 660,408 600,445 540,408 540,332" fill="#38BDF8" fillOpacity="0.08" />
        </g>
        <g fill="#7DD3FC">
          <circle cx="250" cy="305" r="4" />
          <circle cx="355" cy="470" r="3.5" />
          <circle cx="890" cy="260" r="4" />
          <circle cx="940" cy="445" r="3.5" />
          <circle cx="600" cy="165" r="4.5" />
          <circle cx="600" cy="370" r="6" fill="#38BDF8" />
        </g>
      </svg>
    </div>
  );
}
