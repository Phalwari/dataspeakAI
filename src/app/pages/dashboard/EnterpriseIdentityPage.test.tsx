import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import {
  EnterpriseIdentityPage,
  type OIDCProvider,
  type ScimToken,
  type TenantMember,
  type AuditLogItem,
} from "./EnterpriseIdentityPage";
import { LoginPage, isOidcCallbackParams } from "../LoginPage";

const sampleProvider: OIDCProvider = {
  id: 1,
  name: "Okta Enterprise",
  slug: "okta-ent",
  issuer_url: "https://acme.okta.com/oauth2/default",
  client_id: "0oa_client_123",
  has_client_secret: true,
  authorization_endpoint: "https://acme.okta.com/oauth2/default/v1/authorize",
  token_endpoint: "https://acme.okta.com/oauth2/default/v1/token",
  jwks_uri: "https://acme.okta.com/oauth2/default/v1/keys",
  scopes: "openid email profile",
  allowed_domains: ["acme.com", "acme.io"],
  group_role_mapping: { admins: "Admin", analysts: "Analyst" },
  default_role: "Viewer",
  enforce_sso: true,
  is_enabled: true,
  created_at: "2026-12-02T10:00:00Z",
};

const sampleScimToken: ScimToken = {
  id: 7,
  name: "Okta Production SCIM",
  token_prefix: "scim_live_9f8a",
  created_at: "2026-12-02T11:00:00Z",
};

const sampleMembers: TenantMember[] = [
  {
    id: 42,
    email: "alice@acme.com",
    full_name: "Alice Johnson",
    role: "Admin",
    is_active: true,
    is_verified: true,
    token_version: 3,
  },
  {
    id: 43,
    email: "bob@acme.com",
    full_name: "Bob Smith",
    role: "Viewer",
    is_active: false,
    is_verified: true,
    token_version: 2,
  },
];

const sampleAuditLogs: AuditLogItem[] = [
  {
    id: 101,
    tenant_id: 1,
    user_id: 42,
    actor_email: "alice@acme.com",
    action: "oidc.provider_updated",
    target_type: "oidc_provider",
    target_id: "1",
    ip_address: "203.0.113.10",
    details: { slug: "okta-ent", client_secret: "[REDACTED]" },
    timestamp: "2026-12-02T12:30:00Z",
  },
];

describe("EnterpriseIdentityPage", () => {
  it("renders all 3 navigation tabs and OIDC SSO tab content without exposing secrets", () => {
    const html = renderToStaticMarkup(
      <EnterpriseIdentityPage
        initialTab="oidc"
        initialProviders={[sampleProvider]}
        skipInitialFetch
      />
    );

    expect(html).toContain("Enterprise Identity &amp; Audit");
    expect(html).toContain("OIDC SSO");
    expect(html).toContain("SCIM &amp; Sessions");
    expect(html).toContain("Audit History");

    expect(html).toContain("Okta Enterprise");
    expect(html).toContain("okta-ent");
    expect(html).toContain("https://acme.okta.com/oauth2/default");
    expect(html).toContain("SSO Enforced");
    expect(html).toContain("Secret Configured");
    expect(html).toContain("Break-Glass Recovery Code");
    expect(html).toContain("acme.com, acme.io");
    expect(html).not.toContain("super-secret-value");
  });

  it("renders SCIM & Sessions tab with SCIM base URL, masked token prefix, and session revocation", () => {
    const html = renderToStaticMarkup(
      <EnterpriseIdentityPage
        initialTab="scim"
        initialScimTokens={[sampleScimToken]}
        initialMembers={sampleMembers}
        skipInitialFetch
      />
    );

    expect(html).toContain("/api/scim/v2");
    expect(html).toContain("Okta Production SCIM");
    expect(html).toContain("scim_live_9f8a••••");
    expect(html).toContain("Alice Johnson");
    expect(html).toContain("alice@acme.com");
    expect(html).toContain("v3");
    expect(html).toContain("Revoke Sessions");
    expect(html).toContain("Deactivated");
    expect(html).toContain("Transfer Schedule Ownership");
  });

  it("renders Audit History tab with filter controls, export buttons, retention indicator, and redacted details", () => {
    const html = renderToStaticMarkup(
      <EnterpriseIdentityPage
        initialTab="audit"
        initialAuditLogs={sampleAuditLogs}
        initialAuditTotal={1}
        initialRetentionDays={90}
        skipInitialFetch
      />
    );

    expect(html).toContain("90 days");
    expect(html).toContain("Export CSV");
    expect(html).toContain("Export JSON");
    expect(html).toContain("Prune Logs");
    expect(html).toContain("alice@acme.com");
    expect(html).toContain("oidc.provider_updated");
    expect(html).toContain("oidc_provider:1");
    expect(html).toContain("203.0.113.10");
    expect(html).toContain("[REDACTED]");
  });

  it("renders LoginPage with collapsible Enterprise SSO entry point alongside existing login options", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    );

    expect(html).toContain("Continue with GitHub");
    expect(html).toContain("Sign in with Enterprise SSO");
    expect(html).toContain("Log in");
  });

  it("distinguishes OIDC authorization code callbacks from GitHub OAuth code callbacks", () => {
    expect(
      isOidcCallbackParams({ code: "oidc-code", oidcProviderId: "5", state: "st1" })
    ).toBe(true);
    expect(
      isOidcCallbackParams({ code: "oidc-code", state: "st1", pendingState: "st1" })
    ).toBe(true);
    expect(isOidcCallbackParams({ idToken: "jwt.token.here" })).toBe(true);
    expect(
      isOidcCallbackParams({ code: "gh-code", state: null, oidcProviderId: null })
    ).toBe(false);
  });
});
