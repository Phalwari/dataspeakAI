// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, render } from "@testing-library/react";
import { Database } from "lucide-react";
import { StatCard } from "./StatCard";
import { KPI_ART, engineLogos } from "../../utils/sourceLogos";

afterEach(cleanup);

const card = (ui: React.ReactElement) => render(ui).container.querySelector(".kpi-card") as HTMLElement;

describe("StatCard layout (compact)", () => {
  it("puts the image and the label on one row, then the value and the note", () => {
    const el = card(<StatCard logos={[KPI_ART.queries]} label="Total Queries" value="1,234" note="All-time workspace activity" />);
    const [row, value, note] = Array.from(el.children) as HTMLElement[];
    expect(el.children).toHaveLength(3);
    expect(row).toHaveClass("flex", "items-center");
    expect(row.querySelector(".kpi-card-logos")).not.toBeNull();
    expect(row).toHaveTextContent("Total Queries");
    expect(value).toHaveTextContent("1,234");
    expect(value).toHaveClass("text-2xl", "tabular-nums", "truncate");
    expect(note).toHaveTextContent("All-time workspace activity");
  });

  it("leaves out the note when none is given, and puts the full value in a tooltip", () => {
    const el = card(<StatCard label="Plan" value="Enterprise" title="Enterprise" />);
    expect(el.children).toHaveLength(2);
    expect(el.children[1]).toHaveAttribute("title", "Enterprise");
  });

  it("colours the note by tone", () => {
    const el = card(<StatCard label="Failed" value="3" note="Look at these" noteTone="down" />);
    expect(el.lastElementChild).toHaveClass("text-destructive");
  });
});

describe("StatCard real logos", () => {
  it("shows each real logo with its name as alt text and tooltip, instead of the icon", () => {
    const el = card(
      <StatCard icon={<Database data-testid="icon" />} logos={engineLogos(["postgresql", "sqlite"])} label="Total Databases" value="3" />,
    );
    const imgs = el.querySelectorAll("img");
    expect(Array.from(imgs).map((i) => i.getAttribute("alt"))).toEqual(["PostgreSQL", "SQLite"]);
    expect(imgs[0]).toHaveAttribute("src", "/assets/landing/postgresql.svg");
    expect(imgs[0]).not.toHaveAttribute("aria-hidden");
    expect(imgs[0].parentElement).toHaveAttribute("title", "PostgreSQL");
    expect(imgs[0].parentElement).not.toHaveClass("kpi-card-logo-art");
    expect(el.querySelector(".kpi-card-icon")).toBeNull();
    expect(el.querySelector('[data-testid="icon"]')).toBeNull();
  });

  it("shows at most three logos and counts the rest", () => {
    const five = engineLogos(["postgresql", "mysql", "sqlite", "mongodb", "firebase"]);
    const el = card(<StatCard logos={five} label="Total Databases" value="5" />);
    expect(el.querySelectorAll("img")).toHaveLength(3);
    expect(el.querySelector(".kpi-card-logo-more")).toHaveTextContent("+2");
  });

  it("shows no '+N' badge at exactly three logos", () => {
    const el = card(<StatCard logos={engineLogos(["postgresql", "mysql", "sqlite"])} label="DBs" value="3" />);
    expect(el.querySelector(".kpi-card-logo-more")).toBeNull();
  });
});

describe("StatCard illustrations", () => {
  it("treats a drawn illustration as decorative: empty alt, hidden from screen readers, no tooltip, larger size class", () => {
    const el = card(<StatCard logos={[KPI_ART.tokens]} label="Tokens Used" value="45.0K" />);
    const img = el.querySelector("img")!;
    expect(img).toHaveAttribute("src", "/assets/kpi/coins.svg");
    expect(img).toHaveAttribute("alt", "");
    expect(img).toHaveAttribute("aria-hidden", "true");
    expect(img.parentElement).toHaveClass("kpi-card-logo-art");
    expect(img.parentElement).not.toHaveAttribute("title");
  });

  it("falls back to the icon tile when there is no image at all", () => {
    const el = card(<StatCard icon={<Database data-testid="icon" />} logos={[]} label="X" value="1" />);
    expect(el.querySelector(".kpi-card-icon")).not.toBeNull();
    expect(el.querySelector('[data-testid="icon"]')).not.toBeNull();
    expect(el.querySelector("img")).toBeNull();
  });
});
