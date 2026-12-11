import type { ReactNode } from "react";
import { cn } from "../ui/utils";

/** Uppercase mono caption ("QUESTIONS ANSWERED · 7D"). */
export function Eyebrow({ children, className, accent = false }: { children: ReactNode; className?: string; accent?: boolean }) {
  return <span className={cn("eyebrow", accent && "text-primary", className)}>{children}</span>;
}
