import { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowLeft, Database, FileText, ShieldCheck } from "lucide-react";
import { BrandMark } from "./cosmic";
import "./auth/auth.css";

/**
 * Which brand panel sits beside the form.
 * - `login`: "Your data. Right where you left it." with the Precision Data Instrument summary card.
 * - `signup`: the three-step "Make your first move." panel.
 * - `recover`: no side panel; a centered card under a "Back to log in" bar.
 */
export type AuthVariant = "login" | "signup" | "recover";

interface AuthShellProps {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  variant?: AuthVariant;
}

const TRUST_STRIP = "TENANT-ISOLATED · READ-ONLY QUERIES · ORIGIN-CHECKED WIDGET";

const SIGNUP_STEPS = [
  ["01", "Connect.", "Add a database, dataset or document."],
  ["02", "Explore.", "Ask a question. Generate insights. Follow the evidence."],
  ["03", "Share.", "Bring your team in, or put your assistant on your website."],
] as const;

function InstrumentReadout() {
  return (
    <div className="auth-instrument-panel rounded-2xl p-5 max-w-[460px] space-y-4" aria-hidden="true">
      <div className="flex items-center justify-between border-b border-border pb-3">
        <span className="mono text-xs uppercase tracking-[0.12em] text-muted-foreground">
          Runtime Guarantees
        </span>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-primary">
          <ShieldCheck className="w-3.5 h-3.5" />
          Tenant-Scoped
        </span>
      </div>
      <div className="grid grid-cols-2 gap-3 text-xs">
        <div className="rounded-xl border border-border bg-muted/60 p-3 space-y-1">
          <div className="flex items-center gap-1.5 font-medium text-foreground">
            <Database className="w-3.5 h-3.5 text-primary" />
            <span>NL-to-SQL</span>
          </div>
          <p className="text-muted-foreground m-0">Parameterized queries &amp; schema ERD</p>
        </div>
        <div className="rounded-xl border border-border bg-muted/60 p-3 space-y-1">
          <div className="flex items-center gap-1.5 font-medium text-foreground">
            <FileText className="w-3.5 h-3.5 text-primary" />
            <span>Hybrid RAG</span>
          </div>
          <p className="text-muted-foreground m-0">Grounded citations &amp; OCR extraction</p>
        </div>
      </div>
    </div>
  );
}

function BrandPanel({ variant }: { variant: "login" | "signup" }) {
  return (
    <section className="relative hidden lg:flex flex-1 basis-[560px] flex-col gap-8 px-14 py-9">
      <Link to="/" aria-label="DataSpeakAI home" className="self-start rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <BrandMark className="text-xl" />
      </Link>
      <div className="flex flex-1 flex-col justify-center gap-10">
        {variant === "login" ? (
          <>
            <div className="flex flex-col gap-4">
              <span className="mono text-xs tracking-[0.2em] text-primary">// WELCOME BACK</span>
              <p className="m-0 text-[56px] font-bold leading-[0.98] tracking-[-0.04em]">
                Your data.
                <br />
                <span className="auth-accent-text">Right where you left it.</span>
              </p>
              <p className="m-0 max-w-[440px] text-base leading-relaxed text-subtle-foreground">
                Pick up your conversations, saved analyses and alerts across every database and document you’ve connected.
              </p>
            </div>
            <InstrumentReadout />
          </>
        ) : (
          <>
            <div className="flex flex-col gap-4">
              <span className="mono text-xs tracking-[0.2em] text-primary">// THREE STEPS. ONE WORKSPACE.</span>
              <p className="m-0 text-[56px] font-bold leading-[0.98] tracking-[-0.04em]">
                Make your
                <br />
                <span className="auth-accent-text">first move.</span>
              </p>
            </div>
            <ol className="m-0 flex max-w-[460px] list-none flex-col gap-3 p-0">
              {SIGNUP_STEPS.map(([n, title, body]) => (
                <li key={n} className="flex gap-4 rounded-xl border border-border bg-card p-5">
                  <span className="mono text-sm text-primary tabular-nums">{n}</span>
                  <span className="flex flex-col gap-1">
                    <b className="text-base">{title}</b>
                    <span className="text-sm text-subtle-foreground">{body}</span>
                  </span>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
      <span className="mono text-xs text-muted-foreground">
        {variant === "login" ? TRUST_STRIP : "NO TESTIMONIALS. JUST YOUR DATA."}
      </span>
    </section>
  );
}

function FormCard({ title, subtitle, children, footer }: Omit<AuthShellProps, "variant">) {
  return (
    <div className="w-full min-w-0 max-w-[420px] space-y-5">
      <div className="space-y-5 rounded-[14px] border border-border bg-card p-5 text-card-foreground shadow-[0_24px_64px_rgba(0,0,0,0.45)] sm:p-9">
        <div className="space-y-1.5">
          <h1 className="m-0 text-[28px] font-bold tracking-tight">{title}</h1>
          {subtitle && <div className="text-sm text-subtle-foreground">{subtitle}</div>}
        </div>
        {children}
      </div>
      {footer && <div className="text-center text-sm text-subtle-foreground">{footer}</div>}
    </div>
  );
}

/** Forced-dark split auth layout (Precision Data Instrument dark stage). */
export function AuthShell({ title, subtitle, children, footer, variant = "login" }: AuthShellProps) {
  const backdrop = <div aria-hidden="true" className="auth-instrument-backdrop pointer-events-none absolute inset-0" />;

  if (variant === "recover") {
    return (
      <div className="dark auth-root flex flex-col bg-[#0A0D12] text-foreground">
        {backdrop}
        <header className="relative mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-6 sm:px-10">
          <Link to="/" aria-label="DataSpeakAI home" className="rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <BrandMark className="text-xl" />
          </Link>
          <Link to="/login" className="inline-flex items-center gap-1.5 text-sm text-subtle-foreground hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-md px-2 py-1">
            <ArrowLeft className="size-4" aria-hidden="true" />
            Back to log in
          </Link>
        </header>
        <main className="relative flex flex-1 flex-col items-center justify-center gap-6 px-4 pb-16 pt-4">
          <span className="mono text-xs tracking-[0.2em] text-primary">// ACCOUNT RECOVERY &amp; VERIFICATION</span>
          <FormCard title={title} subtitle={subtitle} footer={footer}>{children}</FormCard>
        </main>
      </div>
    );
  }

  return (
    <div className="dark auth-root flex flex-wrap bg-[#0A0D12] text-foreground">
      {backdrop}
      <BrandPanel variant={variant} />
      <main className="relative flex w-full min-w-0 flex-1 flex-col items-center justify-center gap-8 border-border bg-[#0D1117]/70 px-4 py-9 sm:px-14 lg:basis-[520px] lg:border-l">
        <Link to="/" aria-label="DataSpeakAI home" className="self-start rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden">
          <BrandMark className="text-xl" />
        </Link>
        <FormCard title={title} subtitle={subtitle} footer={footer}>{children}</FormCard>
      </main>
    </div>
  );
}
