import { cn } from "../ui/utils";

/** Decorative static starfield + nebula glow for cosmic surfaces. */
export function Starfield({ className, nebula = true }: { className?: string; nebula?: boolean }) {
  return (
    <div aria-hidden="true" className={cn("pointer-events-none absolute inset-0 overflow-hidden", className)}>
      <div className="cosmic-stars absolute inset-0" />
      {nebula && (
        <div className="cosmic-nebula" style={{ right: -200, top: -240, width: 700, height: 520 }} />
      )}
    </div>
  );
}
