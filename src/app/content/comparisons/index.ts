import { CHATBASE_COMPARISON } from "./chatbase";
import { DRAXLR_BLAZESQL_COMPARISON } from "./draxlrBlazeSql";
import { JULIUS_AI_COMPARISON } from "./juliusAi";
import type { ComparisonPageData } from "./types";

export const COMPARISON_PAGES: readonly ComparisonPageData[] = [
  JULIUS_AI_COMPARISON,
  CHATBASE_COMPARISON,
  DRAXLR_BLAZESQL_COMPARISON,
];

export const COMPARISON_BY_SLUG: Record<ComparisonPageData["slug"], ComparisonPageData> = {
  "julius-ai": JULIUS_AI_COMPARISON,
  chatbase: CHATBASE_COMPARISON,
  "draxlr-blazesql": DRAXLR_BLAZESQL_COMPARISON,
};

export function getRelatedComparisons(page: ComparisonPageData): ComparisonPageData[] {
  return page.relatedSlugs.map((slug) => COMPARISON_BY_SLUG[slug]);
}

function countWordsInText(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

export function countComparisonWords(page: ComparisonPageData): number {
  const chunks: string[] = [
    page.h1,
    page.subtitle,
    page.verdictSummary,
    page.affiliationDisclosure,
    page.ctaHeadline,
    page.ctaSubcopy,
  ];
  for (const row of page.pricingSnapshot) {
    chunks.push(row.vendor, row.tier, row.monthlyPrice, row.keyLimits, row.notes);
  }
  for (const row of page.featureMatrix) {
    chunks.push(row.capability, row.dataspeak, row.competitor);
    if (row.secondaryCompetitor) chunks.push(row.secondaryCompetitor);
  }
  chunks.push(...page.competitorStrengths, ...page.dataspeakAdvantages);
  for (const section of page.deepDiveSections) {
    chunks.push(section.heading, ...section.paragraphs);
  }
  for (const qa of page.geoQaBlocks) {
    chunks.push(qa.question, qa.answer);
  }
  return chunks.reduce((sum, text) => sum + countWordsInText(text), 0);
}
