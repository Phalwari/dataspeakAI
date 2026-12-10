import { useState, useRef } from "react";
import { Link } from "react-router";
import { Mail, ShieldCheck, KeyRound, Loader2, CheckCircle2 } from "lucide-react";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { AuthShell } from "../components/AuthShell";
import { useResendCooldown } from "../components/auth/useResendCooldown";
import { API_BASE_URL } from "../config/api";

export function ForgotPasswordPage() {
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const [resendMessage, setResendMessage] = useState("");

  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const cooldown = useResendCooldown();

  const handleResendOTP = async () => {
    setIsResending(true);
    setError("");
    setResendMessage("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/forgot-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (response.ok) {
        setResendMessage("Verification code resent successfully.");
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

  const handleSendOTP = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/forgot-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (response.ok) {
        setStep(2);
        cooldown.start();
      } else {
        const data = await response.json();
        setError(data.detail || "Failed to send code. Please try again.");
      }
    } catch {
      setError("Connection error. Please try again later.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleVerifyOTP = async (e: React.FormEvent) => {
    e.preventDefault();
    const otpCode = otp.join("");
    if (otpCode.length < 6) {
      setError("Please enter the full 6-digit code.");
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/verify-otp`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, otp_code: otpCode }),
      });
      if (response.ok) {
        setStep(3);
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

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, otp_code: otp.join(""), new_password: newPassword }),
      });
      if (response.ok) {
        setSuccess(true);
      } else {
        const data = await response.json();
        setError(data.detail || "Failed to reset password.");
      }
    } catch {
      setError("Connection error. Please try again later.");
    } finally {
      setIsLoading(false);
    }
  };

  if (success) {
    return (
      <AuthShell
        variant="recover"
        title="Password reset"
        subtitle="Your password has been updated successfully."
      >
        <div className="text-center space-y-5">
          <div className="mx-auto w-14 h-14 rounded-full bg-success/10 text-success flex items-center justify-center">
            <CheckCircle2 className="w-7 h-7" />
          </div>
          <p className="text-sm text-muted-foreground">
            You can now sign in with your new password.
          </p>
          <Button asChild className="w-full h-10">
            <Link to="/login">Go to log in</Link>
          </Button>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      variant="recover"
      title={
        step === 1
          ? "Forgot password?"
          : step === 2
          ? "Enter verification code"
          : "Set new password"
      }
      subtitle={
        step === 1
          ? "Enter your work email and we’ll send a 6-digit code to reset it."
          : step === 2
          ? `We sent a 6-digit code to ${email}`
          : "Choose a strong new password for your account."
      }
    >
      {error && (
        <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
          {error}
        </div>
      )}

      {step === 1 && (
        <form onSubmit={handleSendOTP} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="email" className="text-subtle-foreground">Work email</Label>
            <div className="relative">
              <Mail className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
              <Input
                id="email"
                type="email"
                placeholder="you@company.com"
                className="pl-10"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
          </div>
          <Button type="submit" className="w-full h-[50px] text-[15px]" disabled={isLoading}>
            {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Send reset code"}
          </Button>
        </form>
      )}

      {step === 2 && (
        <form onSubmit={handleVerifyOTP} className="space-y-6">
          {resendMessage && (
            <div role="status" className="p-3 rounded-lg bg-success/10 border border-success/30 text-success text-sm">
              {resendMessage}
            </div>
          )}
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

          <div className="space-y-3">
            <Button type="submit" className="w-full h-[50px] text-[15px]" disabled={isLoading}>
              {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Verify and continue"}
            </Button>
          </div>

          <p className="m-0 flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
            Didn’t get it?
            <button
              type="button"
              onClick={handleResendOTP}
              disabled={isResending || cooldown.remaining > 0}
              className="inline-flex items-center gap-1.5 font-medium text-primary hover:underline disabled:cursor-not-allowed disabled:text-muted-foreground disabled:no-underline"
            >
              {isResending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {cooldown.remaining > 0 ? <span className="tabular-nums">Resend in {cooldown.label}</span> : "Resend code"}
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => setStep(1)}
              className="font-medium text-primary hover:underline"
            >
              Change email
            </button>
          </p>
        </form>
      )}

      {step === 3 && (
        <form onSubmit={handleResetPassword} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="newPassword" className="text-subtle-foreground">New password</Label>
            <div className="relative">
              <KeyRound className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
              <Input
                id="newPassword"
                type="password"
                placeholder="••••••••"
                className="pl-10"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
            </div>
          </div>
          <div className="space-y-2">
            <Label htmlFor="confirmPassword" className="text-subtle-foreground">Confirm password</Label>
            <div className="relative">
              <ShieldCheck className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
              <Input
                id="confirmPassword"
                type="password"
                placeholder="••••••••"
                className="pl-10"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
            </div>
          </div>
          <Button type="submit" className="w-full h-[50px] text-[15px]" disabled={isLoading}>
            {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Update password"}
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
