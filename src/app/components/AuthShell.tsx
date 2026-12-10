import { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowLeft } from "lucide-react";
import { BrandMark } from "./cosmic";
import "./auth/auth.css";

/**
 * Which brand panel sits beside the form.
 * - `login`: "Your data. Right where you left it." with the planet.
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

function Planet() {
  return (
    <div className="auth-planet" aria-hidden="true">
      <div className="auth-planet-rings" />
      <div className="auth-planet-body">
        <div className="auth-planet-surface" />
        <div className="auth-planet-light" />
        <div className="auth-planet-rim" />
      </div>
      <div className="auth-planet-orbit"><span /></div>
    </div>
  );
}

function BrandPanel({ variant }: { variant: "login" | "signup" }) {
  return (
    <section className="relative hidden lg:flex flex-1 basis-[560px] flex-col gap-8 px-14 py-9">
      <Link to="/" aria-label="DataSpeakAI home" className="self-start rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <BrandMark className="text-xl" />
      </Link>
      <div className="flex flex-1 flex-col justify-center gap-11">
        {variant === "login" ? (
          <>
            <div className="flex flex-col gap-4">
              <span className="mono text-xs tracking-[0.24em] text-primary">// WELCOME BACK</span>
              <p className="m-0 text-[64px] font-bold leading-[0.95] tracking-[-0.045em]">
                Your data.
                <br />
                <span className="auth-glow-text">Right where you left it.</span>
              </p>
              <p className="m-0 max-w-[440px] text-[17px] leading-relaxed text-subtle-foreground">
                Pick up your conversations, saved analyses and alerts across every database and document you’ve connected.
              </p>
            </div>
            <div className="mt-5 self-center"><Planet /></div>
          </>
        ) : (
          <>
            <div className="flex flex-col gap-4">
              <span className="mono text-xs tracking-[0.24em] text-primary">// THREE STEPS. ONE BIG LEAP.</span>
              <p className="m-0 text-[64px] font-bold leading-[0.95] tracking-[-0.045em]">
                Make your
                <br />
                <span className="auth-glow-text">first move.</span>
              </p>
            </div>
            <ol className="m-0 flex max-w-[460px] list-none flex-col gap-3 p-0">
              {SIGNUP_STEPS.map(([n, title, body]) => (
                <li key={n} className="flex gap-4 rounded-xl border border-border bg-card/70 p-5">
                  <span className="mono text-sm text-primary">{n}</span>
                  <span className="flex flex-col gap-1">
                    <b className="text-lg">{title}</b>
                    <span className="text-sm text-subtle-foreground">{body}</span>
                  </span>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
      <span className="mono text-[11px] text-muted-foreground">
        {variant === "login" ? TRUST_STRIP : "NO TESTIMONIALS. JUST YOUR DATA."}
      </span>
    </section>
  );
}

function FormCard({ title, subtitle, children, footer }: Omit<AuthShellProps, "variant">) {
  return (
    <div className="w-full max-w-[420px] space-y-5">
      <div className="space-y-5 rounded-[14px] border border-border bg-card p-7 text-card-foreground shadow-[0_40px_120px_rgba(0,0,0,.6),0_0_0_1px_rgba(61,245,255,.04)] sm:p-9">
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

/** Always-dark split auth layout (Direction C · Calm Cosmic). */
export function AuthShell({ title, subtitle, children, footer, variant = "login" }: AuthShellProps) {
  const backdrop = (
    <div aria-hidden="true">
      <div className="cosmic-stars absolute inset-0" style={{ opacity: 0.5 }} />
      <div
        className="pointer-events-none absolute -left-[200px] -top-[200px] h-[700px] w-[900px] rounded-full"
        style={{ background: "radial-gradient(closest-side, rgba(90,50,200,.35), transparent)" }}
      />
    </div>
  );

  if (variant === "recover") {
    return (
      <div className="dark cosmic auth-root flex flex-col bg-[#02030A] text-foreground">
        {backdrop}
        <header className="relative mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-6 sm:px-10">
          <Link to="/" aria-label="DataSpeakAI home" className="rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <BrandMark className="text-xl" />
          </Link>
          <Link to="/login" className="inline-flex items-center gap-1.5 text-sm text-subtle-foreground hover:text-primary">
            <ArrowLeft className="size-4" aria-hidden="true" />
            Back to log in
          </Link>
        </header>
        <main className="relative flex flex-1 flex-col items-center justify-center gap-6 px-4 pb-16 pt-4">
          <span className="mono text-xs tracking-[0.24em] text-primary">// ACCOUNT RECOVERY &amp; VERIFICATION</span>
          <FormCard title={title} subtitle={subtitle} footer={footer}>{children}</FormCard>
        </main>
      </div>
    );
  }

  return (
    <div className="dark cosmic auth-root flex flex-wrap bg-[#02030A] text-foreground">
      {backdrop}
      <BrandPanel variant={variant} />
      <main className="relative flex flex-1 basis-[520px] flex-col items-center justify-center gap-8 border-border/60 bg-[rgba(5,7,20,.6)] px-4 py-9 sm:px-14 lg:border-l">
        <Link to="/" aria-label="DataSpeakAI home" className="self-start rounded-md text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden">
          <BrandMark className="text-xl" />
        </Link>
        <FormCard title={title} subtitle={subtitle} footer={footer}>{children}</FormCard>
      </main>
    </div>
  );
}
