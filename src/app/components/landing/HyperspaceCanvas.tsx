import { useEffect, useRef, type MutableRefObject } from 'react';

export interface PointerState {
  /** Pointer position relative to the canvas centre, -0.5..0.5. */
  x: number;
  y: number;
  /** Pointer position in canvas pixels. */
  px: number;
  py: number;
  /** Set when the pointer moved since the last frame. */
  moved: boolean;
}

export function createPointerState(): PointerState {
  return { x: 0, y: 0, px: -999, py: -999, moved: false };
}

interface Star { x: number; y: number; z: number; r: number; tw: number; c: string }
interface Spark { x: number; y: number; vx: number; vy: number; life: number }

const TINTS = ['255,255,255', '200,225,255', '255,236,210', '180,240,255'];
const STAR_COUNT = 420;
const WARP_FRAMES = 110;

/**
 * Hero starfield: a hyperspace warp intro that settles into a drifting,
 * twinkling field with constellation lines, pointer parallax, a pointer
 * particle trail and the occasional shooting star.
 *
 * `still` (pause toggle or prefers-reduced-motion) draws one settled frame and
 * stops. The loop also stops while the hero is off screen.
 */
export function HyperspaceCanvas({ still, pointer }: { still: boolean; pointer: MutableRefObject<PointerState> }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const cv = canvasRef.current;
    const ctx = cv?.getContext('2d');
    if (!cv || !ctx) return;

    let W = 0;
    let H = 0;
    let stars: Star[] = [];
    let bright: Star[] = [];
    let trail: Spark[] = [];
    let shoot: { x: number; y: number; l: number } | null = null;
    let t = still ? WARP_FRAMES : 0;
    let raf = 0;
    let visible = true;

    const seed = () => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      W = cv.clientWidth || 1440;
      H = cv.clientHeight || 1120;
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      stars = Array.from({ length: STAR_COUNT }, (_, i) => ({
        x: Math.random() * W,
        y: Math.random() * H,
        z: Math.random(),
        r: Math.random() * 1.3 + 0.2,
        tw: Math.random() * 6.28,
        c: TINTS[i % 4],
      }));
      bright = stars.filter((st) => st.z > 0.82).slice(0, 70);
    };

    const draw = () => {
      t += 1;
      ctx.clearRect(0, 0, W, H);
      const cx = W / 2;
      const cy = H * 0.42;
      const warp = still ? 0 : Math.max(0, 1 - t / WARP_FRAMES);
      const w2 = warp * warp;
      const p = pointer.current;
      const ox = p.x * 30;
      const oy = p.y * 20;

      for (const st of stars) {
        const x = st.x + ox * st.z;
        const y = st.y + oy * st.z;
        if (w2 > 0.002) {
          const dx = x - cx;
          const dy = y - cy;
          ctx.strokeStyle = `rgba(${st.c},${0.25 + 0.6 * st.z})`;
          ctx.lineWidth = st.r * (0.6 + st.z);
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.lineTo(x - dx * w2 * 0.55, y - dy * w2 * 0.55);
          ctx.stroke();
        } else {
          const a = 0.35 + 0.65 * Math.abs(Math.sin(st.tw + t * 0.02 * (st.z + 0.2)));
          ctx.fillStyle = `rgba(${st.c},${a * (0.4 + st.z * 0.6)})`;
          ctx.beginPath();
          ctx.arc(x, y, st.r * (0.6 + st.z), 0, Math.PI * 2);
          ctx.fill();
        }
        if (!still) {
          st.x += 0.04 * st.z;
          if (st.x > W) st.x = 0;
        }
      }

      if (warp < 0.3) {
        ctx.lineWidth = 0.6;
        const fade = Math.min(1, (0.3 - warp) / 0.3);
        for (let i = 0; i < bright.length; i++) {
          for (let j = i + 1; j < bright.length; j++) {
            const a = bright[i];
            const b = bright[j];
            const d = Math.hypot(a.x - b.x, a.y - b.y);
            if (d < 150) {
              ctx.strokeStyle = `rgba(61,245,255,${0.18 * fade * (1 - d / 150)})`;
              ctx.beginPath();
              ctx.moveTo(a.x + ox * a.z, a.y + oy * a.z);
              ctx.lineTo(b.x + ox * b.z, b.y + oy * b.z);
              ctx.stroke();
            }
          }
        }
      }

      if (still) return;

      if (p.moved) {
        p.moved = false;
        for (let k = 0; k < 3; k++) {
          trail.push({ x: p.px, y: p.py, vx: (Math.random() - 0.5) * 1.6, vy: (Math.random() - 0.5) * 1.6 - 0.4, life: 1 });
        }
        if (trail.length > 140) trail.splice(0, trail.length - 140);
      }
      for (const sp of trail) {
        sp.x += sp.vx;
        sp.y += sp.vy;
        sp.life -= 0.025;
        if (sp.life > 0) {
          ctx.fillStyle = `rgba(${sp.life > 0.5 ? '200,252,255' : '195,155,255'},${sp.life})`;
          ctx.beginPath();
          ctx.arc(sp.x, sp.y, 2.2 * sp.life + 0.3, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      trail = trail.filter((sp) => sp.life > 0);

      if (!shoot && warp === 0 && t % 200 === 0) shoot = { x: Math.random() * W * 0.7, y: Math.random() * H * 0.3, l: 0 };
      if (shoot) {
        shoot.l += 1;
        const len = 130;
        const x = shoot.x + shoot.l * 10;
        const y = shoot.y + shoot.l * 4.4;
        const g = ctx.createLinearGradient(x - len, y - len * 0.44, x, y);
        g.addColorStop(0, 'rgba(255,255,255,0)');
        g.addColorStop(1, 'rgba(255,255,255,.95)');
        ctx.strokeStyle = g;
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(x - len, y - len * 0.44);
        ctx.lineTo(x, y);
        ctx.stroke();
        if (shoot.l > 60) shoot = null;
      }

      if (visible) raf = requestAnimationFrame(draw);
    };

    const restart = () => {
      cancelAnimationFrame(raf);
      raf = 0;
      draw();
    };

    seed();
    draw();

    const resize = new ResizeObserver(() => {
      if (cv.clientWidth === W && cv.clientHeight === H) return;
      seed();
      if (still || !raf) draw();
    });
    resize.observe(cv);

    let io: IntersectionObserver | undefined;
    if (!still && typeof IntersectionObserver !== 'undefined') {
      io = new IntersectionObserver(([entry]) => {
        const wasVisible = visible;
        visible = entry.isIntersecting;
        if (visible && !wasVisible) restart();
      });
      io.observe(cv);
    }

    return () => {
      cancelAnimationFrame(raf);
      resize.disconnect();
      io?.disconnect();
    };
  }, [still, pointer]);

  return <canvas ref={canvasRef} className="lx-canvas" aria-hidden="true" />;
}
