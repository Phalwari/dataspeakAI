// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { LandingPage } from "./LandingPage";

afterEach(() => {
  cleanup();
});

// Stub canvas context & matchMedia for jsdom
Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

HTMLCanvasElement.prototype.getContext = vi.fn().mockReturnValue(null);
Element.prototype.scrollTo = vi.fn();

describe("LandingPage hero headline", () => {
  it("renders the hero h1 immediately without opacity-0 lx-rise delays while preserving glow styling", () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toContain("Your data.");
    expect(heading.textContent).toContain("Beyond limits.");

    const spans = Array.from(heading.querySelectorAll("span"));
    expect(spans.length).toBeGreaterThanOrEqual(2);
    for (const span of spans) {
      expect(span.className).not.toContain("lx-rise");
      expect(span.style.animationDelay).toBe("");
    }

    const glowSpans = spans.filter((s) => s.className.includes("lx-glow-word"));
    expect(glowSpans.map((s) => s.textContent?.trim())).toEqual(["Beyond", "limits."]);
  });
});
