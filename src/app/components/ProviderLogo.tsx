import * as React from "react";
import { Cpu } from "lucide-react";

export type ByokProvider =
  | "azure"
  | "groq"
  | "gemini"
  | "openai"
  | "openrouter"
  | "mistral"
  | "sambanova"
  | "cloudflare"
  | "aws_bedrock"
  | "vllm"
  | "custom";

interface ProviderLogoProps {
  provider: ByokProvider | string;
  size?: number;
  className?: string;
}

const LOGO_SRC: Partial<Record<ByokProvider, string>> = {
  groq: "/assets/logos/groq.svg",
  gemini: "/assets/logos/gemini.svg",
};

const LABELS: Record<ByokProvider, string> = {
  azure: "Azure AI Foundry",
  groq: "Groq",
  gemini: "Gemini",
  openai: "OpenAI",
  openrouter: "OpenRouter",
  mistral: "Mistral",
  sambanova: "SambaNova",
  cloudflare: "Cloudflare Workers AI",
  aws_bedrock: "AWS Bedrock (Converse / SigV4)",
  vllm: "Self-Hosted vLLM",
  custom: "Custom (OpenAI-compatible)",
};

export function ProviderLogo({ provider, size = 24, className }: ProviderLogoProps): React.ReactElement {
  const src = LOGO_SRC[provider as ByokProvider];
  if (!src) {
    // Providers without a bundled logo get a neutral chip icon (no third-party branding).
    return <Cpu aria-label={providerLabel(provider)} width={size} height={size} className={className ?? "text-muted-foreground"} />;
  }
  return (
    <img
      src={src}
      alt={providerLabel(provider)}
      width={size}
      height={size}
      className={className}
      draggable={false}
    />
  );
}

export function providerLabel(provider: ByokProvider | string): string {
  return LABELS[provider as ByokProvider] ?? provider;
}
