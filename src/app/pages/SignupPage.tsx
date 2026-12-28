import { Link, useNavigate } from "react-router";
import { GithubIcon } from "../components/icons/GithubIcon";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Checkbox } from "../components/ui/checkbox";
import { AuthShell } from "../components/AuthShell";
import { PasswordInput } from "../components/auth/PasswordInput";
import { passwordStrength } from "../utils/passwordStrength";
import { useEffect, useState } from "react";
import { API_BASE_URL } from "../config/api";
import { captureFirstTouchFromWindow, getStoredFirstTouch } from "../utils/attribution";

export function SignupPage() {
  const navigate = useNavigate();

  const queryParams = new URLSearchParams(window.location.search);
  const inviteToken = queryParams.get("invite_token");

  const [fullName, setFullName] = useState("");
  const [company, setCompany] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    captureFirstTouchFromWindow();
  }, []);

  const handleGithubLogin = () => {
    const clientId = "Ov23liPRgons4RlFv7FU";
    window.location.href = `https://github.com/login/oauth/authorize?client_id=${clientId}&scope=user:email`;
  };

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");

    try {
      const payload: any = {
        email,
        password,
        full_name: fullName.trim(),
        attribution: inviteToken ? undefined : getStoredFirstTouch(),
      };

      if (inviteToken) {
        payload.invite_token = inviteToken;
      } else {
        payload.company_name = company;
      }

      const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || "Signup failed");
      }

      navigate(`/verify-email?email=${encodeURIComponent(email)}`);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsLoading(false);
    }
  };

  const strength = passwordStrength(password);
  const strengthTone = ["bg-border", "bg-destructive", "bg-warning", "bg-primary", "bg-success"][strength.level];

  return (
    <AuthShell
      variant="signup"
      title={inviteToken ? "Join your workspace" : "Create your account"}
      subtitle={
        <>
          {inviteToken ? "Accept your workspace invitation to get started. " : null}
          Already have one?{" "}
          <Link to="/login" className="font-medium text-primary hover:underline">
            Log in
          </Link>
        </>
      }
    >
      <Button
        variant="outline"
        className="w-full gap-2 h-12"
        onClick={handleGithubLogin}
        disabled={isLoading}
        type="button"
      >
        <GithubIcon className="w-[18px] h-[18px]" />
        Continue with GitHub
      </Button>

      <div className="flex items-center gap-3 text-xs text-muted-foreground" aria-hidden="true">
        <span className="h-px flex-1 bg-border" />
        <span className="mono">OR</span>
        <span className="h-px flex-1 bg-border" />
      </div>

      <form className="space-y-4" onSubmit={handleSignup}>
        {error && (
          <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
            {error}
          </div>
        )}
        <div className="space-y-2">
          <Label htmlFor="fullName" className="text-subtle-foreground">Full name</Label>
          <Input
            id="fullName"
            type="text"
            autoComplete="name"
            placeholder="Maya Chen"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            required
          />
        </div>

        {!inviteToken && (
          <div className="space-y-2">
            <Label htmlFor="company" className="text-subtle-foreground">Workspace name</Label>
            <Input
              id="company"
              type="text"
              autoComplete="organization"
              placeholder="Acme Inc."
              value={company}
              onChange={(e) => setCompany(e.target.value)}
              required
            />
          </div>
        )}

        <div className="space-y-2">
          <Label htmlFor="email" className="text-subtle-foreground">Work email</Label>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            placeholder="you@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>

        <div className="space-y-2">
          <Label htmlFor="password" className="text-subtle-foreground">Password</Label>
          <PasswordInput
            id="password"
            autoComplete="new-password"
            placeholder="••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-describedby="password-strength"
            required
          />
          <div className="flex gap-1.5" aria-hidden="true">
            {[1, 2, 3, 4].map((step) => (
              <span key={step} className={`h-1 flex-1 rounded-full ${strength.level >= step ? strengthTone : "bg-border"}`} />
            ))}
          </div>
          <p id="password-strength" className="m-0 min-h-4 text-xs text-muted-foreground" aria-live="polite">
            {strength.label && (
              <>
                <span className="font-medium text-foreground">{strength.label}</span>
                {strength.hint ? ` · ${strength.hint}` : ""}
              </>
            )}
          </p>
        </div>

        <div className="flex items-start gap-2.5">
          <Checkbox id="terms" required className="mt-0.5" />
          <label
            htmlFor="terms"
            className="text-xs text-subtle-foreground leading-relaxed peer-disabled:cursor-not-allowed peer-disabled:opacity-70"
          >
            I acknowledge that workspace data is tenant-isolated and agree to standard platform acceptable use terms.
          </label>
        </div>

        <Button type="submit" className="w-full h-[50px] text-[15px]" disabled={isLoading}>
          {isLoading ? "Creating account..." : "Create account"}
        </Button>
      </form>
    </AuthShell>
  );
}
