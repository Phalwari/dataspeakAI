import { describe, it, expect } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router";
import { SandboxCheckoutPage } from "./SandboxCheckoutPage";

describe("SandboxCheckoutPage (HP2-2.1-B-T03)", () => {
  it("renders order summary, presets, and card form for Pro plan", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/checkout/sandbox/cs_test_demo?plan_tier=pro"]}>
        <Routes>
          <Route path="/checkout/sandbox/:sessionId" element={<SandboxCheckoutPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(html).toContain("Interactive Sandbox Checkout");
    expect(html).toContain("Pro Plan");
    expect(html).toContain("$49.00 / month");
    expect(html).toContain("Use Visa 4242 (Approve)");
    expect(html).toContain("Use Card 4000 (Decline)");
    expect(html).toContain("Cancel &amp; return to Billing");
  });
});
