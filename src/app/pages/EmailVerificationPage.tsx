import { useState, useRef, useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { CheckCircle2, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "../components/ui/button";
import { AuthShell } from "../components/AuthShell";
import { useResendCooldown } from "../components/auth/useResendCooldown";
import { API_BASE_URL } from "../config/api";

export function EmailVerificationPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const emailParam = searchParams.get("email") || "";

  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const [isLoading, setIsLoading] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [message, setMessage] = useState("");

  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const cooldown = useResendCooldown(emailParam ? 60 : 0);

  const applyOtpDigits = (startIndex: number, raw: string) => {
    const digits = raw.replace(/\D/g, "");
    if (!digits) {
      const next = [...otp];
      next[startIndex] = "";
      setOtp(next);
      return;
    }
    const next = [...otp];
    digits.slice(0, 6 - startIndex).split("").forEach((char, offset) => {
      next[startIndex + offset] = char;
    });
    setOtp(next);
    const nextFocus = Math.min(startIndex + digits.length, 5);
    inputRefs.current[nextFocus]?.focus();
  };

  const handleOtpPaste = (index: number, e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData("text");
    applyOtpDigits(index, pasted);
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace" && !otp[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    const otpCode = otp.join("");
    if (otpCode.length < 6) {
      setError("Please enter the full 6-digit code.");
      return;
    }

    setIsLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/verify-email`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: emailParam, otp_code: otpCode }),
      });

      if (response.ok) {
        setSuccess(true);
        setTimeout(() => {
          navigate("/login");
        }, 3000);
      } else {
        const data = await response.json();
        setError(data.detail || "Invalid or expired verification code.");
      }
    } catch {
      setError("Connection error. Please try again later.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleResend = async () => {
    setIsResending(true);
    setError("");
    setMessage("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/resend-verification`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: emailParam }),
      });

      if (response.ok) {
        setMessage("Verification code resent successfully.");
        cooldown.start();
      } else {
        const data = await response.json();
        setError(data.detail || "Failed to resend code.");
      }
    } catch {
      setError("Connection error. Please try again later.");
    } finally {
      setIsResending(false);
    }
  };

  useEffect(() => {
    if (searchParams.get("auto_resend") === "true" && emailParam) {
      handleResend();
      const newParams = new URLSearchParams(searchParams);
      newParams.delete("auto_resend");
      navigate(`/verify-email?${newParams.toString()}`, { replace: true });
    }
  }, [searchParams, emailParam, navigate]);

  if (success) {
    return (
      <AuthShell
        variant="recover"
        title="Email verified"
        subtitle="Your account is now active."
      >
        <div className="text-center space-y-5">
          <div className="mx-auto w-14 h-14 rounded-full bg-success/10 text-success flex items-center justify-center">
            <CheckCircle2 className="w-7 h-7" />
          </div>
          <p className="text-sm text-muted-foreground">
            Redirecting you to sign in to DataSpeakAI...
          </p>
          <Button asChild className="w-full h-10">
            <Link to="/login">Go to log in now</Link>
          </Button>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      variant="recover"
      title="Verify your email"
      subtitle={
        emailParam ? (
          <>We sent a 6-digit code to <span className="font-medium text-foreground">{emailParam}</span>. You can paste it straight in.</>
        ) : (
          "Enter your 6-digit verification code."
        )
      }
    >
      {error && (
        <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="p-3 rounded-lg bg-success/10 border border-success/30 text-success text-sm">
          {message}
        </div>
      )}

      <form onSubmit={handleVerify} className="space-y-6">
        <div className="grid grid-cols-6 gap-2" role="group" aria-label="6-digit verification code">
          {otp.map((digit, index) => (
            <input
              key={index}
              ref={(el) => { inputRefs.current[index] = el; }}
              type="text"
              inputMode="numeric"
              aria-label={`Verification digit ${index + 1}`}
              value={digit}
              onPaste={(e) => handleOtpPaste(index, e)}
              onChange={(e) => applyOtpDigits(index, e.target.value)}
              onKeyDown={(e) => handleKeyDown(index, e)}
              className="h-14 min-w-0 rounded-[10px] border border-input bg-input-background text-center text-xl font-semibold tabular-nums text-foreground transition-colors focus-visible:border-primary focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/25"
            />
          ))}
        </div>

        <Button type="submit" className="w-full h-[50px] text-[15px]" disabled={isLoading}>
          {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Verify and continue"}
        </Button>
      </form>

      <div className="space-y-2 pt-1">
        <p className="m-0 flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
          Didn’t get it?
          <button
            type="button"
            onClick={handleResend}
            disabled={isResending || cooldown.remaining > 0 || !emailParam}
            className="inline-flex items-center gap-1.5 font-medium text-primary hover:underline disabled:cursor-not-allowed disabled:text-muted-foreground disabled:no-underline"
          >
            {isResending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {cooldown.remaining > 0 ? <span className="tabular-nums">Resend in {cooldown.label}</span> : "Resend code"}
          </button>
        </p>
        <p className="m-0 flex items-center justify-center gap-1.5 text-xs text-muted-foreground">
          <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
          Secure verification
        </p>
      </div>
    </AuthShell>
  );
}
