import { Link, useNavigate } from "react-router";
import {
  MessageSquareCode,
  Github,
  ShieldCheck,
  KeyRound,
  ChevronDown,
  ChevronUp,
  ShieldAlert,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { useState, useEffect } from "react";
import { API_BASE_URL } from "../config/api";
import "./AuthPages.css";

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

  const handleGithubLogin = () => {
    const clientId = "Ov23liPRgons4RlFv7FU"; // Replace with your GitHub Client ID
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
          window.history.replaceState({}, document.title, window.location.pathname);
          navigate("/dashboard");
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
          // clear the code from url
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

      navigate("/dashboard");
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
      setRecoveryCode("");
      navigate("/dashboard");
    } catch (err: any) {
      setError(err.message || "Recovery code redemption failed");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-page min-h-screen flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <Link to="/" className="inline-flex items-center gap-2 mb-6">
            <div className="auth-brand-mark w-10 h-10 rounded-lg flex items-center justify-center">
              <MessageSquareCode className="w-6 h-6 text-white" />
            </div>
            <span className="font-semibold text-2xl">DataSpeakAI</span>
          </Link>
        </div>

        <Card className="auth-card shadow-xl">
          <CardHeader className="space-y-1">
            <CardTitle className="text-2xl">Welcome back</CardTitle>
            <CardDescription>
              Enter your credentials to access your account
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="mb-4 flex justify-center">
              <Button 
                variant="outline" 
                className="auth-social w-full gap-2 py-6 text-base"
                onClick={handleGithubLogin}
                disabled={isLoading}
              >
                <Github className="w-5 h-5" />
                Sign in with GitHub
              </Button>
            </div>

            {/* Collapsible Enterprise SSO & Break-Glass Recovery Section */}
            <div className="mb-6 rounded-xl border border-slate-200 bg-slate-50/70">
              <button
                type="button"
                aria-expanded={ssoExpanded}
                onClick={() => setSsoExpanded((prev) => !prev)}
                className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-100/70 rounded-xl transition-colors"
              >
                <span className="inline-flex items-center gap-2">
                  <KeyRound className="w-4 h-4 text-blue-600" />
                  Sign in with Enterprise SSO
                </span>
                {ssoExpanded ? (
                  <ChevronUp className="w-4 h-4 text-slate-500" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-slate-500" />
                )}
              </button>

              {ssoExpanded && (
                <div className="px-4 pb-4 pt-2 border-t border-slate-200 space-y-3">
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setSsoMode("oidc")}
                      className={`flex-1 py-1.5 px-2 text-xs font-medium rounded-md border transition-colors ${
                        ssoMode === "oidc"
                          ? "bg-blue-600 text-white border-blue-600"
                          : "bg-white text-slate-700 border-slate-200 hover:bg-slate-100"
                      }`}
                    >
                      OIDC Discovery
                    </button>
                    <button
                      type="button"
                      onClick={() => setSsoMode("recovery")}
                      className={`flex-1 py-1.5 px-2 text-xs font-medium rounded-md border inline-flex items-center justify-center gap-1 transition-colors ${
                        ssoMode === "recovery"
                          ? "bg-amber-600 text-white border-amber-600"
                          : "bg-white text-slate-700 border-slate-200 hover:bg-slate-100"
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
                        <div className="text-xs text-slate-600 bg-white border border-slate-200 rounded-md p-2">
                          Provider: <span className="font-semibold">{discoveredProvider.name}</span>{" "}
                          ({discoveredProvider.slug})
                        </div>
                      )}
                      <Button type="submit" variant="outline" className="w-full" disabled={isLoading}>
                        {isLoading ? "Connecting..." : "Continue with SSO"}
                      </Button>
                    </form>
                  ) : (
                    <form onSubmit={handleRecoveryRedeem} className="space-y-3">
                      <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2">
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
                        className="w-full bg-amber-600 hover:bg-amber-700 text-white"
                        disabled={isLoading}
                      >
                        {isLoading ? "Verifying..." : "Redeem Recovery Code"}
                      </Button>
                    </form>
                  )}
                </div>
              )}
            </div>
            
            <div className="relative mb-6">
              <div className="absolute inset-0 flex items-center">
                <span className="w-full border-t border-gray-300" />
              </div>
              <div className="relative flex justify-center text-xs uppercase">
                <span className="bg-white px-2 text-gray-500">Or continue with email</span>
              </div>
            </div>

            {/* Quick Demo Superadmin Button (Development Mode Only) */}
            {import.meta.env.DEV && (
              <div className="mb-4 p-3 bg-blue-50/80 border border-blue-200 rounded-xl flex items-center justify-between gap-2">
                <div className="text-left">
                  <div className="text-xs font-semibold text-blue-900 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-blue-600" />
                    Default Admin User
                  </div>
                  <div className="text-[11px] text-blue-700">admin@dataspeak.ai</div>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={fillAdminCredentials}
                  className="h-7 text-xs bg-white hover:bg-blue-100 border-blue-300 text-blue-700 font-medium"
                >
                  Auto-fill
                </Button>
              </div>
            )}

            <form className="space-y-4" onSubmit={handleLogin}>
              {error && <div className="text-red-500 text-sm text-center">{error}</div>}
              <div className="space-y-2">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  type="email"
                  placeholder="john@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <Label htmlFor="password">Password</Label>
                  <Link
                    to="/forgot-password"
                    className="text-sm text-blue-600 hover:underline"
                  >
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

              <Button type="submit" className="auth-primary w-full" disabled={isLoading}>
                {isLoading ? "Signing in..." : "Sign In"}
              </Button>
            </form>

            <p className="text-center text-sm text-gray-600 mt-6">
              Don't have an account?{" "}
              <Link to="/signup" className="text-blue-600 hover:underline">
                Sign up
              </Link>
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
