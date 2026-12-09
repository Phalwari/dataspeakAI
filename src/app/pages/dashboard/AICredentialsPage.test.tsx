// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AICredentialsPage } from "./AICredentialsPage";
import {
  buildAddKeyRequest,
  buildModeRequest,
  describeKeySource,
  type AICredential,
  type AICredentialConfig,
} from "./aiCredentials";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

// Recharts needs a measured container; jsdom has none.
vi.mock("recharts", async (orig) => {
  const actual: any = await orig();
  return { ...actual, ResponsiveContainer: ({ children }: any) => <div style={{ width: 400, height: 200 }}>{children}</div> };
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function config(overrides: Partial<AICredentialConfig> = {}): AICredentialConfig {
  return {
    org_mode: "system",
    byok_fallback_to_system: false,
    strict_privacy_mode: false,
    my_mode: "inherit",
    can_manage_org: false,
    providers: ["gemini", "groq", "openrouter"],
    max_keys_per_provider: 10,
    org_key_count: 0,
    org_active_key_count: 0,
    my_key_count: 1,
    my_active_key_count: 1,
    ...overrides,
  };
}

function key(overrides: Partial<AICredential> = {}): AICredential {
  return {
    id: 5,
    scope: "personal",
    provider: "groq",
    label: "My Groq",
    masked_key: "••••2222",
    base_url: null,
    model: null,
    status: "active",
    priority: 1,
    is_default: true,
    last_validated_at: null,
    last_used_at: null,
    cooldown_until: null,
    last_error: null,
    created_at: null,
    ...overrides,
  };
}

type Call = { url: string; method: string; body: any };

function mockApi(cfg: AICredentialConfig, keys: AICredential[]) {
  const calls: Call[] = [];
  let currentCfg = cfg;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url, method, body });
    const json = (b: unknown, status = 200) =>
      new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
    if (url.endsWith("/mode")) {
      currentCfg = body.scope === "org" ? { ...currentCfg, org_mode: body.mode } : { ...currentCfg, my_mode: body.mode };
      return json(currentCfg);
    }
    if (url.endsWith("/config")) return json(currentCfg);
    if (url.includes("/keys?scope=")) return json({ scope: "me", credentials: keys });
    if (url.includes("/usage")) {
      return json({
        period_days: 30,
        totals: { requests: 0, successful_requests: 0, failed_requests: 0, total_tokens: 0, average_latency_ms: 0, success_rate: 0 },
        by_source: { system: 0, organization: 0, personal: 0 },
        daily: [],
        by_key: [],
      });
    }
    if (method === "PATCH") return json({ credential: { ...keys[0], status: body.status } });
    if (method === "POST" && url.endsWith("/keys")) return json({ credential: key({ id: 9 }) }, 201);
    return json({});
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

beforeEach(() => {
  localStorage.setItem("token", "test-token");
  vi.stubGlobal("ResizeObserver", ResizeObserverStub);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  localStorage.clear();
});

describe("aiCredentials helpers", () => {
  it("never builds a request for a missing key or custom provider without a URL", () => {
    expect(buildAddKeyRequest({ scope: "me", provider: "groq", apiKey: "  short " })).toBeNull();
    expect(buildAddKeyRequest({ scope: "org", provider: "custom", apiKey: "sk-123456789" })).toBeNull();
    expect(
      buildAddKeyRequest({ scope: "org", provider: "custom", apiKey: " sk-123456789 ", baseUrl: "https://llm.example.com/v1", label: " Prod " }),
    ).toEqual({ scope: "org", provider: "custom", api_key: "sk-123456789", label: "Prod", make_default: false, base_url: "https://llm.example.com/v1" });
    expect(buildAddKeyRequest({ scope: "org", provider: "azure", apiKey: "az-12345678", baseUrl: "https://my-res.openai.azure.com" })).toBeNull();
    expect(buildAddKeyRequest({ scope: "org", provider: "azure", apiKey: "az-12345678", baseUrl: "https://my-res.openai.azure.com", model: "gpt-4o-mini" })).not.toBeNull();
  });

  it("only allows modes that belong to the scope", () => {
    expect(buildModeRequest("org", "inherit")).toBeNull();
    expect(buildModeRequest("me", "system")).toBeNull();
    expect(buildModeRequest("org", "own", { byok_fallback_to_system: true })).toEqual({
      scope: "org", mode: "own", byok_fallback_to_system: true,
    });
  });

  it("describes the effective key source in plain words", () => {
    expect(describeKeySource(config())).toBe("Your requests use DataSpeakAI system keys.");
    expect(describeKeySource(config({ org_mode: "own", my_mode: "own" }))).toMatch(/personal keys first, then your organization's keys only/);
  });
});

describe("AICredentialsPage", () => {
  it("defaults to system keys and lets a member switch to their own keys", async () => {
    const calls = mockApi(config(), [key()]);
    render(<AICredentialsPage />);

    const card = await screen.findByTestId("key-source-card");
    expect(within(card).getByTestId("org-mode-system")).toHaveAttribute("aria-pressed", "true");
    // Members cannot change the organization choice.
    expect(within(card).getByTestId("org-mode-own")).toBeDisabled();
    expect(await screen.findByText(/saved but not in use/i)).toBeInTheDocument();

    await userEvent.click(within(card).getByTestId("my-mode-own"));
    await waitFor(() => {
      const put = calls.find((c) => c.method === "PUT");
      expect(put?.body).toEqual({ scope: "me", mode: "own" });
    });
    await waitFor(() => expect(within(card).getByTestId("my-mode-own")).toHaveAttribute("aria-pressed", "true"));
  });

  it("pauses a key with the exact request and hides organization tools from members", async () => {
    const calls = mockApi(config({ my_mode: "own" }), [key()]);
    render(<AICredentialsPage />);

    const row = await screen.findByTestId("key-row-5");
    expect(screen.queryByRole("group", { name: "Key owner" })).not.toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Pause key" }));
    await waitFor(() => {
      const patch = calls.find((c) => c.method === "PATCH");
      expect(patch?.url).toMatch(/\/api\/ai-credentials\/keys\/5$/);
      expect(patch?.body).toEqual({ status: "paused" });
    });
  });

  it("shows organization controls to admins", async () => {
    mockApi(config({ can_manage_org: true }), []);
    render(<AICredentialsPage />);
    const card = await screen.findByTestId("key-source-card");
    expect(within(card).getByTestId("org-mode-own")).not.toBeDisabled();
    expect(screen.getByRole("group", { name: "Key owner" })).toBeInTheDocument();
    expect(screen.getByLabelText("Fall back to system keys")).toBeInTheDocument();
  });

  it("shows Azure endpoint and deployment inputs when azure is selected", async () => {
    if (!Element.prototype.hasPointerCapture) {
      Element.prototype.hasPointerCapture = () => false;
    }
    if (!Element.prototype.scrollIntoView) {
      Element.prototype.scrollIntoView = () => {};
    }
    const user = userEvent.setup();
    mockApi(config({ providers: ["azure", "gemini", "groq", "openrouter"] }), [key()]);
    render(<AICredentialsPage />);
    const addBtn = await screen.findByRole("button", { name: /Add key/i });
    await user.click(addBtn);
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox"));
    await user.click(await screen.findByRole("option", { name: /Azure AI Foundry/i }));
    expect(within(dialog).getByLabelText(/Azure Endpoint/i)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Deployment/i)).toBeInTheDocument();
  });
});
