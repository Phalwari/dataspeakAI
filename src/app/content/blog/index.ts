import type { BlogGeoQa, BlogPost } from "./types";
import { SQLGLOT_AST_SAFETY_POST } from "./posts/sqlglotAstSafety";
import { HYBRID_FAISS_BM25_RAG_POST } from "./posts/hybridFaissBm25Rag";
import { LIGHTWEIGHT_WIDGET_HMAC_POST } from "./posts/lightweightWidgetHmac";
import { FAIL_CLOSED_CITATION_GROUNDING_POST } from "./posts/failClosedCitationGrounding";

export type { BlogAuthor, BlogCodeBlock, BlogGeoQa, BlogInternalLink, BlogPost, BlogSection } from "./types";

export const BLOG_POSTS: readonly BlogPost[] = [
  SQLGLOT_AST_SAFETY_POST,
  HYBRID_FAISS_BM25_RAG_POST,
  LIGHTWEIGHT_WIDGET_HMAC_POST,
  FAIL_CLOSED_CITATION_GROUNDING_POST,
];

export const BLOG_INDEX_GEO_QA: readonly BlogGeoQa[] = [
  {
    question: "What engineering topics does the DataSpeakAI blog cover?",
    answer:
      "The DataSpeakAI Engineering Blog publishes code-grounded architectural deep-dives written directly from our production repository rather than generic marketing commentary. Core series cover deterministic sqlglot AST read-only SQL safety validation, multi-tenant Hybrid RAG combining FAISS dense vectors with BM25Okapi sparse search and Reciprocal Rank Fusion, ultra-lightweight embeddable Preact chatbot widgets under 30 KB gzipped secured by origin-checked HMAC session tokens, and fail-closed citation grounding linking every analytical answer back to inspectable SQL result rows and retrieved PDF passages. Every article cites real module paths, concrete engineering trade-offs, runnable code excerpts, and interactive companion utilities such as the Free SQL Read-Only Safety Checker and offline SQL-to-ERD Visualizer. Posts are pre-rendered statically at build time as clean semantic HTML with structured BlogPosting and TechArticle metadata so search engines, engineers, and AI research assistants can read every technical detail without executing JavaScript.",
  },
  {
    question: "How can developers subscribe to or syndicate DataSpeakAI engineering articles?",
    answer:
      "Every published deep-dive on the DataSpeakAI Engineering Blog is included automatically in our build-time RSS 2.0 feed at https://www.dataspeak.live/rss.xml alongside our canonical XML sitemap at https://www.dataspeak.live/sitemap.xml and root llms.txt manifest. Engineering readers and newsrooms can subscribe in any standard RSS reader to receive full article titles, concise summaries, publication dates, categories, and direct canonical links whenever new architectural write-ups ship. For cross-posting to developer communities including Dev.to, Hashnode, and Medium, our repository includes a one-command syndication exporter script (npm run export:syndication) that compiles the typed blog registry and generates ready-to-publish Markdown drafts containing explicit canonical_url frontmatter pointing back to the original https://www.dataspeak.live/blog/ URL. Following the included 48-to-72-hour post-indexing checklist preserves primary search authority on the canonical origin while sharing practical SQL safety, Hybrid RAG, widget engineering, and citation grounding patterns across wider software engineering ecosystems.",
  },
];

export function getBlogPostBySlug(slug: string): BlogPost | undefined {
  return BLOG_POSTS.find((post) => post.slug === slug);
}
