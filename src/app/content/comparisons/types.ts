export interface GeoQaBlock {
  question: string;
  answer: string;
}

export interface ComparisonPricingRow {
  vendor: string;
  tier: string;
  monthlyPrice: string;
  keyLimits: string;
  notes: string;
}

export interface ComparisonFeatureRow {
  capability: string;
  dataspeak: string;
  competitor: string;
  secondaryCompetitor?: string;
}

export interface ComparisonSection {
  heading: string;
  paragraphs: readonly string[];
}

export interface ComparisonPageData {
  slug: "julius-ai" | "chatbase" | "draxlr-blazesql";
  path: "/alternatives/julius-ai" | "/alternatives/chatbase" | "/alternatives/draxlr-blazesql";
  competitorName: string;
  secondaryCompetitorName?: string;
  shortLabel: string;
  cardSummary: string;
  h1: string;
  subtitle: string;
  verdictSummary: string;
  verifiedDate: "December 2026";
  affiliationDisclosure: string;
  pricingSnapshot: readonly ComparisonPricingRow[];
  featureMatrix: readonly ComparisonFeatureRow[];
  competitorStrengths: readonly string[];
  dataspeakAdvantages: readonly string[];
  deepDiveSections: readonly ComparisonSection[];
  geoQaBlocks: readonly GeoQaBlock[];
  relatedSlugs: readonly ("julius-ai" | "chatbase" | "draxlr-blazesql")[];
  ctaHeadline: string;
  ctaSubcopy: string;
}
