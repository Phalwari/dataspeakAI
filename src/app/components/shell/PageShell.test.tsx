// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import {
  ANALYTICS_HUB_TABS,
  DATA_GOVERNANCE_TABS,
  PageHeader,
  PageShell,
  PageSubNav,
} from "./PageShell";

afterEach(() => {
  cleanup();
});

describe("PageShell, PageHeader, and PageSubNav", () => {
  it("renders a single h1, subtitle, actions, and active sibling sub-nav tab", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard/insights"]}>
        <PageShell>
          <PageHeader
            eyebrow="Analytics"
            title="Database AI Insights Hub"
            subtitle="Deterministic KPIs and interactive drilldowns."
            actions={<button type="button">Refresh</button>}
            subNav={
              <PageSubNav items={ANALYTICS_HUB_TABS} label="Analytics Hub navigation" />
            }
          />
          <div>Body content</div>
        </PageShell>
      </MemoryRouter>,
    );

    const heading = screen.getByRole("heading", { level: 1, name: "Database AI Insights Hub" });
    expect(heading).toBeInTheDocument();
    expect(screen.getByText("Deterministic KPIs and interactive drilldowns.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();

    const subNav = screen.getByRole("navigation", { name: "Analytics Hub navigation" });
    expect(subNav).toBeInTheDocument();
    const activeLink = screen.getByRole("link", { name: "DB Insights" });
    expect(activeLink).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "CSV Analytics" })).not.toHaveAttribute("aria-current");
  });

  it("renders Data Governance sibling links cleanly", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard/glossary"]}>
        <PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: "Business Glossary" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Governed Joins" })).toHaveAttribute(
      "href",
      "/dashboard/joins",
    );
  });
});
