// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { VoicePicker } from "./VoicePicker";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), success: vi.fn() } }));

const VOICES = [
  { id: "en-US-AriaNeural", label: "Aria", gender: "female", description: "Warm and relaxed" },
  { id: "en-US-GuyNeural", label: "Guy", gender: "male", description: "Lively and upbeat" },
];

describe("VoicePicker", () => {
  let played: string[];

  beforeEach(() => {
    localStorage.setItem("token", "test-jwt");
    played = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: vi.fn(() => "blob:sample"), revokeObjectURL: vi.fn() });
    vi.stubGlobal(
      "Audio",
      class {
        src: string;
        onended: (() => void) | null = null;
        constructor(src: string) {
          this.src = src;
        }
        play() {
          played.push(this.src);
          return Promise.resolve();
        }
        pause() {}
      },
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("plays the greeting in a voice, reuses the sample, and selects a voice", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/voice/voices")) return new Response(JSON.stringify(VOICES), { status: 200 });
      if (url.endsWith("/api/voice/preview")) {
        expect(JSON.parse(String(init?.body))).toEqual({ voice_name: "en-US-GuyNeural", text: "Welcome to Harbor" });
        return new Response(new Uint8Array([82, 73, 70, 70]), { status: 200, headers: { "Content-Type": "audio/wav" } });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const onChange = vi.fn();

    render(<VoicePicker value="en-US-AriaNeural" onChange={onChange} sampleText="Welcome to Harbor" />);
    await waitFor(() => expect(screen.getAllByRole("radio")).toHaveLength(2));
    expect(screen.getByRole("radio", { name: /Aria/ }).getAttribute("aria-checked")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Play Guy" }));
    await waitFor(() => expect(played).toEqual(["blob:sample"]));
    expect(screen.getByRole("button", { name: "Stop Guy" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Stop Guy" }));
    fireEvent.click(screen.getByRole("button", { name: "Play Guy" }));
    await waitFor(() => expect(played).toHaveLength(2));
    expect(fetchMock.mock.calls.filter(([u]) => String(u).endsWith("/api/voice/preview"))).toHaveLength(1);

    fireEvent.click(screen.getByRole("radio", { name: /Guy/ }));
    expect(onChange).toHaveBeenCalledWith("en-US-GuyNeural");
  });

  it("shows the server's message when a sample fails", async () => {
    const { toast } = await import("sonner");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.endsWith("/api/voice/preview")
          ? new Response(JSON.stringify({ detail: "Too many voice previews. Try again in a minute." }), { status: 429 })
          : new Response(JSON.stringify(VOICES), { status: 200 }),
      ),
    );
    render(<VoicePicker value="en-US-AriaNeural" onChange={() => {}} sampleText="" />);
    fireEvent.click(await screen.findByRole("button", { name: "Play Aria" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Too many voice previews. Try again in a minute."));
    expect(played).toEqual([]);
  });
});
