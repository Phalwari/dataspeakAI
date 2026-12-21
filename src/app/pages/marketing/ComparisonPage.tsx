import { ComparisonPageTemplate } from "../../components/marketing/ComparisonPageTemplate";
import { COMPARISON_BY_SLUG, getRelatedComparisons } from "../../content/comparisons";
import type { ComparisonPageData } from "../../content/comparisons/types";

export function ComparisonPage({ slug }: { slug: ComparisonPageData["slug"] }) {
  const data = COMPARISON_BY_SLUG[slug];
  return <ComparisonPageTemplate data={data} relatedPages={getRelatedComparisons(data)} />;
}

export function JuliusAiComparisonPage() {
  return <ComparisonPage slug="julius-ai" />;
}

export function ChatbaseComparisonPage() {
  return <ComparisonPage slug="chatbase" />;
}

export function DraxlrBlazeSqlComparisonPage() {
  return <ComparisonPage slug="draxlr-blazesql" />;
}
