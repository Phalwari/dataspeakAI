/** Tiny trend line for stat cards. Renders nothing for fewer than two points. */
export function Sparkline({
  values,
  height = 32,
  className,
  color = "var(--primary)",
}: {
  values: number[];
  height?: number;
  className?: string;
  color?: string;
}) {
  const pts = values.filter((v) => Number.isFinite(v));
  if (pts.length < 2) return null;
  const min = Math.min(...pts);
  const max = Math.max(...pts);
  const span = max - min || 1;
  const step = 100 / (pts.length - 1);
  const d = pts
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(2)} ${(30 - ((v - min) / span) * 26).toFixed(2)}`)
    .join(" ");
  return (
    <svg
      width="100%"
      height={height}
      viewBox="0 0 100 32"
      preserveAspectRatio="none"
      aria-hidden="true"
      className={className}
    >
      <path d={d} fill="none" stroke={color} strokeWidth={1.6} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
