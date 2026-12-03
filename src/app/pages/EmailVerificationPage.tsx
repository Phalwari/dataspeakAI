import { useState, useRef, useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ArrowLeft, CheckCircle2, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "../components/ui/button";
import { AuthShell } from "../components/AuthShell";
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
        title="Email Verified"
        subtitle="Your account is now active."
      >
        <div className="text-center space-y-5">
          <div className="mx-auto w-14 h-14 rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
            <CheckCircle2 className="w-7 h-7" />
          </div>
          <p className="text-sm text-muted-foreground">
            Redirecting you to sign in to DataSpeakAI...
          </p>
          <Button asChild className="w-full h-10">
            <Link to="/login">Go to Login Now</Link>
          </Button>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Check your email"
      subtitle={emailParam ? `We sent a 6-digit code to ${emailParam}` : "Enter your 6-digit verification code"}
      footer={
        <Link to="/login" className="inline-flex items-center gap-1.5 text-muted-foreground hover:text-primary transition-colors">
          <ArrowLeft className="w-4 h-4" />
          Back to Login
        </Link>
      }
    >
      {error && (
        <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-400 text-sm">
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
              className="h-12 text-center text-lg font-semibold tabular-nums rounded-lg border border-border bg-background text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring transition-colors"
            />
          ))}
        </div>

        <Button type="submit" className="w-full h-10" disabled={isLoading}>
          {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Verify & Continue"}
        </Button>
      </form>

      <div className="space-y-3 pt-2 border-t border-border">
        <div className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground">
          <ShieldCheck className="w-3.5 h-3.5" />
          <span>Secure verification</span>
        </div>
        <Button
          type="button"
          variant="outline"
          className="w-full h-10"
          onClick={handleResend}
          disabled={isResending}
        >
          {isResending ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
          Resend Code
        </Button>
      </div>
    </AuthShell>
  );
}
