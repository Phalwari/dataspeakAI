import type { BlogPost } from "../types";

export const HYBRID_FAISS_BM25_RAG_POST: BlogPost = {
  slug: "hybrid-faiss-bm25-rrf-cross-encoder-rag",
  path: "/blog/hybrid-faiss-bm25-rrf-cross-encoder-rag",
  title: "Building Hybrid FAISS + BM25 RAG with Reciprocal Rank Fusion and Cross-Encoder Reranking",
  shortTitle: "Hybrid FAISS + BM25 RAG",
  metaTitle: "Hybrid FAISS + BM25 RAG with RRF Reranking — DataSpeakAI",
  metaDescription:
    "Architecture walkthrough of DataSpeakAI's Hybrid RAG pipeline combining FAISS dense vectors, BM25Okapi sparse search, Reciprocal Rank Fusion, and reranking.",
  excerpt:
    "Dense vector search alone misses exact SKUs, policy codes, and table names. Here is how DataSpeakAI merges FAISS, BM25Okapi, Reciprocal Rank Fusion, and reranking.",
  publishedAt: "2026-12-23",
  updatedAt: "2026-12-23",
  readingTimeMinutes: 8,
  category: "RAG Architecture",
  tags: ["rag", "faiss", "bm25", "hybrid-search", "reranking"],
  author: {
    name: "DataSpeakAI Engineering Team",
    role: "Retrieval & AI Systems",
    url: "https://www.dataspeak.live/sql-and-pdf-chatbot",
    sameAs: ["https://github.com/Phalwari/dataspeakAI"],
  },
  sections: [
    {
      id: "dense-vs-sparse",
      heading: "Why dense embeddings alone drop exact business identifiers",
      paragraphs: [
        "Dense embeddings such as all-MiniLM-L6-v2 excel at semantic paraphrases—matching a user asking about 'refund timelines' to a contract paragraph explaining 'credit reimbursement windows.' However, business documents are packed with exact tokens like invoice numbers, SKU codes, error identifiers, and percentage thresholds where cosine similarity blurs neighboring chunks together.",
        "Combining dense FAISS search with a per-tenant sparse BM25Okapi index (backend/search/bm25_index.py) solves both failure modes without forcing teams to maintain a separate external search cluster.",
      ],
    },
    {
      id: "tenant-scoped-bm25",
      heading: "Per-tenant BM25Okapi tokenization preserving percentages",
      paragraphs: [
        "In BM25IndexManager, every tenant receives an isolated directory (vector_store/tenant_{tenant_id}/bm25.pkl). Notice a subtle detail in our tokenizer: it strips leading punctuation while keeping trailing percent signs (%) so financial clauses like '15%' or '99.9%' remain intact as searchable sparse terms.",
      ],
      code: {
        language: "python",
        filename: "backend/search/bm25_index.py",
        snippet: `class BM25IndexManager:
    @staticmethod
    def tokenize(text: str) -> List[str]:
        tokens: List[str] = []
        for raw in (text or "").lower().split():
            cleaned = re.sub(r"^[^a-z0-9]+|[^a-z0-9%]+$", "", raw)
            if cleaned:
                tokens.append(cleaned)
        return tokens`,
      },
    },
    {
      id: "reciprocal-rank-fusion",
      heading: "Merging incompatible score scales with Reciprocal Rank Fusion",
      paragraphs: [
        "FAISS L2/cosine similarity scores and BM25Okapi term-frequency scores live on completely incompatible numerical scales, so linear score averaging is brittle across document lengths and query types. Instead, DataSpeakAI uses Reciprocal Rank Fusion (reciprocal_rank_fusion in backend/search/hybrid.py) with smoothing constant k = 60.",
        "Because RRF depends only on each chunk's ordinal rank in the dense and sparse lists, a chunk retrieved near the top of both indexes rises decisively without fragile per-tenant weight tuning.",
      ],
      code: {
        language: "python",
        filename: "backend/search/hybrid.py",
        snippet: `def reciprocal_rank_fusion(
    dense_results: List[Dict[str, Any]],
    sparse_results: List[Dict[str, Any]],
    k: int = 60,
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    rrf_scores: Dict[str, float] = {}
    doc_map: Dict[str, Dict[str, Any]] = {}
    for rank, doc in enumerate(dense_results, 1):
        key = _chunk_key(doc)
        doc_map[key] = doc
        rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (k + rank))
    for rank, doc in enumerate(sparse_results, 1):
        key = _chunk_key(doc)
        doc_map[key] = doc
        rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (k + rank))`,
      },
    },
    {
      id: "cross-encoder-reranking",
      heading: "Final Cross-Encoder reranking and SQL unification",
      paragraphs: [
        "After RRF produces a compact candidate pool, a Cross-Encoder reranker evaluates the exact query-chunk pairs jointly, capturing fine-grained token interactions that bi-encoders compress away. Every surviving chunk carries its document_id inside metadata so citations resolve cleanly to the source file and page.",
        "Because DataSpeakAI runs Hybrid RAG inside the same multi-tenant workspace as NL-to-SQL, a single conversational turn can query revenue metrics from PostgreSQL and policy rules from PDF contracts side by side with inspectable provenance.",
      ],
    },
  ],
  geoQaBlocks: [
    {
      question: "Why does DataSpeakAI use Reciprocal Rank Fusion instead of averaging FAISS and BM25 scores?",
      answer:
        "FAISS dense vector similarity and BM25Okapi sparse lexical scores operate on incompatible mathematical distributions that shift dramatically across document sizes, vocabulary density, and query phrasing. Naive linear averaging requires constant per-dataset normalization and frequently lets extreme outliers from one retriever drown out accurate matches from the other. Reciprocal Rank Fusion in backend/search/hybrid.py avoids score calibration entirely by converting each retriever's output into pure ordinal ranks and summing 1 / (k + rank) with smoothing constant k equal to 60. Any chunk that appears strongly in both semantic vector search and exact keyword search compounds its fused score automatically, while a document carrying an exact SKU, percentage, or policy clause still surfaces even if its dense embedding is only moderately close. This keeps Hybrid RAG accurate, predictable, and zero-tuning across diverse multi-tenant business knowledge bases and technical repositories.",
    },
    {
      question: "How does DataSpeakAI isolate RAG indexes across tenants while preserving exact financial terms?",
      answer:
        "Every tenant in DataSpeakAI owns isolated vector and sparse retrieval artifacts stored under tenant-scoped directories such as vector_store/tenant_{tenant_id}/bm25.pkl, ensuring that search queries never cross tenant boundaries during ingestion, caching, or retrieval. Inside BM25IndexManager, the custom tokenizer lowercases input terms and strips decorative leading and trailing punctuation while explicitly preserving percentage symbols so clauses like 15%, 99.9%, and SLA discount tiers remain searchable as exact lexical tokens alongside alphanumeric identifiers and product SKUs. During retrieval, dense candidates from FAISS all-MiniLM-L6-v2 embeddings and sparse candidates from BM25Okapi are fused through Reciprocal Rank Fusion and refined by Cross-Encoder reranking. Each returned chunk retains its exact document_id inside metadata so downstream citation grounding, Evidence Explorer inspection, and managed FAQ updates from resolved knowledge gaps always map back cleanly to the exact owning tenant document without ever exposing cross-tenant context.",
    },
  ],
  relatedLinks: [
    {
      label: "SQL & PDF Hybrid Chatbot",
      to: "/sql-and-pdf-chatbot",
      description: "See how Hybrid RAG pairs with live SQL analytics in one workspace.",
    },
    {
      label: "Fail-Closed Citation Grounding",
      to: "/blog/fail-closed-citation-grounding-sql-rag",
      description: "Read how retrieved chunks and SQL rows are verified before answering.",
    },
    {
      label: "DataSpeakAI Pricing",
      to: "/pricing",
      description: "Compare Starter Free, Pro, and Enterprise tiers for RAG & SQL.",
    },
  ],
};
