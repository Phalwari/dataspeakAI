import { Link, useNavigate } from "react-router";
import { GithubIcon } from "../components/icons/GithubIcon";
import {
  ArrowRight,
  ShieldCheck,
  KeyRound,
  ChevronDown,
  ChevronUp,
  ShieldAlert,
  Sun,
  Moon,
} from "lucide-react";
import { useTheme } from "next-themes";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { AuthShell } from "../components/AuthShell";
import { PasswordInput } from "../components/auth/PasswordInput";
import { useState, useEffect } from "react";
import { API_BASE_URL } from "../config/api";
import { canAccessPlatformConsole, setStoredUser, type PermissionUser } from "../utils/permissions";
import { captureFirstTouchFromWindow, getStoredFirstTouch } from "../utils/attribution";

interface DiscoveredOIDCProvider {
  provider_id: number;
  tenant_id: number;
  name: string;
  slug: string;
  issuer_url: string;
  authorization_endpoint?: string | null;
  enforce_sso: boolean;
}

export function isOidcCallbackParams(params: {
  code?: string | null;
  idToken?: string | null;
  oidcProviderId?: string | null;
  state?: string | null;
  pendingState?: string | null;
}): boolean {
  if (params.idToken) return true;
  if (!params.code) return false;
  if (params.oidcProviderId) return true;
  return Boolean(params.state && params.pendingState && params.state === params.pendingState);
}

export function LoginPage() {
  const navigate = useNavigate();
  const { resolvedTheme, setTheme } = useTheme();
  const dashboardTheme = resolvedTheme === "dark" ? "dark" : "light";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  // Enterprise SSO & Break-Glass Recovery state
  const [ssoExpanded, setSsoExpanded] = useState(false);
  const [ssoMode, setSsoMode] = useState<"oidc" | "recovery">("oidc");
  const [ssoIdentifier, setSsoIdentifier] = useState("");
  const [discoveredProvider, setDiscoveredProvider] = useState<DiscoveredOIDCProvider | null>(null);
  const [recoveryEmail, setRecoveryEmail] = useState("");
  const [recoveryCode, setRecoveryCode] = useState("");
  const [pendingLinkToken, setPendingLinkToken] = useState<string | null>(null);

  const fillAdminCredentials = () => {
    setEmail("admin@dataspeak.ai");
    setPassword("AdminPassword123!");
  };

  const fillSupportCredentials = () => {
    setEmail("support@dataspeak.ai");
    setPassword("SupportPassword123!");
  };

  const resolvePostLoginRoute = async (
    accessToken: string,
    user?: PermissionUser | null
  ): Promise<string> => {
    if (user) {
      setStoredUser(user);
      return canAccessPlatformConsole(user) ? "/platform" : "/dashboard";
    }
    try {
      const meRes = await fetch(`${API_BASE_URL}/api/auth/me`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (meRes.ok) {
        const meUser: PermissionUser = await meRes.json();
        setStoredUser(meUser);
        return canAccessPlatformConsole(meUser) ? "/platform" : "/dashboard";
      }
    } catch {
      // Fallback to /dashboard if /api/auth/me cannot be reached
    }
    return "/dashboard";
  };

  const handleGithubLogin = () => {
    captureFirstTouchFromWindow();
    const clientId = "Ov23liPRgons4RlFv7FU";
    window.location.href = `https://github.com/login/oauth/authorize?client_id=${clientId}&scope=user:email`;
  };

  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const hashParams = new URLSearchParams(
      window.location.hash.startsWith("#") ? window.location.hash.slice(1) : ""
    );
    const code = urlParams.get("code");
    const idToken = urlParams.get("id_token") || hashParams.get("id_token");
    const oidcState = urlParams.get("state") || hashParams.get("state");
    const oidcProviderIdParam = urlParams.get("oidc_provider_id");

    let pending: {
      provider_id?: number;
      state?: string;
      nonce?: string;
      redirect_uri?: string;
    } = {};
    try {
      const raw = sessionStorage.getItem("oidc_pending");
      if (raw) pending = JSON.parse(raw);
    } catch {
      // ignore storage errors
    }

    const isOidcCallback = isOidcCallbackParams({
      code,
      idToken,
      oidcProviderId: oidcProviderIdParam,
      state: oidcState,
      pendingState: pending.state,
    });

    if (isOidcCallback) {
      const completeOidcCallback = async () => {
        setIsLoading(true);
        setError("");
        try {
          const providerId = oidcProviderIdParam
            ? Number(oidcProviderIdParam)
            : pending.provider_id;
          const stateVal = oidcState || pending.state || "";
          if (!providerId || !stateVal) {
            throw new Error("Missing OIDC provider or state for callback");
          }

          const redirectUri =
            pending.redirect_uri ||
            `${window.location.origin}/login?oidc_provider_id=${providerId}`;

          const payload: Record<string, unknown> = {
            provider_id: providerId,
            state: stateVal,
            nonce: pending.nonce,
            redirect_uri: redirectUri,
          };
          if (idToken) payload.id_token = idToken;
          if (code) payload.code = code;

          const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/callback`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });

          const data = await res.json().catch(() => ({}));
          if (res.status === 409 && data.link_required && data.link_token) {
            setPendingLinkToken(data.link_token);
            setError(
              "An existing account matches this email. Sign in with your password below to explicitly link your SSO identity."
            );
            window.history.replaceState({}, document.title, window.location.pathname);
            return;
          }

          if (!res.ok) {
            throw new Error(data.detail || "Enterprise SSO login failed");
          }

          try {
            sessionStorage.removeItem("oidc_pending");
          } catch {
            // ignore
          }
          localStorage.setItem("token", data.access_token);
          setStoredUser(data.user ?? null);
          window.history.replaceState({}, document.title, window.location.pathname);
          navigate(await resolvePostLoginRoute(data.access_token, data.user));
        } catch (err: any) {
          setError(err.message || "Enterprise SSO login failed");
        } finally {
          setIsLoading(false);
        }
      };
      completeOidcCallback();
      return;
    }

    if (code) {
      captureFirstTouchFromWindow();
      const exchangeCode = async () => {
        setIsLoading(true);
        try {
          const response = await fetch(`${API_BASE_URL}/api/auth/github-login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ code, attribution: getStoredFirstTouch() }),
          });

          if (!response.ok) {
            const data = await response.json();
            if (
              response.status === 403 &&
              typeof data.detail === "string" &&
              /sso|recovery/i.test(data.detail)
            ) {
              setSsoExpanded(true);
            }
            throw new Error(data.detail || "GitHub Login failed");
          }

          const data = await response.json();
          localStorage.setItem("token", data.access_token);
          setStoredUser(data.user ?? null);
          window.history.replaceState({}, document.title, window.location.pathname);
          navigate(await resolvePostLoginRoute(data.access_token, data.user));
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
          if (typeof data.detail === "string" && /sso|recovery/i.test(data.detail)) {
            setSsoExpanded(true);
            throw new Error(data.detail);
          }
          navigate(`/verify-email?email=${encodeURIComponent(email)}&auto_resend=true`);
          return;
        }
        throw new Error(data.detail || "Login failed");
      }

      const data = await response.json();
      localStorage.setItem("token", data.access_token);
      setStoredUser(data.user ?? null);

      if (pendingLinkToken) {
        const linkRes = await fetch(`${API_BASE_URL}/api/enterprise/oidc/link`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${data.access_token}`,
          },
          body: JSON.stringify({ link_token: pendingLinkToken }),
        });
        if (!linkRes.ok) {
          const linkErr = await linkRes.json().catch(() => ({}));
          throw new Error(linkErr.detail || "Failed to link SSO identity");
        }
        setPendingLinkToken(null);
      }

      navigate(await resolvePostLoginRoute(data.access_token, data.user));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsLoading(false);
    }
  };

  const handleEnterpriseSsoDiscoverAndAuthorize = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = ssoIdentifier.trim();
    if (!trimmed) {
      setError("Enter your work email or organization slug");
      return;
    }

    setIsLoading(true);
    setError("");
    try {
      const paramKey = trimmed.includes("@") ? "email" : "slug";
      const discoverRes = await fetch(
        `${API_BASE_URL}/api/enterprise/oidc/discover?${paramKey}=${encodeURIComponent(trimmed)}`
      );
      if (!discoverRes.ok) {
        const errData = await discoverRes.json().catch(() => ({}));
        throw new Error(errData.detail || "No Enterprise SSO provider found for that identifier");
      }

      const provider: DiscoveredOIDCProvider = await discoverRes.json();
      setDiscoveredProvider(provider);

      const redirectUri = `${window.location.origin}/login?oidc_provider_id=${provider.provider_id}`;
      const authRes = await fetch(`${API_BASE_URL}/api/enterprise/oidc/authorize`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider_id: provider.provider_id,
          redirect_uri: redirectUri,
        }),
      });
      if (!authRes.ok) {
        const errData = await authRes.json().catch(() => ({}));
        throw new Error(errData.detail || "Failed to initiate Enterprise SSO authorization");
      }

      const authData = await authRes.json();
      if (authData.access_token) {
        localStorage.setItem("token", authData.access_token);
        setStoredUser(null);
        navigate("/dashboard");
        return;
      }

      try {
        sessionStorage.setItem(
          "oidc_pending",
          JSON.stringify({
            provider_id: provider.provider_id,
            state: authData.state,
            nonce: authData.nonce,
            redirect_uri: redirectUri,
          })
        );
      } catch {
        // ignore storage errors
      }

      if (authData.authorization_url) {
        window.location.href = authData.authorization_url;
      }
    } catch (err: any) {
      setError(err.message || "Enterprise SSO sign-in failed");
    } finally {
      setIsLoading(false);
    }
  };

  const handleRecoveryRedeem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!recoveryEmail.trim() || !recoveryCode.trim()) {
      setError("Enter your admin email and break-glass recovery code");
      return;
    }

    setIsLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/recovery/redeem`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: recoveryEmail.trim(),
          recovery_code: recoveryCode.trim(),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Invalid or expired recovery code");
      }
      localStorage.setItem("token", data.access_token);
      setStoredUser(null);
      setRecoveryCode("");
      navigate("/dashboard");
    } catch (err: any) {
      setError(err.message || "Recovery code redemption failed");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthShell
      variant="login"
      title="Log in"
      subtitle={
        <>
          New to DataSpeakAI?{" "}
          <Link to="/signup" className="font-medium text-primary hover:underline">
            Create an account
          </Link>
        </>
      }
      footer={
        <div className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
          <span>Workspace theme:</span>
          <button
            type="button"
            onClick={() => setTheme(dashboardTheme === "dark" ? "light" : "dark")}
            aria-label={`Set workspace theme to ${dashboardTheme === "dark" ? "light" : "dark"}`}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card/60 px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {dashboardTheme === "dark" ? (
              <>
                <Moon className="w-3.5 h-3.5 text-primary" />
                Dark
              </>
            ) : (
              <>
                <Sun className="w-3.5 h-3.5 text-primary" />
                Light
              </>
            )}
          </button>
        </div>
      }
    >
      <Button
        type="button"
        variant="outline"
        className="w-full gap-2 h-12"
        onClick={handleGithubLogin}
        disabled={isLoading}
      >
        <GithubIcon className="w-[18px] h-[18px]" />
        Continue with GitHub
      </Button>

      <div className="flex items-center gap-3 text-xs text-muted-foreground" aria-hidden="true">
        <span className="h-px flex-1 bg-border" />
        <span className="mono">OR</span>
        <span className="h-px flex-1 bg-border" />
      </div>

      {import.meta.env.DEV && (
        <div className="p-3 bg-accent/60 border border-border rounded-lg flex items-center justify-between gap-2">
          <div className="text-left min-w-0">
            <div className="text-xs font-semibold text-foreground flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-primary shrink-0" />
              Dev Operator Quick-Fill
            </div>
            <div className="text-xs text-muted-foreground truncate">
              admin@dataspeak.ai / support@dataspeak.ai
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={fillAdminCredentials}
              className="h-8 text-xs"
            >
              Superadmin
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={fillSupportCredentials}
              className="h-8 text-xs"
            >
              Support
            </Button>
          </div>
        </div>
      )}

      <form className="space-y-4" onSubmit={handleLogin}>
        {error && (
          <div role="alert" className="p-3 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-sm">
            {error}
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
          <div className="flex items-center justify-between">
            <Label htmlFor="password" className="text-subtle-foreground">Password</Label>
            <Link to="/forgot-password" className="text-[13px] font-medium text-primary hover:underline">
              Forgot password?
            </Link>
          </div>
          <PasswordInput
            id="password"
            autoComplete="current-password"
            placeholder="••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>

        <Button type="submit" className="w-full h-[50px] text-[15px] gap-2" disabled={isLoading}>
          {isLoading ? "Logging in..." : (<>Log in <ArrowRight className="size-4" aria-hidden="true" /></>)}
        </Button>
      </form>

      {/* Collapsible Enterprise SSO & Break-Glass Recovery Section */}
      <div className="rounded-xl border border-border bg-muted/40">
        <button
          type="button"
          aria-expanded={ssoExpanded}
          onClick={() => setSsoExpanded((prev) => !prev)}
          className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-foreground hover:bg-muted rounded-xl transition-colors"
        >
          <span className="inline-flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-primary" />
            Sign in with Enterprise SSO
          </span>
          {ssoExpanded ? (
            <ChevronUp className="w-4 h-4 text-muted-foreground" />
          ) : (
            <ChevronDown className="w-4 h-4 text-muted-foreground" />
          )}
        </button>

        {ssoExpanded && (
          <div className="px-4 pb-4 pt-2 border-t border-border space-y-3">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setSsoMode("oidc")}
                className={`flex-1 py-1.5 px-2 text-xs font-medium rounded-md border transition-colors ${
                  ssoMode === "oidc"
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-card text-foreground border-border hover:bg-muted"
                }`}
              >
                OIDC Discovery
              </button>
              <button
                type="button"
                onClick={() => setSsoMode("recovery")}
                className={`flex-1 py-1.5 px-2 text-xs font-medium rounded-md border inline-flex items-center justify-center gap-1 transition-colors ${
                  ssoMode === "recovery"
                    ? "bg-warning text-[#02030A] border-warning"
                    : "bg-card text-foreground border-border hover:bg-muted"
                }`}
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                Break-Glass Recovery
              </button>
            </div>

            {ssoMode === "oidc" ? (
              <form onSubmit={handleEnterpriseSsoDiscoverAndAuthorize} className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="sso-identifier" className="text-xs">
                    Work Email or Organization Slug
                  </Label>
                  <Input
                    id="sso-identifier"
                    type="text"
                    placeholder="alice@acme.com or acme-corp"
                    value={ssoIdentifier}
                    onChange={(e) => setSsoIdentifier(e.target.value)}
                    required
                  />
                </div>
                {discoveredProvider && (
                  <div className="text-xs text-muted-foreground bg-card border border-border rounded-md p-2">
                    Provider: <span className="font-semibold text-foreground">{discoveredProvider.name}</span>{" "}
                    ({discoveredProvider.slug})
                  </div>
                )}
                <Button type="submit" variant="outline" className="w-full" disabled={isLoading}>
                  {isLoading ? "Connecting..." : "Continue with SSO"}
                </Button>
              </form>
            ) : (
              <form onSubmit={handleRecoveryRedeem} className="space-y-3">
                <p className="text-xs text-warning bg-warning/10 border border-warning/30 rounded-md p-2">
                  For Tenant Admins during an Identity Provider outage when Enforce SSO is enabled.
                </p>
                <div className="space-y-1.5">
                  <Label htmlFor="recovery-email" className="text-xs">
                    Admin Email
                  </Label>
                  <Input
                    id="recovery-email"
                    type="email"
                    placeholder="admin@acme.com"
                    value={recoveryEmail}
                    onChange={(e) => setRecoveryEmail(e.target.value)}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="recovery-code" className="text-xs">
                    One-Time Recovery Code
                  </Label>
                  <Input
                    id="recovery-code"
                    type="text"
                    placeholder="XXXX-XXXX-XXXX"
                    value={recoveryCode}
                    onChange={(e) => setRecoveryCode(e.target.value)}
                    required
                  />
                </div>
                <Button
                  type="submit"
                  className="w-full bg-warning text-[#02030A] hover:bg-warning/90"
                  disabled={isLoading}
                >
                  {isLoading ? "Verifying..." : "Redeem Recovery Code"}
                </Button>
              </form>
            )}
          </div>
        )}
      </div>

    </AuthShell>
  );
}
