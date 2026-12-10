import { describe, expect, it } from "vitest";
import { passwordStrength } from "./passwordStrength";

describe("passwordStrength", () => {
  it("is empty for an empty password", () => {
    expect(passwordStrength("")).toEqual({ level: 0, label: "", hint: "" });
  });

  it("rates anything under 8 characters as weak and asks for length", () => {
    const s = passwordStrength("Ab1!");
    expect(s.level).toBe(1);
    expect(s.hint).toBe("Use at least 8 characters.");
  });

  it("climbs with variety and length", () => {
    expect(passwordStrength("abcdefgh").label).toBe("Weak");
    expect(passwordStrength("Abcdefgh").label).toBe("Fair");
    expect(passwordStrength("Abcdefg1").label).toBe("Strong");
    expect(passwordStrength("Abcdefg1").hint).toBe("Add a symbol to make it excellent.");
    expect(passwordStrength("Abcdefgh1!xyz").label).toBe("Excellent");
    expect(passwordStrength("Abcdefgh1!xyz").hint).toBe("");
  });
});
