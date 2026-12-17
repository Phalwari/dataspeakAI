import { useRef, useState, type MouseEvent, type ReactNode } from 'react';

interface TiltFeatureCard3DProps {
  still: boolean;
  className?: string;
  children: ReactNode;
}

/**
 * GPU-composited pointer-tracking 3D tilt card with directional specular sheen.
 * Automatically disables tilt on reduced-motion / pause mode or coarse touch pointers.
 */
export function TiltFeatureCard3D({
  still,
  className = '',
  children,
}: TiltFeatureCard3DProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, sx: 50, sy: 50, active: false });

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    if (still) return;
    if (
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(pointer: coarse)').matches
    ) {
      return;
    }
    const el = cardRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = (e.clientX - rect.left) / rect.width;
    const ny = (e.clientY - rect.top) / rect.height;
    const ry = (nx - 0.5) * 10; // ±5 deg
    const rx = (0.5 - ny) * 10; // ±5 deg
    setTilt({
      rx,
      ry,
      sx: Math.round(nx * 100),
      sy: Math.round(ny * 100),
      active: true,
    });
  };

  const handleLeave = () => {
    setTilt({ rx: 0, ry: 0, sx: 50, sy: 50, active: false });
  };

  return (
    <div
      ref={cardRef}
      className={`lx-feat-tilt${tilt.active ? ' is-tilted' : ''} ${className}`.trim()}
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
      style={
        still
          ? undefined
          : ({
              ['--tilt-rx' as string]: `${tilt.rx.toFixed(2)}deg`,
              ['--tilt-ry' as string]: `${tilt.ry.toFixed(2)}deg`,
              ['--sheen-x' as string]: `${tilt.sx}%`,
              ['--sheen-y' as string]: `${tilt.sy}%`,
            } as React.CSSProperties)
      }
    >
      {children}
    </div>
  );
}
