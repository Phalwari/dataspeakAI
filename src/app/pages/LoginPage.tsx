import { Link, useNavigate } from "react-router";
import { Github, ShieldCheck } from "lucide-react";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { AuthShell } from "../components/AuthShell";
import { useState, useEffect } from "react";
import { API_BASE_URL } from "../config/api";

export function LoginPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  const fillAdminCredentials = () => {
    setEmail("admin@dataspeak.ai");
    setPassword("AdminPassword123!");
  };

  const handleGithubLogin = () => {
    const clientId = "Ov23liPRgons4RlFv7FU";
    window.location.href = `https://github.com/login/oauth/authorize?client_id=${clientId}&scope=user:email`;
  };

  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const code = urlParams.get("code");

    if (code) {
      const exchangeCode = async () => {
        setIsLoading(true);
        try {
          const response = await fetch(`${API_BASE_URL}/api/auth/github-login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ code }),
          });

          if (!response.ok) {
            const data = await response.json();
            throw new Error(data.detail || "GitHub Login failed");
          }

          const data = await response.json();
          localStorage.setItem("token", data.access_token);
          window.history.replaceState({}, document.title, window.location.pathname);
          navigate("/dashboard");
        } catch (err: any) {
          setError(err.message);
        } finally {
          setIsLoading(false);
        }
      };
      exchangeCode();
    }
  }, [navigate]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");

    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ email, password }),
      });

      if (!response.ok) {
        const data = await response.json();
        if (response.status === 403) {
          navigate(`/verify-email?email=${encodeURIComponent(email)}&auto_resend=true`);
          return;
        }
        throw new Error(data.detail || "Login failed");
      }

      const data = await response.json();
      localStorage.setItem("token", data.access_token);
      navigate("/dashboard");
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Enter your credentials to access your workspace"
      footer={
        <>
          Don&apos;t have an account?{" "}
          <Link to="/signup" className="text-primary font-medium hover:underline">
            Sign up
          </Link>
        </>
      }
    >
      <Button
        type="button"
        variant="outline"
        className="w-full gap-2 h-11"
        onClick={handleGithubLogin}
        disabled={isLoading}
      >
        <Github className="w-4 h-4" />
        Sign in with GitHub
      </Button>

      <div className="relative">
        <div className="absolute inset-0 flex items-center">
          <span className="w-full border-t border-border" />
        </div>
        <div className="relative flex justify-center text-xs uppercase">
          <span className="bg-card px-2 text-muted-foreground">Or continue with email</span>
        </div>
      </div>

      {import.meta.env.DEV && (
        <div className="p-3 bg-accent/60 border border-border rounded-lg flex items-center justify-between gap-2">
          <div className="text-left min-w-0">
            <div className="text-xs font-semibold text-foreground flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-primary shrink-0" />
              Default Admin User
            </div>
            <div className="text-xs text-muted-foreground truncate">admin@dataspeak.ai</div>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={fillAdminCredentials}
            className="h-8 text-xs shrink-0"
          >
            Auto-fill
          </Button>
        </div>
      )}

      <form className="space-y-4" onSubmit={handleLogin}>
        {error && (
          <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
            {error}
          </div>
        )}
        <div className="space-y-2">
          <Label htmlFor="email">Email</Label>
          <Input
            id="email"
            type="email"
            placeholder="name@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label htmlFor="password">Password</Label>
            <Link to="/forgot-password" className="text-xs font-medium text-primary hover:underline">
              Forgot password?
            </Link>
          </div>
          <Input
            id="password"
            type="password"
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>

        <Button type="submit" className="w-full h-10" disabled={isLoading}>
          {isLoading ? "Signing in..." : "Sign In"}
        </Button>
      </form>
    </AuthShell>
  );
}
