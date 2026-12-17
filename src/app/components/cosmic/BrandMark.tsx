import { cn } from "../ui/utils";

/** The glowing orb + DataSpeakAI wordmark used across landing, auth and the app. */
export function BrandOrb({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block size-[22px] shrink-0 rounded-full shadow-[0_0_12px_rgb(56_189_248/45%)]",
        className,
      )}
      style={{ background: "radial-gradient(circle at 35% 30%, #E0F2FE, #38BDF8 32%, #0B7285 78%)" }}
    />
  );
}

export function BrandMark({ className, compact = false }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5 font-bold tracking-tight text-[18px]", className)}>
      <BrandOrb />
      {!compact && <span>DataSpeakAI</span>}
    </span>
  );
}
