import * as React from "react";

export type ByokProvider = "groq" | "gemini";

interface ProviderLogoProps {
  provider: ByokProvider;
  size?: number;
  className?: string;
}

const LOGO_SRC: Record<ByokProvider, string> = {
  groq: "/assets/logos/groq.svg",
  gemini: "/assets/logos/gemini.svg",
};

export function ProviderLogo({ provider, size = 24, className }: ProviderLogoProps): React.ReactElement {
  return (
    <img
      src={LOGO_SRC[provider]}
      alt={provider === "groq" ? "Groq" : "Gemini"}
      width={size}
      height={size}
      className={className}
      draggable={false}
    />
  );
}

export function providerColor(provider: ByokProvider): string {
  return provider === "groq" ? "#f55036" : "#8e75b2";
}

export function providerLabel(provider: ByokProvider): string {
  return provider === "groq" ? "Groq" : "Gemini";
}
