// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { h, render } from "preact";
import { AskBar } from "../AskBar";
import { KpiDashboard } from "../KpiDashboard";
import { readShowBrandingClaim } from "../client";

function makeJwt(payload: Record<string, unknown>): string {
  const b64 = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${b64({ alg: "HS256", typ: "JWT" })}.${b64(payload)}.sig`;
}

function mount(vnode: ReturnType<typeof h>): HTMLDivElement {
  const el = document.createElement("div");
  document.body.appendChild(el);
  render(vnode, el);
  return el;
}

describe("embed referral branding", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  it("readShowBrandingClaim decodes valid claims and safely returns null for malformed tokens", () => {
    expect(readShowBrandingClaim(makeJwt({ show_branding: true }))).toBe(true);
    expect(readShowBrandingClaim(makeJwt({ show_branding: false }))).toBe(false);
    expect(readShowBrandingClaim(makeJwt({ typ: "embed_bi" }))).toBeNull();
    expect(readShowBrandingClaim("")).toBeNull();
    expect(readShowBrandingClaim("not-a-jwt")).toBeNull();
    expect(readShowBrandingClaim("a.!!!.c")).toBeNull();
  });

  it("AskBar renders referral link immediately for Free JWT and hides it for paid/malformed tokens", () => {
    const freeToken = makeJwt({ typ: "embed_bi", show_branding: true });
    const freeEl = mount(h(AskBar, { apiBase: "https://api.example.com", sessionToken: freeToken }));
    const link = freeEl.querySelector(".ds-footer a");
    expect(link?.textContent).toBe("DataSpeakAI");
    expect(link?.getAttribute("href")).toBe(
      "https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by"
    );

    const paidToken = makeJwt({ typ: "embed_bi", show_branding: false });
    const paidEl = mount(h(AskBar, { apiBase: "https://api.example.com", sessionToken: paidToken }));
    expect(paidEl.querySelector(".ds-footer a")).toBeNull();

    const badEl = mount(h(AskBar, { apiBase: "https://api.example.com", sessionToken: "malformed" }));
    expect(badEl.querySelector(".ds-footer a")).toBeNull();
  });

  it("KpiDashboard renders referral link on Free JWT and hides it on paid JWT", () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ kpis: [], count: 0, show_branding: true }), { status: 200 })
    );
    const freeToken = makeJwt({ typ: "embed_bi", show_branding: true });
    const freeEl = mount(h(KpiDashboard, { apiBase: "https://api.example.com", sessionToken: freeToken }));
    const link = freeEl.querySelector(".ds-footer a");
    expect(link?.textContent).toBe("DataSpeakAI");
    expect(link?.getAttribute("href")).toBe(
      "https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by"
    );

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ kpis: [], count: 0, show_branding: false }), { status: 200 })
    );
    const paidToken = makeJwt({ typ: "embed_bi", show_branding: false });
    const paidEl = mount(h(KpiDashboard, { apiBase: "https://api.example.com", sessionToken: paidToken }));
    expect(paidEl.querySelector(".ds-footer a")).toBeNull();
  });
});
